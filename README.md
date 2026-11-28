# Harmony

Harmony is an AI-assisted relationship-support app for adult couples: separate partner
profiles on a shared device, topic onboarding with per-topic sharing choices, guided joint
sessions, and one joint report per session.

Harmony is **not** a therapist. It does not diagnose, treat, or replace professional
counselling, and the UI says so in the footer of every screen.

This repository currently contains the Phase 1 foundation plus a working vertical slice of
the Phase 2–5 flows (rooms, sessions, memories, reports, safety). See
[What works today](#what-works-today) and [Not built yet](#not-built-yet).

## Stack

| Layer    | Choice                                                        |
| -------- | ------------------------------------------------------------- |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, React Router         |
| Backend  | Python 3.11+, FastAPI, SQLAlchemy 2, SQLite                    |
| AI       | Provider-independent layer: `heuristic` (default) or `openai`  |
| Auth     | Per-profile signed tokens; PIN-gated private notes |

Supabase/PostgreSQL is the intended production database. The backend talks to SQLAlchemy
only, so switching is a `HARMONY_DATABASE_URL` change plus a driver. Nothing in the browser
ever receives a database credential or an AI API key.

## Run it locally

Requirements: **Python 3.11 or newer** and **Node 18 or newer** (with `npm`). There is no
Docker image and no hosted service to sign up for; everything runs on your machine with a
local SQLite file and the offline heuristic AI provider.

Two ways to run Harmony. Both work on a fresh clone; pick one.

| Option | Processes | Best for |
| --- | --- | --- |
| [A: two terminals](#option-a-two-terminals-hot-reload) | backend + Vite | Editing code; the browser reloads as you type |
| [B: one process, one URL](#option-b-one-process-one-url) | backend only | Just using the app; closest to how it is served in production |

### Option A: two terminals (hot reload)

Two long-running processes, one per terminal. Keep both windows open while you use the app.

**Terminal 1 — backend (FastAPI, port 8000).** Run these once:

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e . pytest
```

Then every time you want the backend:

```bash
cd backend
HARMONY_SECRET_KEY=dev-secret-for-local-run \
HARMONY_DATABASE_URL=sqlite:///./data/harmony.db \
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Leave it running. It logs each request and reloads when you edit backend files. Check it
in a browser with <http://localhost:8000/api/health>: you should see
`{"status":"ok","database":"ok",...}`.

**Terminal 2 — frontend (Vite dev server, port 5173).** Run these once:

```bash
cd frontend
npm install
```

Then every time you want the frontend:

```bash
cd frontend
npm run dev
```

**Open <http://localhost:5173>.**

The dev server forwards `/api` to `http://localhost:8000`, so the browser only ever talks to
port 5173: no CORS setup and no environment file needed. If your backend runs elsewhere, set
`HARMONY_API_PROXY`, for example `HARMONY_API_PROXY=http://localhost:8001 npm run dev`.

Dev containers, Codespaces and tunnels reach the dev server through a proxy hostname, so
Vite's host check is disabled by default. To restrict it, list the hosts you use:
`HARMONY_ALLOWED_HOSTS=my-workspace.example.dev,localhost npm run dev`.

Stop a process with `Ctrl+C` in its own terminal. The frontend will show API errors while
the backend is stopped, and recover when you start it again.

### Option B: one process, one URL

Build the frontend once, then let FastAPI serve it together with the API:

```bash
cd frontend
npm install
npm run build          # writes frontend/dist

cd ../backend
python3 -m venv .venv
.venv/bin/pip install -e . pytest
HARMONY_SECRET_KEY=dev-secret-for-local-run \
HARMONY_DATABASE_URL=sqlite:///./data/harmony.db \
.venv/bin/uvicorn app.main:app --port 8000
```

**Open <http://localhost:8000>.**

FastAPI serves `frontend/dist` when that build exists, with a history fallback: opening or
refreshing a route such as <http://localhost:8000/memories> or
<http://localhost:8000/reports/4> returns the app shell, and React Router renders the page.
`/api/...` always keeps its JSON responses, including 404 for unknown endpoints.

If you change frontend code, run `npm run build` again and refresh the browser; the build
only happens when you ask for it. The build is read once at backend startup, so if
`frontend/dist` did not exist when the backend started, restart it after building.

### First run, in either option

1. The setup screen asks for the space name, both partner names and their languages.
2. Each partner sets a PIN the first time they open their profile; private notes and private
   memories stay closed until that PIN exists.
3. **Your topics** is where each partner picks topics and decides what to share.
4. The first run seeds four rooms: General Relationship, Communication Issues, Future Plans,
   Trust and Understanding.

State lives in `backend/data/harmony.db` (git-ignored). To start over, stop the backend,
delete that file, start the backend again, and clear the site's local storage in the browser
(it still holds tokens for the old profiles).

### Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `{"detail":"Not Found"}` when opening `/memories` or refreshing a page on port **8000** | `frontend/dist` was missing when the backend started. Run `npm run build` in `frontend/`, then restart the backend. |
| `{"detail":"Not Found"}` on port **8000** for every page except `/api` | Same as above: the API is running but no build is being served. |
| `{"detail":"Not Found"}` for `/api/...` | That endpoint does not exist. This is the intended API response, not a frontend problem. |
| Blank page, or console errors like `Unexpected token '<'` | The frontend is receiving HTML where it expected JSON, usually because the backend is not running behind the Vite proxy on port 8000. Start Terminal 1, or point `HARMONY_API_PROXY` at the right port. |
| CORS error in the console | You are not using the proxy: `VITE_API_BASE_URL` points at a different origin. Either drop it (default is same-origin) or add that origin to `HARMONY_CORS_ORIGINS`. |
| `error while attempting to bind on address ('0.0.0.0', 8000): address already in use` | Something else holds port 8000. Stop it (`lsof -ti:8000 \| xargs kill`) or use `--port 8001` and `HARMONY_API_PROXY=http://localhost:8001 npm run dev`. |
| `Port 5173 is in use` | Vite prints the port it switched to; open that URL instead. The proxy keeps working, so no CORS change is needed. |
| `Blocked request. This host ("…") is not allowed` | The dev server was started with `HARMONY_ALLOWED_HOSTS` set and the host you opened is not in it. Add it, or unset the variable and restart `npm run dev`. |
| `ModuleNotFoundError: No module named 'app'` | `uvicorn` was started outside `backend/`. `cd backend` first. |
| `Refusing to start: HARMONY_SECRET_KEY is a development value` | `HARMONY_ENV=production` requires a real key of 32+ characters. For local use keep `HARMONY_ENV=development` or unset. |
| `HARMONY_ENV must be one of ...` at startup | A typo in `HARMONY_ENV`. Use `development` for local work. |
| PIN rejected after deleting the database | The browser still holds tokens for profiles that no longer exist. Clear site data for `localhost`, or use a private window. |
| `npm install` fails | Check `node -v` is 18 or newer. |

## Configuration

All settings are environment variables (see `.env.example` for a commented template you
can copy to `backend/.env`):

| Variable                   | Default                        | Notes                                              |
| -------------------------- | ------------------------------ | -------------------------------------------------- |
| `HARMONY_ENV`              | `development`                  | One of `development`, `dev`, `test`, `testing`, `production`, `prod`; anything else is refused |
| `HARMONY_SECRET_KEY`       | dev placeholder                | Signs profile tokens; in production it must be ≥32 characters and not a placeholder |
| `HARMONY_DATABASE_URL`     | `sqlite:///./data/harmony.db`  | Any SQLAlchemy URL; `postgres://` and `postgresql://` are rewritten to the `psycopg` driver |
| `HARMONY_CORS_ORIGINS`     | `http://localhost:5173,...`    | Comma-separated; production refuses the localhost defaults |
| `HARMONY_TRUSTED_PROXY_HOPS`| `0`                           | Proxies of your own in front of the app; `0` ignores `X-Forwarded-For` |
| `HARMONY_SPACE_MAX_PER_WINDOW`| `10`                        | Spaces one address may create per window           |
| `HARMONY_SPACE_WINDOW_SECONDS`| `3600`                      |                                                    |
| `HARMONY_TOKEN_TTL_MINUTES`| `480`                          | Profile token lifetime                             |
| `HARMONY_AI_PROVIDER`      | `heuristic`                    | `heuristic` or `openai`                            |
| `HARMONY_AI_API_KEY`       | –                              | Required only for `openai`                         |
| `HARMONY_AI_BASE_URL`      | `https://api.openai.com/v1`    | Any OpenAI-compatible endpoint                     |
| `HARMONY_AI_MODEL`         | `gpt-4o-mini`                  |                                                    |
| `HARMONY_AI_TIMEOUT_SECONDS`| `45`                          |                                                    |

The heuristic provider needs no key and no network. If the configured provider raises or
times out, sessions fall back to the heuristic so a couple is never left mid-session.

### Production checklist

Configuration fails closed: a misconfigured deployment stops instead of running with a
publicly known signing key.

| Variable | Required in production | Notes |
| -------- | ---------------------- | ----- |
| `HARMONY_ENV` | yes | `production` or `prod`. Unknown values are rejected. |
| `HARMONY_SECRET_KEY` | yes | ≥32 characters, not the development placeholder. Generate with `python -c 'import secrets; print(secrets.token_urlsafe(48))'`. |
| `HARMONY_DATABASE_URL` | recommended | Point at PostgreSQL rather than the local SQLite file. |
| `HARMONY_CORS_ORIGINS` | yes | Only the origins that actually serve the app. Empty is correct when this container serves the frontend too; the localhost defaults are refused. |
| `HARMONY_TRUSTED_PROXY_HOPS` | yes behind a proxy | `1` on Render/Fly/Railway so rate limits see the real address instead of the proxy's. |
| `HARMONY_AI_API_KEY` | only for `HARMONY_AI_PROVIDER=openai` | Never sent to the browser. |

In production, unhandled errors return `{"detail": "Internal server error", "request_id": ...}`
and the details go to the server log only. Outside production the response keeps the
exception type and message to make local debugging practical.

### Accounts, or two phones

Two ways in, and they coexist:

- **An account** — email and password. The person's space follows the account, so they can
  sign in from any phone or computer. One partner creates the space and sends an
  invitation link; the other joins with their own account. The link works once and expires
  after seven days.
- **A device profile** — no email, the original shared-browser flow. Spaces are scoped to
  the browser that created them through the `harmony_visitor` cookie, so a public link does
  not show one couple's profiles to everyone who opens it. Clearing cookies starts a fresh
  space.

Both paths end in the same place: a profile inside a couple space, holding a token. A PIN
still guards private notes either way — signing in proves who you are, the PIN decides
whether private rows open on a device someone else can pick up.

Changing a password, or pressing "sign out everywhere", increments the account's
`session_version`, which invalidates every token already handed out. A stolen token stops
working at that moment.

Passwords are PBKDF2-SHA256 (210k iterations) and at least 10 characters. There is no
password reset by email yet: if someone forgets theirs, the account cannot be recovered.

### Put it online (Render)

One link creates everything: the web service, its Postgres database and the signing key.
Nothing to type in.

1. Open **https://render.com/deploy?repo=https://github.com/yassin19511mohamed-collab/harmony**
   and sign in with GitHub (free, no card).
2. Press **Apply**. Render reads `render.yaml`, builds the image, creates the database and
   starts the app. It takes a few minutes.
3. The app is live at `https://harmony-<something>.onrender.com`. Open `/api/health` to
   confirm: `{"status": "ok", "database": "ok"}`.

Sign in with GitHub email/password there exactly as on the preview link. Data survives
redeploys because it lives in the Render database, not in the container.

Free-tier caveats, said plainly: the service spins down after 15 minutes without traffic,
so the next visit shows a loading page for about a minute. Free Render Postgres **expires
30 days after creation**, then has a 14-day grace period before Render deletes it.

For a link that lasts, point `HARMONY_DATABASE_URL` at a database that does not expire.
Supabase and Neon both have free tiers that stay alive, and the PRD already names Supabase:

1. Create a Supabase project, then **Project Settings → Database → Connection string → URI**.
2. In Render, open the `harmony` service → **Environment** → edit `HARMONY_DATABASE_URL` →
   paste that URI. Save; the service restarts and creates its tables on boot.
3. Optional: delete the Render database in the dashboard so it stops counting.

Copy the partner profiles, rooms and reports before switching if the couple already has
data in the old database: they are in different databases, so nothing carries over.

Add a real AI model later by setting `HARMONY_AI_PROVIDER=openai`, `HARMONY_AI_API_KEY` and
`HARMONY_AI_BASE_URL` in the Render dashboard; no redeploy needed, just a restart.

### Deploy it somewhere

`Dockerfile` builds the frontend and serves it from the same container as the API, so a
host needs one image and one port. `render.yaml` describes a free Render web service that
uses it.

```bash
docker build -t harmony .
docker run -p 8000:8000 \
  -e HARMONY_SECRET_KEY=$(python -c "import secrets;print(secrets.token_urlsafe(48))") \
  -e HARMONY_DATABASE_URL=postgresql://user:pass@host:5432/harmony \
  harmony
```

Three things to set on any host:

1. `HARMONY_SECRET_KEY` — generated, never the placeholder, or the app refuses to start.
2. `HARMONY_DATABASE_URL` — a Postgres URL if you want data to survive redeploys. Install
   the driver with `pip install -e ".[postgres]"` (the image already does).
3. `HARMONY_AI_PROVIDER` / `HARMONY_AI_API_KEY` — leave `heuristic` for a keyless,
   English-only demo, or point `HARMONY_AI_BASE_URL` at any OpenAI-compatible provider.

`/api/health` reports `{"status": "ok", "database": "ok", ...}` and is the health check to
give the host.

## How privacy is enforced

Privacy rules live in the backend. The frontend renders what the API returns and never
receives data it is not allowed to show.

- **Profiles and identity.** Each request carries a signed token for one profile. Profile
  IDs are never taken from the request body when scoping data; the token decides who you
  are. Every couple-scoped query filters by the token's couple.
- **Private notes.** A private onboarding note or memory is returned only to its author.
  The joint report is generated from an allow-list of fields, so private text cannot leak
  through quotes, summaries, or suggested questions. Tests assert that a private note
  string never appears in any question or report payload.
- **Shared topics, not shared explanations.** When both partners select the same topic the
  API reports the topic as shared. The explanations behind it stay private unless each
  partner explicitly shares them.
- **Memory approval.** A memory is `private` or `shared`. Shared memories start as
  `pending` and become visible to the partner only after both approve. Approval is checked
  server-side on read as well as on write. Joint AI output (reports and question
  generation) uses a stricter query that requires both approvals and ignores a stale
  `saved` flag, so a pending memory cannot reach a partner through an AI answer. Editing
  the text of a shared memory drops the other partner's approval and sends it back to
  `pending`; archiving or re-saving identical text keeps it.
- **Verbatim quotes.** Each partner separately consents to keeping exact wording in the
  joint report. Without both consents the report is still produced, but it is rebuilt from
  server-authored content: the provider's prose is discarded for every field, not just
  quotes, because a model can restate an answer without reusing its words. Consent is
  re-read from the database before the report is saved and again before any report payload
  is returned; withdrawing consent rewrites the stored report. Only the coarse progress
  indicator survives, because it carries no content.
- **Safety.** The check-in answers are never returned to the partner. A high-risk answer
  blocks the joint session for both partners and returns individual guidance and resources
  to the person who reported it.
- **PIN gate.** Private memories and private notes require a token issued by a PIN-verified
  unlock, and a profile without a PIN has no private access at all: private content stays
  closed until its owner sets one through `POST /profiles/{id}/pin`. That first PIN is the
  only PIN write accepted with an ordinary token; every later change needs private access.
  The UI and code comments state plainly that a local PIN is a convenience lock: anyone
  with full device access can bypass it. It prevents accidental exposure on a shared
  device, not a determined attacker. Until individual accounts exist, the device's saved
  ordinary tokens are the trust boundary for first-PIN setup, so someone who can already
  use this device as a PIN-less profile could claim it.
- **Deletion.** Users can delete individual memories and delete a profile with its private
  data; deleting a room cascades its sessions, reports, and memories. Deleting a profile
  also withdraws that partner's transcript consent and rewrites every affected report, so
  their words do not stay readable by the other partner.

## AI layer

`backend/app/ai/` defines one interface (`build_questions`, `build_report`) with two
implementations:

- `heuristic.py` – deterministic, offline, template-driven. It extracts themes from
  answers, dedupes repeated quotes, and writes a structured report. This is the default.
- `openai_provider.py` – calls any OpenAI-compatible chat-completions endpoint with a
  JSON schema prompt and normalizes the result.

Both are wrapped by a fallback: provider errors are logged and the heuristic result is
used instead. Adding a provider means implementing the same two methods.

## Project layout

```
backend/
  app/
    main.py            app wiring, CORS, startup
    models.py          SQLAlchemy models (couples, profiles, rooms, sessions, reports, memories)
    schemas.py         Pydantic request/response models
    security.py        PIN hashing (PBKDF2) and signed profile tokens
    deps.py            auth, couple scoping, PIN gate
    routers/           bootstrap, profiles, onboarding, rooms, sessions, reports, memories, safety, settings
    services/          privacy filters, safety assessment, session state, report generation
    ai/                provider interface, heuristic provider, OpenAI provider
  tests/               API and AI tests (pytest, throwaway SQLite)
frontend/
  src/
    pages/             dashboard, rooms, room detail, session, onboarding, reports, memories, settings
    components/        layout, report view, shared UI
    lib/               API client, session/profile context, types
```

## What works today

- Accounts: sign up, sign in from any device, change password, sign out everywhere, close
  an account. Invitations seat the second partner with their own sign-in.
- Device profiles: couple bootstrap, two partner profiles, partner switching on one device.
- Topic onboarding with multiple topics, optional notes, per-topic sharing toggles, and a
  "shared between you" summary that never shows the partner's private notes.
- Rooms with isolated history: sessions, reports, agreements, memories, and progress stay
  inside their room.
- Four-stage session: safety check-in for each partner, consent for verbatim quotes,
  speaker turns with adaptive questions and follow-ups, optional listener comprehension
  check, early finish, skip, and pause.
- Joint report with session overview, positive aspects, both perspectives, shared concerns,
  possible misunderstandings, areas to improve, practical suggestions, agreements,
  suggested activities, progress indicator, a separate "what was actually said" section,
  AI observations labelled as such, and uncertainty notes.
- Memory management: private/shared scope, approval before shared memories appear, edit,
  archive, delete, and manual save.
- Safety: a private per-session check-in for both partners; high risk blocks the joint
  session and returns individual guidance and resources to the person who reported it.
- Settings: per-profile language, PIN, privacy notes, account email, invitation links,
  password-less device sign-out, and data deletion.
- Languages: English, Modern Standard Arabic, Egyptian Arabic, Saudi Arabic; each partner
  chooses their own. Questions and reports use the speaker's language; the joint report
  uses English unless both share a language.

## Not built yet

- Email verification, password reset by email, OAuth sign-in.
- Live two-device sync of an open session (each device reloads from the server; there is no
  websocket).
- Supabase/PostgreSQL deployment, row-level security, and storage.
- Onboarding safety screening (the check-in currently runs before each session).
- PDF export, voice sessions, iOS, and the research/reference system.
- Streaming responses and provider-side cost controls.
- Encryption at rest. The database file or Postgres volume is protected by the host, not
  by Harmony; field-level encryption for private notes is a deliberate later step.
- Moving the ordinary profile token out of `localStorage`. The strict CSP removes the
  usual way a script gets in, but a token in `localStorage` is still readable by any
  script that does. Doing it properly means HttpOnly cookies plus CSRF protection.

## Tests

```bash
cd backend
.venv/bin/python -m pytest        # 141 tests
cd ../frontend
npm run typecheck
npm run build
npm run test:auth                 # PIN/private-token rules
```

The suite covers: bootstrap and profile isolation, private notes never reaching questions
or reports, shared-topic detection, memory approval and partner visibility, safety
blocking, consent-gated verbatim quotes, report structure, room isolation and cascade
deletion, heuristic-provider fallback when a provider fails, and the frontend history
fallback (client routes return the app shell, `/api/...` keeps its JSON responses).

## Security notes

### What the server sends

Every response carries `Content-Security-Policy: default-src 'self'` (no third-party
scripts, styles, fonts or connections), `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY` plus `frame-ancestors 'none'`, `Referrer-Policy: no-referrer`,
`Permissions-Policy` denying camera, microphone, geolocation and the rest,
`Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy: same-origin`. Every
`/api/*` response is `Cache-Control: no-store`, so personal content does not sit in a
shared browser cache or a proxy. Production adds `Strict-Transport-Security` for a year.

Fonts used to come from Google. They are now self-hosted in `frontend/public/fonts`
(SIL Open Font License), so a visitor's IP is never sent to a third party and the policy
can stay at `'self'`. Only the latin and latin-ext subsets ship; Arabic and other scripts
fall back to the system faces listed in `tailwind.config.js`.

In production the interactive API docs (`/docs`, `/openapi.json`) are switched off, and
the container starts uvicorn with `--no-server-header`.

### Abuse limits

- PIN unlock: per profile and per address, with progressive lockouts (see
  `app/rate_limit.py`). A wrong PIN and an unknown profile answer identically, and an
  unknown profile still burns a PBKDF2 round so timing does not reveal existence.
- Space creation: `POST /bootstrap` and `POST /spaces` need no token, so they are capped
  per client address (`HARMONY_SPACE_MAX_PER_WINDOW` per hour by default).
- `X-Forwarded-For` is ignored unless `HARMONY_TRUSTED_PROXY_HOPS` says how many of your
  own proxies sit in front; otherwise a client could reset its own budget by inventing
  addresses.

### Dependencies

`pip-audit` is clean for the backend. `npm audit` reports one moderate advisory in
`react-router-dom` (`GHSA-337j-9hxr-rhxg`) whose fix is a v7 major upgrade. It affects
server-side rendering hydration, which this app does not use — it is a client-only Vite
SPA — so the upgrade was left for a dedicated change rather than a rushed one.

### Standing rules

- Keep `.env` out of version control; only `.env.example` is committed.
- PINs are hashed with PBKDF2-SHA256 (210k iterations) and compared in constant time.
- Tokens are HMAC-signed with an expiry and are not accepted after it lapses.
- A local PIN is not strong authentication. Do not describe it as such in product copy.
- Never send couple conversations to search engines, research services, or public
  endpoints. The only outbound AI call is the configured provider with the minimum data
  needed for the current task.
