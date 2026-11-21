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
  request body. `require_private_access` gates private notes when a PIN is set.
- Reports are assembled from `ReportContext` allow-listed fields. Private onboarding notes
  and memories must never be added to that context.
- Verbatim quotes require both partners' consent (`Session.transcript_consent`); the
  stripping happens in `services/reports.py::_drop_verbatim`.
- AI providers implement `build_questions` / `build_report` in `app/ai/base.py`. Provider
  failures must fall back to the heuristic, never break a session.
- New room-scoped data needs a `room_id` filter and cascade cleanup; room isolation is a
  tested invariant.

## Conventions

- Backend line length 100 (ruff config in `pyproject.toml`), Python 3.11+.
- Frontend uses Tailwind tokens (`mint-*`, `ink-*`) and the `card` / `btn-primary` classes
  from `src/index.css`; keep new screens consistent with them.
- User-facing copy must not imply Harmony is a therapist or that a local PIN is strong
  security.
