# Agent notes

## Run and verify

- Backend: `cd backend && HARMONY_SECRET_KEY=dev .venv/bin/uvicorn app.main:app --port 8000`
- Frontend: `cd frontend && npm run dev` (expects `VITE_API_BASE_URL`, default `http://localhost:8000`)
- Tests: `cd backend && .venv/bin/python -m pytest`
- Frontend checks: `cd frontend && npm run typecheck && npm run build`

## Architecture rules

- Privacy is enforced in `backend/app/services/privacy.py` and the routers, never in the
  frontend. If a screen must not show data, the API must not return it.
- Profile identity comes from the token (`app/deps.py`); never trust a profile id from a
  request body.
- Two token scopes (`app/security.py`): `profile` (ordinary app access, issued by bootstrap
  and unlock) and `private` (short-lived, issued only by `POST /profiles/{id}/unlock`,
  carries a `pv` claim derived from the current PIN hash). Private notes and private
  memories are only returned to `require_private_access`; an ordinary token gets
  `403 private_access_required`. Changing or clearing the PIN rotates `pv`, so older
  private tokens die. The frontend keeps private tokens in memory only
  (`src/lib/privateAuth.ts`) and re-locks on reload or profile switch.
- Reports are assembled from `ReportContext` allow-listed fields. Private onboarding notes
  and memories must never be added to that context.
- Verbatim quotes require both partners' consent (`Session.transcript_consent`); the
  stripping happens in `services/reports.py::_drop_verbatim`.
- AI providers implement `build_questions` / `build_report` in `app/ai/base.py`. Provider
  failures must fall back to the heuristic, never break a session.
- New room-scoped data needs a `room_id` filter and cascade cleanup; room isolation is a
  tested invariant.

## Known open findings

`backend/tests/test_audit.py` keeps unresolved audit findings as `xfail` with the finding id
in the reason (H2 pending shared memory in report context, M1 approval reset on edit,
M2 consent value validation, H4 provider prose bypassing the consent gate). Remove the
marker when the finding is fixed.

## PIN unlock throttling (fixed finding H1)

`POST /profiles/{id}/unlock` is rate limited in `app/rate_limit.py`. Attempts are counted
per profile and per client address (HMAC of the address, keyed by `secret_key`), so
rotating profile ids does not reset the budget. An attempt is reserved before
`verify_pin` runs, so pending verifications count against the budget and a parallel burst
cannot exceed `max_failures` verifications. Spending the budget locks the key for
`base_lockout_seconds`, doubling on each repeat up to `max_lockout_seconds`, and the
lockout is checked before the PIN, so a correct PIN cannot bypass it. Lockouts are only
started by real failures, so a correct PIN arriving inside the budget still works.

Knobs (env prefix `HARMONY_`): `UNLOCK_MAX_FAILURES` (5), `UNLOCK_IP_MAX_FAILURES` (20),
`UNLOCK_LOCKOUT_SECONDS` (15), `UNLOCK_MAX_LOCKOUT_SECONDS` (900),
`UNLOCK_WINDOW_SECONDS` (900, resets the strike counter after a quiet period).

Limits, stated honestly: state is in process memory, so a restart clears counters and a
multi-worker deployment gives each worker its own budget (move to Redis when that
matters). Unknown profiles answer exactly like a wrong PIN and burn one PBKDF2 check, so
timing and wording do not reveal which profile ids exist. A lockout never revokes a
private token that was already issued; it only blocks new unlocks.

Tests: `tests/test_rate_limit.py` (limiter units with a fake clock) and
`tests/test_unlock_rate_limit.py` (endpoint behaviour, including concurrency). The
`client` fixture calls `unlock_limiter.reset()`, so limiter state cannot leak between
tests.

## Conventions

- Backend line length 100 (ruff config in `pyproject.toml`), Python 3.11+.
- Frontend uses Tailwind tokens (`mint-*`, `ink-*`) and the `card` / `btn-primary` classes
  from `src/index.css`; keep new screens consistent with them.
- User-facing copy must not imply Harmony is a therapist or that a local PIN is strong
  security.
