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

## Quick start

### 1. Backend

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e . pytest
HARMONY_SECRET_KEY=dev-secret-for-local-run \
HARMONY_DATABASE_URL=sqlite:///./data/harmony.db \
.venv/bin/uvicorn app.main:app --reload --port 8000
```

`HARMONY_SECRET_KEY` signs profile tokens. Development and tests fall back to a placeholder
key and log a warning; production refuses to start unless the key is real. The SQLite file
lives in `backend/data/` and is git-ignored.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

Point the frontend at the API with `VITE_API_BASE_URL` (default `http://localhost:8000`).
CORS origins are configured server-side via `HARMONY_CORS_ORIGINS`.

### 3. First run

Open the app, complete the bootstrap screen (couple name, two partner names, languages),
and each partner picks topics in **Your topics**. The first run seeds four rooms:
General Relationship, Communication Issues, Future Plans, Trust and Understanding.

To start over, stop the backend and delete `backend/data/harmony.db`.

## Configuration

All settings are environment variables (see `.env.example`):

| Variable                   | Default                        | Notes                                              |
| -------------------------- | ------------------------------ | -------------------------------------------------- |
| `HARMONY_ENV`              | `development`                  | One of `development`, `dev`, `test`, `testing`, `production`, `prod`; anything else is refused |
| `HARMONY_SECRET_KEY`       | dev placeholder                | Signs profile tokens; in production it must be ≥32 characters and not a placeholder |
| `HARMONY_DATABASE_URL`     | `sqlite:///./data/harmony.db`  | Any SQLAlchemy URL                                 |
| `HARMONY_CORS_ORIGINS`     | `http://localhost:5173,...`    | Comma-separated                                    |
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
| `HARMONY_CORS_ORIGINS` | yes | Only the origins that actually serve the app. |
| `HARMONY_AI_API_KEY` | only for `HARMONY_AI_PROVIDER=openai` | Never sent to the browser. |

In production, unhandled errors return `{"detail": "Internal server error", "request_id": ...}`
and the details go to the server log only. Outside production the response keeps the
exception type and message to make local debugging practical.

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

- Couple bootstrap, two partner profiles, partner switching on one device.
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
- Settings: per-profile language, PIN, privacy notes, data deletion.
- Languages: English, Modern Standard Arabic, Egyptian Arabic, Saudi Arabic; each partner
  chooses their own. Questions and reports use the speaker's language; the joint report
  uses English unless both share a language.

## Not built yet

- Individual accounts, partner invitations, and two-device sync (the schema already keys
  everything by couple and profile so this does not require a rebuild).
- Real authentication (email/OAuth) and server-side session revocation.
- Supabase/PostgreSQL deployment, row-level security, and storage.
- Onboarding safety screening (the check-in currently runs before each session).
- PDF export, voice sessions, iOS, and the research/reference system.
- Streaming responses and provider-side cost controls.

## Tests

```bash
cd backend
.venv/bin/python -m pytest        # 20 tests
cd ../frontend
npm run typecheck
npm run build
```

The suite covers: bootstrap and profile isolation, private notes never reaching questions
or reports, shared-topic detection, memory approval and partner visibility, safety
blocking, consent-gated verbatim quotes, report structure, room isolation and cascade
deletion, and heuristic-provider fallback when a provider fails.

## Security notes

- Keep `.env` out of version control; only `.env.example` is committed.
- PINs are hashed with PBKDF2-SHA256 (210k iterations) and compared in constant time.
- Tokens are HMAC-signed with an expiry and are not accepted after it lapses.
- A local PIN is not strong authentication. Do not describe it as such in product copy.
- Never send couple conversations to search engines, research services, or public
  endpoints. The only outbound AI call is the configured provider with the minimum data
  needed for the current task.
