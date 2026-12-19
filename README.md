# ChatWave

Neon-dark messaging app for Android and Web.

## Stack
- Android: Kotlin + Jetpack Compose
- Web: HTML, CSS and JavaScript
- Backend: Python FastAPI + WebSockets

## Starter features
- FastAPI health endpoint and room-based WebSocket broadcast prototype
- Neon-dark web chat shell connected to the WebSocket endpoint
- Native Android Compose starter screen

## Run the backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
API docs: http://127.0.0.1:8000/docs

## Run the web client
Serve the `web` folder with a static web server and open its index page.
Change `WS_URL` in `web/app.js` if your backend is not at localhost:8000.

## Android
Open the `android` folder in Android Studio and sync Gradle.

## Security and limitations
This is a development scaffold, not a production messaging service. WebSocket rooms are in-memory and unauthenticated; messages are not persisted; media upload, push notifications, calls, stories, and end-to-end encryption are not implemented yet. Do not send private information through this prototype.

## Roadmap
1. Authentication, profiles and device sessions
2. PostgreSQL persistence and message history
3. Authorized private and group messaging
4. Media uploads and voice notes
5. Push notifications and online presence
6. WebRTC voice/video calls
7. Stories and reactions
8. Audited end-to-end encryption with per-device keys
