# ChatWave

Neon-dark messaging app for Android and Web.

## Stack
- Android: Kotlin + Jetpack Compose
- Web: JavaScript
- Backend: Python FastAPI + WebSockets
- Phase 2 database: SQLite with versioned SQL migrations
- Authentication: Email/password, Argon2 password hashing, signed JWT access tokens

## Current foundation
- Neon-dark web chat shell and Android Compose starter
- FastAPI health endpoint and temporary in-memory WebSocket demo
- SQLite migration runner and user accounts
- Registration, login, authenticated profile read/update endpoints
- Persistent direct and group conversations in SQLite
- Membership-checked conversation and message APIs
- Authenticated conversation WebSockets, message history, typing/read events and reactions
- Automated API tests and GitHub Actions syntax/test checks

## Run the backend
From the repository root:

```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
```

Copy the example environment file and generate a private signing secret:
```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Paste the generated value into `CHATWAVE_SECRET_KEY` in `.env`. Never commit your real `.env` file or secret.

Start the API (Uvicorn loads the local environment file):
```bash
uvicorn app.main:app --reload --env-file .env
```
API docs: http://127.0.0.1:8000/docs

The SQLite database defaults to `backend/chatwave.db`. Migrations in `backend/app/migrations` are applied automatically at API startup and tracked in `schema_migrations`.

## Authentication API

- `POST /auth/register` — JSON: `email`, `password`, `display_name`; creates an account and returns a bearer access token.
- `POST /auth/login` — JSON: `email`, `password`; returns a bearer access token.
- `GET /users/me` — authenticated profile read.
- `PATCH /users/me` — authenticated profile update; supports `display_name`, `bio`, and `avatar_url`.
- `POST /conversations` — create a direct or group conversation (body: `kind`, `member_ids`, optional `title`).
- `GET /conversations` and `GET /conversations/{id}` — list/read conversations you belong to.
- `GET /conversations/{id}/messages` — paginated message history (`before`, `limit`).
- `POST /conversations/{id}/messages` — persist a text or media-reference message.
- `POST /messages/{id}/reactions` — add a reaction.
- `DELETE /messages/{id}` — delete your own message.
- `WS /ws/conversations/{id}?token=ACCESS_TOKEN` — authenticated live typing/read events and message broadcasts; use `wss://` in production.
- `GET /ai/status` — safe diagnostic showing whether `GROQ_SECRET` is configured (never returns the key).
- `POST /ai/chat` — authenticated Wave AI chat using Groq `openai/gpt-oss-20b` (server-side `GROQ_SECRET`).
- `POST /servers`, `GET /servers`, `GET /servers/{id}`, `PATCH /servers/{id}` — create, list, inspect and configure servers.
- `GET /servers/{id}/members`, `POST /servers/{id}/members/{user_id}` — list members and add existing ChatWave users (owner-only).
- `POST /servers/{id}/channels` — create text or voice channel metadata (owner-only).
- `POST /servers/{id}/roles`, `PUT /servers/{id}/members/{user_id}/roles` — create roles and assign them (owner-only).
- `POST /bot/create`, `PATCH /bot/edit?bot_id=...`, `PUT /bot/add/{botid}/permissions?perms=read_messages,send_messages` — create/edit bots and set permission names. Bot creation returns a one-time token; only its hash is stored.
- `POST /servers/{server_id}/bots/{botid}` — install a bot you own into a server you own.
- WebRTC signalling events (`call_offer`, `call_answer`, `call_ice`, `call_end`) are relayed over the authenticated conversation WebSocket. Browser voice/video calls are available in direct chats on HTTPS; this initial implementation uses a public STUN server and may need a TURN service for restrictive networks.
- `GET /health` — service health.

Passwords must be 12–128 characters. Passwords are hashed with Argon2; the API never returns password hashes. Access tokens expire after 30 minutes by default. Configure with `CHATWAVE_ACCESS_TOKEN_MINUTES`.

Example registration:
```bash
curl -X POST http://127.0.0.1:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","password":"a-long-unique-password","display_name":"Your Name"}'
```

Pass the returned token as `Authorization: Bearer YOUR_TOKEN` when calling profile endpoints.

## Tests
```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -q
```

## Security notes
- Set a strong, private `CHATWAVE_SECRET_KEY`; production mode refuses to start without it.
- Configure `CHATWAVE_CORS_ORIGINS` to the exact deployed web origins.
- Conversation membership is checked on REST and WebSocket access. Live WebSocket fan-out is currently process-local; use a shared pub/sub layer before running multiple API workers. WebSocket access tokens are short-lived and must only be sent over TLS in production.
- Add HTTPS, rate limiting, abuse controls, secret management, backups, and security review before public deployment.
- Message text is currently stored as server-readable content. End-to-end encryption is NOT implemented; do not use this for sensitive private communication yet.
- Media message types are metadata only; upload storage, virus scanning and signed download URLs still need implementation.
- Push delivery, stories, production presence, TURN relay deployment, full server-channel chat/invites, a hosted bot runtime and audited per-device E2EE are still outstanding.

## Roadmap
1. Authentication and profiles — implemented
2. Persistent private/group conversations, message history, authorization and live WebSockets — initial implementation
3. Media uploads and voice notes — pending
4. Push notifications and reliable multi-device presence — pending
5. Initial browser WebRTC voice/video calling and WebSocket signalling — implemented; production TURN and call reliability work pending
6. Stories — pending; message reactions — implemented
7. Audited end-to-end encryption with per-device keys — pending


## GitHub Actions test and public preview

The `.github/workflows/chatwave-test-tunnel.yml` workflow runs backend tests, Python compilation, frontend JavaScript syntax checks, and required-file checks on pushes and pull requests.

To start a temporary public preview:
1. Open **Actions → ChatWave Test + tunnl.gg Preview**.
2. Select **Run workflow** on the `main` branch.
3. Wait for the test job, then open the **Start protected tunnl.gg preview** job.
4. Copy the `https://…tunnl.gg` URL and the username/password printed in that job's log.

The preview serves the web client and proxies REST API, health checks and WebSocket traffic to FastAPI through one HTTPS tunnel. It is password-protected and the workflow keeps it alive for up to three hours. The tunnel closes when the job ends; tunnl.gg free tunnels also have service-side lifetime and idle limits. A `TUNNLGG_PREVIEW_PASSWORD` repository Actions secret can be configured to reuse a password; otherwise a random password is generated for each run.

This is a temporary development preview, not a production deployment. Do not put real user data in it. GitHub Actions logs contain the temporary preview credentials, so share the run logs only with trusted testers.

## Wave AI
Wave AI is available to signed-in users from the web chat header. It sends the last 20 turns to the FastAPI backend, which calls Groq using the `openai/gpt-oss-20b` model. The Groq credential is never sent to the browser.

For local development, set `GROQ_SECRET` in the backend process environment. For the temporary GitHub Actions preview, add a repository Actions secret named `GROQ_SECRET` under **Settings → Secrets and variables → Actions**. If it is missing, Wave AI returns a clear configuration error; ordinary messaging continues to work.

Groq model/API reference: https://console.groq.com/docs/reasoning
