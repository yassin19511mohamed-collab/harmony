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
in the reason (H1 PIN unlock rate limit, H2 pending shared memory in report context,
M1 approval reset on edit, M2 consent value validation, H4 provider prose bypassing the
consent gate). Remove the marker when the finding is fixed.

## Conventions

- Backend line length 100 (ruff config in `pyproject.toml`), Python 3.11+.
- Frontend uses Tailwind tokens (`mint-*`, `ink-*`) and the `card` / `btn-primary` classes
  from `src/index.css`; keep new screens consistent with them.
- User-facing copy must not imply Harmony is a therapist or that a local PIN is strong
  security.
