from collections import defaultdict
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="ChatWave API", version="0.1.0")
# Development only. Restrict origins before deployment.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"])
rooms: dict[str, set[WebSocket]] = defaultdict(set)

@app.get("/health")
async def health():
    return {"status": "ok", "service": "chatwave-api", "version": "0.1.0"}

@app.websocket("/ws/{room_id}")
async def room_socket(websocket: WebSocket, room_id: str):
    """Unauthenticated in-memory demo broadcast. Replace before production."""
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
