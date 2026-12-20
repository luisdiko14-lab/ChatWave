import json
import sqlite3
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from .auth import get_current_user
from .db import database_connection, get_connection
from .schemas import UserProfile
from .security import decode_access_token

router = APIRouter(tags=["messaging"])
live_sockets: dict[str, set[WebSocket]] = {}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def require_member(connection: sqlite3.Connection, conversation_id: str, user_id: str):
    row = connection.execute(
        "SELECT role FROM conversation_members WHERE conversation_id = ? AND user_id = ?",
        (conversation_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return row["role"]


class ConversationCreate(BaseModel):
    member_ids: list[str] = Field(min_length=1, max_length=99)
    kind: str = "direct"
    title: str | None = Field(default=None, max_length=80)


class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    message_type: str = Field(default="text", pattern="^(text|image|video|audio|file)$")
    reply_to_id: str | None = None


class ReactionCreate(BaseModel):
    reaction: str = Field(min_length=1, max_length=32)


@router.post("/conversations", status_code=201)
def create_conversation(
    body: ConversationCreate,
    user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    if body.kind not in ("direct", "group"):
        raise HTTPException(status_code=422, detail="kind must be direct or group.")
    members = list(dict.fromkeys([user.id, *body.member_ids]))
    if body.kind == "direct" and len(members) != 2:
        raise HTTPException(status_code=422, detail="A direct conversation has exactly two members.")
    if body.kind == "group" and len(members) < 2:
        raise HTTPException(status_code=422, detail="A group needs at least two members.")
    placeholders = ",".join("?" for _ in members)
    found = connection.execute(
        f"SELECT id FROM users WHERE id IN ({placeholders})", members
    ).fetchall()
    if len(found) != len(members):
        raise HTTPException(status_code=404, detail="One or more users were not found.")
    if body.kind == "direct":
        existing = connection.execute(
            """SELECT c.id FROM conversations c
               JOIN conversation_members a ON a.conversation_id = c.id AND a.user_id = ?
               JOIN conversation_members b ON b.conversation_id = c.id AND b.user_id = ?
               WHERE c.kind = 'direct'
               AND (SELECT COUNT(*) FROM conversation_members m WHERE m.conversation_id = c.id) = 2
               LIMIT 1""",
            (members[0], members[1]),
        ).fetchone()
        if existing:
            return get_conversation(existing["id"], user, connection)
    conversation_id = str(uuid.uuid4())
    connection.execute(
        "INSERT INTO conversations (id, kind, title, created_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (conversation_id, body.kind, body.title.strip() if body.title else None, user.id, now(), now()),
    )
    connection.executemany(
        "INSERT INTO conversation_members (conversation_id, user_id, role) VALUES (?, ?, ?)",
        [(conversation_id, member_id, "owner" if member_id == user.id else "member") for member_id in members],
    )
    connection.commit()
    return get_conversation(conversation_id, user, connection)


def get_conversation(conversation_id: str, user: UserProfile, connection: sqlite3.Connection):
    require_member(connection, conversation_id, user.id)
    row = connection.execute(
        """SELECT c.id, c.kind, c.title, c.created_by, c.created_at, c.updated_at,
                  (SELECT COUNT(*) FROM conversation_members m WHERE m.conversation_id = c.id) AS member_count
           FROM conversations c WHERE c.id = ?""", (conversation_id,)
    ).fetchone()
    members = connection.execute(
        """SELECT u.id, u.display_name, u.avatar_url, cm.role
           FROM conversation_members cm JOIN users u ON u.id = cm.user_id
           WHERE cm.conversation_id = ? ORDER BY cm.joined_at""", (conversation_id,)
    ).fetchall()
    return {**dict(row), "members": [dict(m) for m in members]}


@router.get("/conversations")
def list_conversations(
    user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    rows = connection.execute(
        """SELECT c.id, c.kind, c.title, c.updated_at,
                  (SELECT body FROM messages x WHERE x.conversation_id = c.id AND x.deleted_at IS NULL
                   ORDER BY x.created_at DESC LIMIT 1) AS last_message,
                  (SELECT COUNT(*) FROM conversation_members cm WHERE cm.conversation_id = c.id) AS member_count
           FROM conversations c JOIN conversation_members mine ON mine.conversation_id = c.id
           WHERE mine.user_id = ? ORDER BY c.updated_at DESC""", (user.id,)
    ).fetchall()
    return [dict(row) for row in rows]


@router.get("/conversations/{conversation_id}")
def read_conversation(
    conversation_id: str,
    user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    return get_conversation(conversation_id, user, connection)


@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: str,
    before: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    require_member(connection, conversation_id, user.id)
    if before:
        rows = connection.execute(
            """SELECT m.id, m.conversation_id, m.sender_id, u.display_name AS sender_name,
                      m.body, m.message_type, m.reply_to_id, m.created_at, m.edited_at,
                      (SELECT json_group_array(json_object('user_id', r.user_id, 'reaction', r.reaction))
                       FROM message_reactions r WHERE r.message_id = m.id) AS reactions
               FROM messages m JOIN users u ON u.id = m.sender_id
               WHERE m.conversation_id = ? AND m.deleted_at IS NULL AND m.created_at < ?
               ORDER BY m.created_at DESC LIMIT ?""",
            (conversation_id, before, limit),
        ).fetchall()
    else:
        rows = connection.execute(
            """SELECT m.id, m.conversation_id, m.sender_id, u.display_name AS sender_name,
                      m.body, m.message_type, m.reply_to_id, m.created_at, m.edited_at,
                      (SELECT json_group_array(json_object('user_id', r.user_id, 'reaction', r.reaction))
                       FROM message_reactions r WHERE r.message_id = m.id) AS reactions
               FROM messages m JOIN users u ON u.id = m.sender_id
               WHERE m.conversation_id = ? AND m.deleted_at IS NULL
               ORDER BY m.created_at DESC LIMIT ?""",
            (conversation_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


async def broadcast(conversation_id: str, payload: dict):
    stale = []
    for socket in list(live_sockets.get(conversation_id, set())):
        try:
            await socket.send_json(payload)
        except Exception:
            stale.append(socket)
    for socket in stale:
        live_sockets.get(conversation_id, set()).discard(socket)


@router.post("/conversations/{conversation_id}/messages", status_code=201)
async def send_message(
    conversation_id: str,
    body: MessageCreate,
    user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    require_member(connection, conversation_id, user.id)
    if body.reply_to_id:
        reply = connection.execute(
            "SELECT id FROM messages WHERE id = ? AND conversation_id = ? AND deleted_at IS NULL",
            (body.reply_to_id, conversation_id),
        ).fetchone()
        if reply is None:
            raise HTTPException(status_code=404, detail="Reply target not found.")
    message_id = str(uuid.uuid4())
    created = now()
    connection.execute(
        """INSERT INTO messages (id, conversation_id, sender_id, body, message_type, reply_to_id, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (message_id, conversation_id, user.id, body.body.strip(), body.message_type, body.reply_to_id, created),
    )
    connection.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (created, conversation_id))
    connection.commit()
    payload = {
        "id": message_id, "conversation_id": conversation_id, "sender_id": user.id,
        "sender_name": user.display_name, "body": body.body.strip(),
        "message_type": body.message_type, "reply_to_id": body.reply_to_id, "created_at": created,
        "reactions": [],
    }
    await broadcast(conversation_id, {"type": "message", "message": payload})
    return payload


@router.post("/messages/{message_id}/reactions")
def add_reaction(
    message_id: str,
    body: ReactionCreate,
    user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    row = connection.execute(
        """SELECT m.conversation_id FROM messages m
           JOIN conversation_members cm ON cm.conversation_id = m.conversation_id
           WHERE m.id = ? AND cm.user_id = ? AND m.deleted_at IS NULL""",
        (message_id, user.id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Message not found.")
    connection.execute(
        "INSERT OR IGNORE INTO message_reactions (message_id, user_id, reaction) VALUES (?, ?, ?)",
        (message_id, user.id, body.reaction),
    )
    connection.commit()
    return {"message_id": message_id, "user_id": user.id, "reaction": body.reaction}


@router.delete("/messages/{message_id}")
def delete_message(
    message_id: str,
    user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    row = connection.execute(
        "SELECT conversation_id, sender_id FROM messages WHERE id = ? AND deleted_at IS NULL",
        (message_id,),
    ).fetchone()
    if row is None or row["sender_id"] != user.id:
        raise HTTPException(status_code=404, detail="Message not found.")
    connection.execute("UPDATE messages SET deleted_at = ? WHERE id = ?", (now(), message_id))
    connection.commit()
    return {"deleted": True, "message_id": message_id}


@router.websocket("/ws/conversations/{conversation_id}")
async def conversation_socket(websocket: WebSocket, conversation_id: str, token: str = Query(...)):
    connection = get_connection()
    user_id = None
    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")
        if payload.get("type") != "access" or not isinstance(user_id, str):
            raise ValueError("Invalid token")
        member = connection.execute(
            "SELECT 1 FROM conversation_members WHERE conversation_id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
        if member is None:
            await websocket.close(code=4403)
            return
        await websocket.accept()
        live_sockets.setdefault(conversation_id, set()).add(websocket)
        await websocket.send_json({"type": "connected", "conversation_id": conversation_id})
        while True:
            event = await websocket.receive_json()
            if not isinstance(event, dict):
                continue
            if event.get("type") == "typing":
                await broadcast(conversation_id, {"type": "typing", "user_id": user_id, "active": bool(event.get("active"))})
            elif event.get("type") in {"call_offer", "call_answer", "call_ice", "call_end"}:
                # WebRTC signalling is relayed only to members of this conversation.
                target = event.get("target_user_id")
                if target is not None and (not isinstance(target, str) or not connection.execute(
                    "SELECT 1 FROM conversation_members WHERE conversation_id=? AND user_id=?",
                    (conversation_id, target),
                ).fetchone()):
                    continue
                signal = {"type": event.get("type"), "from_user_id": user_id, "target_user_id": target,
                          "call_id": str(event.get("call_id", ""))[:80]}
                for field in ("sdp", "candidate", "sdp_mid", "sdp_mline_index", "media"):
                    value = event.get(field)
                    if isinstance(value, (str, int)) and len(str(value)) <= 20000:
                        signal[field] = value
                await broadcast(conversation_id, signal)
            elif event.get("type") == "read":
                message_id = event.get("message_id")
                if isinstance(message_id, str):
                    exists = connection.execute(
                        "SELECT 1 FROM messages WHERE id = ? AND conversation_id = ?",
                        (message_id, conversation_id),
                    ).fetchone()
                    if exists:
                        connection.execute(
                            "UPDATE conversation_members SET last_read_message_id = ? WHERE conversation_id = ? AND user_id = ?",
                            (message_id, conversation_id, user_id),
                        )
                        connection.commit()
                        await broadcast(conversation_id, {"type": "read", "user_id": user_id, "message_id": message_id})
    except Exception as exc:
        if isinstance(exc, WebSocketDisconnect):
            pass
        else:
            try:
                await websocket.close(code=4401)
            except Exception:
                pass
    finally:
        if user_id:
            live_sockets.get(conversation_id, set()).discard(websocket)
            if not live_sockets.get(conversation_id):
                live_sockets.pop(conversation_id, None)
        connection.close()
