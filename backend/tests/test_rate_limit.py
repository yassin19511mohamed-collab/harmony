"""Unit tests for the in-memory unlock limiter (audit finding H1)."""

from __future__ import annotations

from app.rate_limit import Guard, LockoutPolicy, UnlockLimiter, unlock_guards


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _guard(key: str = "profile:1", **policy) -> Guard:
    return Guard(key, LockoutPolicy(**policy), clear_on_success=True)


def _attempt(limiter: UnlockLimiter, guards, correct: bool = False) -> int:
    wait = limiter.begin(guards)
    if wait:
        return wait
    if correct:
        limiter.succeeded(guards)
    else:
        limiter.failed(guards)
    return 0


def test_attempts_below_the_budget_are_allowed():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard(max_failures=3)

    assert [_attempt(limiter, [guard]) for _ in range(2)] == [0, 0]
    assert limiter.retry_after([guard]) == 0


def test_failures_at_the_budget_start_a_lockout():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard(max_failures=3, base_lockout_seconds=20)

    assert [_attempt(limiter, [guard]) for _ in range(3)] == [0, 0, 0]
    assert limiter.retry_after([guard]) == 20
    assert limiter.begin([guard]) == 20


def test_lockout_grows_progressively_and_is_capped():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard(max_failures=1, base_lockout_seconds=10, max_lockout_seconds=25)

    _attempt(limiter, [guard])
    assert limiter.retry_after([guard]) == 10

    clock.advance(10)
    _attempt(limiter, [guard])
    assert limiter.retry_after([guard]) == 20

    clock.advance(20)
    _attempt(limiter, [guard])
    assert limiter.retry_after([guard]) == 25

    clock.advance(25)
    _attempt(limiter, [guard])
    assert limiter.retry_after([guard]) == 25


def test_lockout_expires_and_attempts_resume():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard(max_failures=1, base_lockout_seconds=5)

    _attempt(limiter, [guard])
    assert limiter.begin([guard]) > 0

    clock.advance(5.1)
    assert limiter.begin([guard]) == 0
    limiter.succeeded([guard])


def test_old_failures_leave_the_window():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard(max_failures=3, base_lockout_seconds=5, window_seconds=60)

    _attempt(limiter, [guard])
    _attempt(limiter, [guard])
    clock.advance(61)
    _attempt(limiter, [guard])
    _attempt(limiter, [guard])

    assert limiter.retry_after([guard]) == 0


def test_success_refunds_its_own_reservation():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard(max_failures=2)

    assert _attempt(limiter, [guard]) == 0  # one failure, no lockout yet
    assert _attempt(limiter, [guard], correct=True) == 0
    # The failure was forgiven, so a fresh budget of two is available.
    assert _attempt(limiter, [guard]) == 0
    assert _attempt(limiter, [guard]) == 0
    assert limiter.retry_after([guard]) > 0


def test_success_never_cancels_a_lockout_earned_by_others():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard(max_failures=1, base_lockout_seconds=30)

    _attempt(limiter, [guard])
    assert limiter.retry_after([guard]) > 0

    limiter.succeeded([guard])

    assert limiter.retry_after([guard]) > 0


def test_in_flight_attempts_are_capped():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard(max_failures=2)

    assert limiter.begin([guard]) == 0
    assert limiter.begin([guard]) == 0
    assert limiter.begin([guard]) > 0

    limiter.succeeded([guard])
    assert limiter.begin([guard]) == 0


def test_keys_are_independent():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    aya = _guard("profile:1", max_failures=1)
    bassem = _guard("profile:2", max_failures=1)

    _attempt(limiter, [aya])

    assert limiter.retry_after([aya]) > 0
    assert limiter.begin([bassem]) == 0


def test_any_guard_locks_the_attempt():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    profile = Guard("profile:1", LockoutPolicy(max_failures=10), clear_on_success=True)
    address = Guard("ip:abc", LockoutPolicy(max_failures=1))

    _attempt(limiter, [profile, address])

    assert limiter.begin([profile, address]) > 0


def test_forget_profile_clears_one_counter():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock)
    guard = _guard("profile:1", max_failures=1)
    _attempt(limiter, [guard])

    limiter.forget_profile(1)

    assert limiter.retry_after([guard]) == 0


def test_store_stays_bounded_and_keeps_locked_keys():
    clock = FakeClock()
    limiter = UnlockLimiter(clock=clock, max_keys=10)
    locked = _guard("profile:locked", max_failures=1, base_lockout_seconds=600)
    _attempt(limiter, [locked])

    for index in range(50):
        _attempt(limiter, [_guard(f"profile:{index}", max_failures=5)])

    assert len(limiter._state) <= 10
    assert limiter.retry_after([locked]) > 0


def test_guards_hash_the_client_address():
    policy = LockoutPolicy()
    first = unlock_guards(1, "203.0.113.7", "secret", policy, policy)
    same = unlock_guards(1, "203.0.113.7", "secret", policy, policy)
    other = unlock_guards(1, "198.51.100.9", "secret", policy, policy)

    assert [guard.key for guard in first] == [guard.key for guard in same]
    assert first[1].key != other[1].key
    assert "203.0.113.7" not in first[1].key


def test_missing_client_address_skips_the_address_guard():
    policy = LockoutPolicy()
    guards = unlock_guards(7, None, "secret", policy, policy)

    assert [guard.key for guard in guards] == ["profile:7"]
