from collections import defaultdict
from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .auth import router as auth_router
from .db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="ChatWave API", version="0.2.0", lifespan=lifespan)
allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CHATWAVE_CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth_router)

# Temporary demo transport. This remains intentionally separate from authenticated APIs.
rooms: dict[str, set[WebSocket]] = defaultdict(set)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "chatwave-api", "version": "0.2.0"}


@app.websocket("/ws/{room_id}")
async def room_socket(websocket: WebSocket, room_id: str):
    """Unauthenticated in-memory demo broadcast. Do not use for private messages."""
    await websocket.accept()
    rooms[room_id].add(websocket)
    try:
        await websocket.send_json({"type": "system", "text": f"Connected to room {room_id}"})
        while True:
            message = await websocket.receive_json()
            if not isinstance(message, dict) or not isinstance(message.get("text"), str):
                await websocket.send_json({"type": "error", "text": "Expected JSON with a text field"})
                continue
            payload = {"type": "message", "room": room_id, "text": message["text"][:4000]}
            disconnected = []
            for client in list(rooms[room_id]):
                try:
                    await client.send_json(payload)
                except Exception:
                    disconnected.append(client)
            for client in disconnected:
                rooms[room_id].discard(client)
    except WebSocketDisconnect:
        rooms[room_id].discard(websocket)
        if not rooms[room_id]:
            rooms.pop(room_id, None)
