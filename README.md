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
- The current WebSocket room demo is still unauthenticated, in-memory, and not private. Do not use it for real messages.
- Add HTTPS, rate limiting, abuse controls, secret management, backups, and security review before public deployment.
- End-to-end encryption, persistent chat messages, media storage, push notifications, and WebRTC calls are not implemented yet. JWT authentication alone is not end-to-end encryption.

## Roadmap
1. Authentication, profiles and device sessions (Phase 2 foundation)
2. Persistent private/group conversations and message authorization
3. Media uploads and voice notes
4. Push notifications and online presence
5. WebRTC voice/video calls
6. Stories and reactions
7. Audited end-to-end encryption with per-device keys
