"""Brute-force protection for PIN unlock (audit finding H1).

Attempts are counted per profile *and* per client address, so rotating profile
ids or restarting the browser does not reset the budget. State lives in process
memory only: nothing is persisted, so no PIN, PIN hash or IP address is ever
written to the database. Client addresses are keyed by a truncated HMAC, so the
store does not hold a readable IP either.

Each attempt is *reserved* before the PIN is verified and resolved afterwards
by ``failed`` or ``succeeded``. Pending reservations count against the budget,
so a burst of parallel requests cannot all reach ``verify_pin``: at most
``max_failures`` verifications are admitted per cycle. When the budget is spent
the key is locked out for an exponentially growing period and its counter is
reset, so a correct PIN works again once the lockout expires.

Limitation (deliberate, documented): the counters are per process. A restart
clears them and a multi-worker or multi-instance deployment gives each process
its own budget, so the effective limit multiplies by the number of workers.
Moving to a shared store (Redis) is the follow-up when that becomes relevant.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

# Returned for a wrong PIN and for an unknown profile alike, so the response
# never reveals whether the profile exists.
UNLOCK_FAILED: dict[str, object] = {
    "code": "unlock_failed",
    "message": "That PIN did not work. Try again.",
}


def too_many_attempts(retry_after: int) -> dict[str, object]:
    unit = "second" if retry_after == 1 else "seconds"
    return {
        "code": "too_many_attempts",
        "message": f"Too many attempts. Try again in {retry_after} {unit}.",
        "retry_after": retry_after,
    }


@dataclass(frozen=True)
class LockoutPolicy:
    """Failure budget and progressive backoff for a single key."""

    max_failures: int = 5
    base_lockout_seconds: float = 15.0
    max_lockout_seconds: float = 900.0
    window_seconds: float = 900.0

    def backoff(self, strikes: int) -> float:
        """Lockout after the ``strikes``-th time the budget was spent.

        The first lockout is ``base_lockout_seconds``; each one after that
        doubles, up to ``max_lockout_seconds``.
        """
        if strikes <= 0:
            return 0.0
        return min(
            self.base_lockout_seconds * 2 ** min(strikes - 1, 16),
            self.max_lockout_seconds,
        )


@dataclass(frozen=True)
class Guard:
    """One counter to consult: a key, its policy, and how success treats it."""

    key: str
    policy: LockoutPolicy
    clear_on_success: bool = False


@dataclass
class _KeyState:
    failures: int = 0
    strikes: int = 0
    last_failure: float = 0.0
    locked_until: float = 0.0
    in_flight: int = 0
    window: float = 0.0


def _address_key(prefix: str, client_host: str, secret: str) -> str:
    """Key an address by a truncated HMAC so the store never holds a readable IP."""
    digest = hmac.new(secret.encode(), client_host.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{prefix}:{digest}"


def unlock_guards(
    profile_id: int, client_host: str | None, secret: str, profile_policy, ip_policy
) -> tuple[Guard, ...]:
    """Counters for one unlock attempt: the profile and the caller's address."""
    guards = [Guard(f"profile:{profile_id}", profile_policy, clear_on_success=True)]
    if client_host:
        guards.append(Guard(_address_key("ip", client_host, secret), ip_policy))
    return tuple(guards)


def space_guard(client_host: str | None, secret: str, policy: LockoutPolicy) -> Guard | None:
    """Budget for creating spaces, which needs no token at all."""
    if not client_host:
        return None
    return Guard(_address_key("spaces", client_host, secret), policy)


@dataclass(frozen=True)
class LoginPolicy:
    """Budgets for sign-in.

    The address budget is deliberately looser than the email budget: a shared
    office or phone network must not lock everyone out because one person is
    mistyping a password.
    """

    @staticmethod
    def email() -> LockoutPolicy:
        return LockoutPolicy(
            max_failures=10, base_lockout_seconds=30.0, max_lockout_seconds=3600.0
        )

    @staticmethod
    def address() -> LockoutPolicy:
        return LockoutPolicy(
            max_failures=30, base_lockout_seconds=30.0, max_lockout_seconds=3600.0
        )


def auth_guards(
    email: str, client_host: str | None, secret: str, email_policy, ip_policy
) -> tuple[Guard, ...]:
    """Counters for a sign-in attempt: the address and the email itself.

    Keying on the email (through a truncated HMAC) means rotating client
    addresses does not give an attacker an unlimited budget against one
    account, and the store still never holds a readable address.
    """
    guards = [
        Guard(_address_key("email", email, secret), email_policy, clear_on_success=True)
    ]
    if client_host:
        guards.append(Guard(_address_key("auth-ip", client_host, secret), ip_policy))
    return tuple(guards)


def invite_guard(client_host: str | None, secret: str) -> Guard | None:
    """Budget for the calls that create rows without any token."""
    if not client_host:
        return None
    return Guard(
        _address_key("signup", client_host, secret),
        LockoutPolicy(max_failures=8, base_lockout_seconds=60.0, max_lockout_seconds=3600.0),
    )


class UnlockLimiter:
    """Thread-safe failure counter with progressive, time-based lockouts."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 2048,
    ) -> None:
        self._clock = clock
        self._max_keys = max_keys
        self._lock = threading.Lock()
        self._state: dict[str, _KeyState] = {}

    def begin(self, guards: Sequence[Guard]) -> int:
        """Reserve one attempt. Returns seconds to wait when blocked, else 0."""
        with self._lock:
            now = self._clock()
            wait = self._retry_after(guards, now)
            if wait:
                return wait
            states: list[_KeyState] = []
            for guard in guards:
                state = self._state.setdefault(guard.key, _KeyState())
                state.window = guard.policy.window_seconds
                if state.failures + state.in_flight >= guard.policy.max_failures:
                    # Budget spent by pending verifications; retry shortly.
                    return 1
                states.append(state)
            for state in states:
                state.in_flight += 1
            self._evict(now)
            return 0

    def failed(self, guards: Sequence[Guard]) -> None:
        """Resolve a reservation as a failure, starting a lockout if warranted."""
        with self._lock:
            now = self._clock()
            for guard in guards:
                state = self._state.get(guard.key)
                if state is None:
                    continue
                state.in_flight = max(0, state.in_flight - 1)
                if state.last_failure and now - state.last_failure > guard.policy.window_seconds:
                    # Occasional typos must not accumulate into a strike.
                    state.failures = 0
                    state.strikes = 0
                state.failures += 1
                state.last_failure = now
                if state.failures >= guard.policy.max_failures:
                    state.strikes += 1
                    state.failures = 0
                    state.locked_until = max(
                        state.locked_until, now + guard.policy.backoff(state.strikes)
                    )

    def succeeded(self, guards: Sequence[Guard]) -> None:
        """Resolve a reservation as a success and refund the attempt."""
        with self._lock:
            now = self._clock()
            for guard in guards:
                state = self._state.get(guard.key)
                if state is None:
                    continue
                state.in_flight = max(0, state.in_flight - 1)
                if not guard.clear_on_success:
                    continue
                # A lockout started by a concurrent request is left in place.
                if state.locked_until > now:
                    continue
                self._state.pop(guard.key, None)

    def retry_after(self, guards: Sequence[Guard]) -> int:
        """Seconds until the attempt would be allowed (0 when it is now)."""
        with self._lock:
            return self._retry_after(guards, self._clock())

    def forget_profile(self, profile_id: int) -> None:
        """Drop a profile's counter, e.g. after an authenticated PIN change."""
        with self._lock:
            self._state.pop(f"profile:{profile_id}", None)

    def reset(self) -> None:
        with self._lock:
            self._state.clear()

    def _retry_after(self, guards: Sequence[Guard], now: float) -> int:
        wait = 0.0
        for guard in guards:
            state = self._state.get(guard.key)
            if state and state.locked_until > now:
                wait = max(wait, state.locked_until - now)
        return math.ceil(wait) if wait > 0 else 0

    def _evict(self, now: float) -> None:
        """Keep the store bounded; never drop a key that is still locked or busy."""
        if len(self._state) <= self._max_keys:
            return
        idle = [
            key
            for key, state in self._state.items()
            if state.in_flight == 0
            and state.locked_until <= now
            and (not state.last_failure or now - state.last_failure >= state.window)
        ]
        for key in idle:
            self._state.pop(key, None)
        if len(self._state) <= self._max_keys:
            return
        unlocked = [
            key
            for key, state in self._state.items()
            if state.in_flight == 0 and state.locked_until <= now
        ]
        unlocked.sort(key=lambda key: self._state[key].last_failure)
        for key in unlocked[: len(self._state) - self._max_keys]:
            self._state.pop(key, None)


unlock_limiter = UnlockLimiter()
space_limiter = UnlockLimiter()
