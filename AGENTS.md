# Agent notes

## Run and verify

- Backend: `cd backend && HARMONY_SECRET_KEY=dev .venv/bin/uvicorn app.main:app --port 8000`
- Frontend: `cd frontend && npm run dev`, then open http://localhost:5173. Vite proxies
  `/api` to `http://localhost:8000` (`HARMONY_API_PROXY` overrides), so dev needs no CORS
  or `VITE_API_BASE_URL`. The dev server accepts proxied hostnames (dev containers,
  tunnels) by default; set `HARMONY_ALLOWED_HOSTS=a.example.dev,localhost` to restrict it.
- Single-origin mode: `npm run build` once, then start the backend and open
  http://localhost:8000. `app/frontend.py::mount_frontend` serves `frontend/dist` with a
  history fallback; it is attached only when `frontend/dist/index.html` exists at startup.
- Tests: `cd backend && .venv/bin/python -m pytest`
- Frontend checks: `cd frontend && npm run typecheck && npm run build && npm run test:auth`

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
- Private access fails closed: a profile with no PIN never gets a private token, and
  `verify_pin` rejects a missing hash (fixed finding H-1). Owners of older PIN-less
  profiles claim one through `POST /profiles/{id}/pin`; it is the only PIN write that
  accepts an ordinary token, it cannot touch another profile or an existing PIN, and it
  shares H1's throttle. Do not restore a "no PIN, so open" path.
- Reports are assembled from `ReportContext` allow-listed fields. Private onboarding notes
  and memories must never be added to that context.
- Joint AI output (reports, question generation, report readers) must read memories through
  `services/privacy.py::approved_shared_memories`, never `visible_memories`. The latter is
  viewer-relative on purpose (authors see their own pending memories) and must never feed
  anything both partners can read.
- A shared memory awaiting approval is an offer, not shared data (second review, H-2). The
  memory screen has to show it or the partner can never approve and nothing ever becomes
  shared, so `GET /memories` passes `include_pending_offers=True` to `visible_memories` and
  `memory_out()` marks the row with `awaiting_my_approval`. Every summary surface keeps the
  default, and joint output still reads `approved_shared_memories`, so the offer stays out
  of rooms, activity, reports and questions until both approve.
- Deleting a profile withdraws that partner's transcript consent everywhere and rewrites
  the stored reports (fixed finding M-1): consent cannot outlive the person who gave it.
  Use `services/reports.py::withdraw_consent` rather than clearing the flags by hand.
- Every report payload leaves through `services/reports.py::report_view` /
  `progress_view`, which re-check `Session.transcript_consent` in the database. Do not read
  `report.payload` directly in a router: that bypasses the consent gate.
- Without transcript consent the report is rebuilt from server-authored text
  (`_consent_safe_payload`). Provider prose is discarded wholesale rather than filtered,
  because a paraphrase can reveal an answer without repeating a word.
- `Report.session_overview` is server-owned metadata; `_normalize` overwrites whatever the
  provider returns so a model cannot write prose into the report header.
- Transcript material requires both partners' consent (`Session.transcript_consent`).
  Withdrawal is handled in `routers/sessions.py::set_consent` via
  `services/reports.py::scrub_session_reports`, so the stored row is rewritten too.
- AI providers implement `build_questions` / `build_report` in `app/ai/base.py`. Provider
  failures must fall back to the heuristic, never break a session.
- Finished sessions are read-only. `services/sessions.py::review_payload` (served by
  `GET /rooms/{room_id}/sessions/{session_id}/review`) is the only place a completed
  session's answers are read back, and it applies the same consent gate: the viewer always
  reads their own answers, the partner's wording only while both consent flags stand,
  otherwise `answer_withheld` / withheld reflections. Question text is joint material and
  stays visible. Active sessions return 409 so resume keeps going through the session flow.
- New room-scoped data needs a `room_id` filter and cascade cleanup; room isolation is a
  tested invariant.

## Known open findings

All audit findings from the first review (C1, C2, H1, H2, M1, M2, H4) are fixed and
`backend/tests/test_audit.py` now holds only real assertions. Add a new `xfail` (with the
finding id in the reason) only for a newly discovered gap, and remove it when fixed.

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

## Accounts sit on top of profiles, not instead of them

An `Account` is the person; a `Profile` is their seat inside one couple space. Sign in
issues the same profile token the device flow already used, so every existing endpoint and
the PIN gate keep working untouched (`app/routers/accounts.py`, `app/services/tokens.py`).

- `Profile.account_id` is nullable: device profiles made through `/api/bootstrap` have none.
  A profile with an account cannot be deleted without deleting the account, and the account
  row is what holds `session_version`.
- Bumping `Account.session_version` invalidates every token already issued. Password change
  and "sign out everywhere" both bump it; the password change then returns a fresh token so
  the current device stays signed in.
- Invitation tokens are stored as SHA-256 hashes only, single use, seven days. The raw token
  is shown once at creation time. Anyone holding the link can take the second seat, which
  the UI says out loud.
- `/api/bootstrap/status` takes an optional bearer token so a space belonging to the account
  appears even in a browser that never made it.
- Sign-in throttling keys on a truncated HMAC of the email as well as the client address, so
  rotating addresses does not buy unlimited guesses against one account. Unknown email and
  wrong password both spend a dummy PBKDF2 verification and return the same message.
- No email verification and no password reset by email. `DELETE /auth/me` requires the
  password again and leaves the partner's profile and the shared history alone.

## Empty start every space makes its own content

`POST /bootstrap` creates the couple and the two partner profiles, nothing else. Rooms are
created by the couple (`POST /rooms` with a free-text `title`, optional `description` and
`icon`), and the Rooms page offers prompt chips (general relationship, communication,
future plans, trust) that only fill the form; the couple can edit or replace every field.
Tests that need rooms call `STARTER_ROOMS` from `tests/conftest.py`, either through the
`couple` fixture or by posting them explicitly.

Primary navigation is dashboard, rooms, reports, memories and settings. Onboarding is
reached from the dashboard prompt and the "Your topics" row in Settings rather than from
the sidebar.

## Languages come from one catalogue

`backend/app/languages.py` and `frontend/src/lib/languages.ts` hold the same list (ISO
639-1 codes plus `ar-EG` and `ar-SA`) with English and native names. They are generated
from CLDR, not typed by hand; regenerate both together if the list must change, and keep
them in step. `schemas.Language` validates against the catalogue, so an unknown code is a
422. The AI layer turns a code into the English language name for the provider.

## A device can hold more than one space

`POST /spaces` adds another couple to the device and leaves existing spaces alone;
`POST /bootstrap` still refuses when a space already exists. `GET /bootstrap/status`
returns `spaces: [{id, name, profiles}]` (plus the first space as `couple`/`profiles` for
older callers), and the app picks the space from the active profile's `couple_id`, so
tokens, rooms and reports never mix. The door shows every space with an "Add new profiles"
link under the PIN form.

## A space belongs to the browser that made it

`Couple.visitor_key` comes from the opaque, HttpOnly `harmony_visitor` cookie issued by
the `visitor_identity` middleware in `app/main.py`. `GET /bootstrap/status`,
`POST /bootstrap` and `POST /spaces` filter on it, so two people opening the same public
URL never see each other's spaces. The cookie is an identifier, not an authorisation:
profile tokens and PINs still gate every private row, and a visitor cookie alone returns
401 on `/api/rooms`.

The key is per browser, not per person. Clearing cookies loses the space; a different
browser on the same phone starts a new one. Rows created before this existed have a NULL
`visitor_key` and are invisible — re-create them if you need them. `db.init_db` adds the
column with `ALTER TABLE` because `create_all` only creates missing tables.

## The browser loads nothing from another origin

`CONTENT_SECURITY_POLICY` in `app/main.py` is `default-src 'self'`; `'unsafe-inline'` is
allowed for styles only because React sets style attributes. Do not add a CDN link, an
external font, or an analytics snippet — either self-host it (fonts live in
`frontend/public/fonts` and are declared in `frontend/src/fonts.css`) or the policy has
to be weakened, which needs a reason in the PR.

Every `/api/*` response is `Cache-Control: no-store`; static files keep their own
caching. Production adds HSTS and switches off `/docs`, `/openapi.json` and the uvicorn
server header.

## Rate limits are per address, and the address is not trusted by default

`HARMONY_TRUSTED_PROXY_HOPS` decides whether `X-Forwarded-For` is read at all:
`deps.client_address` takes the entry that many places from the right. With the default
of 0 a client cannot reset its own budget by inventing an address. Unauthenticated space
creation is capped with `space_limiter`; PIN unlock uses `unlock_limiter`. Both are
in-process, so they reset on restart and multiply by worker count — a shared store is the
follow-up when that matters.

## Deploying

`Dockerfile` builds `frontend/dist` and serves it from the API container; `render.yaml` is
a free Render service using it. Production needs `HARMONY_ENV=production`,
`HARMONY_SECRET_KEY` (≥32 chars, not the placeholder) and, for durable data,
`HARMONY_DATABASE_URL` pointing at Postgres (`pip install -e ".[postgres]"`; `postgres://`
and `postgresql://` URLs are rewritten to the psycopg driver in `db.normalize_url`).
`/api/health` is the health check. `backend/.env.example` documents every variable.

## Layout is fluid

The sidebar appears at `lg` (264px) and the bottom navigation below it. `main` centres
content in the remaining width with a 1600px cap and `2xl` padding, so wide windows fill
without stretching cards. Grid tracks that must shrink use `minmax(0, …)`.

## Conventions

- Backend line length 100 (ruff config in `pyproject.toml`), Python 3.11+.
- Frontend uses Tailwind tokens (`mint-*`, `ink-*`) and the `card` / `btn-primary` classes
  from `src/index.css`; keep new screens consistent with them.
- User-facing copy must not imply Harmony is a therapist or that a local PIN is strong
  security.
