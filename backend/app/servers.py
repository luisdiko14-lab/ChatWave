import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .auth import get_current_user
from .db import database_connection
from .schemas import UserProfile

router = APIRouter(tags=["servers", "bots"])


def now():
    return datetime.now(timezone.utc).isoformat()


def server_member(db, server_id, user_id):
    row = db.execute("SELECT 1 FROM server_members WHERE server_id=? AND user_id=?", (server_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Server not found.")
    return row


def server_owner(db, server_id, user_id):
    row = db.execute("SELECT owner_id FROM servers WHERE id=?", (server_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Server not found.")
    if row["owner_id"] != user_id:
        raise HTTPException(403, "Only the server owner can do this.")
    return row


class ServerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)


class ServerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)


class ChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    kind: str = Field(default="text", pattern="^(text|voice)$")
    topic: str = Field(default="", max_length=200)


class RoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    permissions: list[str] = Field(default_factory=list, max_length=40)


class MemberRoleUpdate(BaseModel):
    role_id: str


class BotCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=500)


class BotUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=500)


class BotPermissions(BaseModel):
    permissions: list[str] = Field(default_factory=list, max_length=40)


@router.post("/servers", status_code=201)
def create_server(body: ServerCreate, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    sid, stamp = str(uuid.uuid4()), now()
    db.execute("INSERT INTO servers(id,name,description,owner_id,created_at) VALUES(?,?,?,?,?)", (sid, body.name.strip(), body.description.strip(), user.id, stamp))
    db.execute("INSERT INTO server_members(server_id,user_id,joined_at) VALUES(?,?,?)", (sid, user.id, stamp))
    db.execute("INSERT INTO server_roles(id,server_id,name,permissions,position,created_at) VALUES(?,?,?,?,?,?)", (str(uuid.uuid4()), sid, "@everyone", '["view_channels","read_messages"]', 0, stamp))
    db.execute("INSERT INTO server_channels(id,server_id,name,kind,created_at) VALUES(?,?,?,?,?)", (str(uuid.uuid4()), sid, "general", "text", stamp))
    db.commit()
    return {"id": sid, "name": body.name.strip(), "description": body.description.strip(), "owner_id": user.id, "created_at": stamp}


@router.get("/servers")
def list_servers(user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    rows = db.execute("""SELECT s.id,s.name,s.description,s.owner_id,s.created_at,
      (SELECT COUNT(*) FROM server_members m WHERE m.server_id=s.id) member_count
      FROM servers s JOIN server_members mine ON mine.server_id=s.id WHERE mine.user_id=? ORDER BY s.created_at DESC""", (user.id,)).fetchall()
    return [dict(r) for r in rows]


@router.get("/servers/{server_id}")
def get_server(server_id: str, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    server_member(db, server_id, user.id)
    row = db.execute("SELECT * FROM servers WHERE id=?", (server_id,)).fetchone()
    channels = db.execute("SELECT id,name,kind,topic,position FROM server_channels WHERE server_id=? ORDER BY position,name", (server_id,)).fetchall()
    roles = db.execute("SELECT id,name,permissions,position FROM server_roles WHERE server_id=? ORDER BY position DESC", (server_id,)).fetchall()
    return {**dict(row), "channels":[dict(x) for x in channels], "roles":[{**dict(x),"permissions":json.loads(x["permissions"])} for x in roles]}


@router.patch("/servers/{server_id}")
def update_server(server_id: str, body: ServerUpdate, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    server_owner(db, server_id, user.id)
    fields, values = [], []
    for key in ("name", "description"):
        value = getattr(body, key)
        if value is not None:
            fields.append(key+"=?"); values.append(value.strip())
    if fields:
        values.append(server_id)
        db.execute("UPDATE servers SET "+",".join(fields)+" WHERE id=?", values); db.commit()
    return get_server(server_id, user, db)


@router.get("/servers/{server_id}/members")
def list_server_members(server_id: str, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    server_member(db, server_id, user.id)
    rows = db.execute("""SELECT u.id,u.display_name,u.avatar_url,m.nickname,m.joined_at,
      (SELECT json_group_array(r.name) FROM server_member_roles mr JOIN server_roles r ON r.id=mr.role_id WHERE mr.server_id=m.server_id AND mr.user_id=m.user_id) roles
      FROM server_members m JOIN users u ON u.id=m.user_id WHERE m.server_id=? ORDER BY m.joined_at""", (server_id,)).fetchall()
    return [{**dict(r),"roles":json.loads(r["roles"] or "[]")} for r in rows]


@router.post("/servers/{server_id}/members/{member_id}", status_code=201)
def add_server_member(server_id: str, member_id: str, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    server_owner(db, server_id, user.id)
    if not db.execute("SELECT 1 FROM users WHERE id=?", (member_id,)).fetchone():
        raise HTTPException(404, "User not found.")
    db.execute("INSERT OR IGNORE INTO server_members(server_id,user_id,joined_at) VALUES(?,?,?)", (server_id,member_id,now()))
    db.commit()
    return {"server_id":server_id,"user_id":member_id,"joined":True}


@router.post("/servers/{server_id}/channels", status_code=201)
def create_channel(server_id: str, body: ChannelCreate, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    server_owner(db, server_id, user.id)
    cid = str(uuid.uuid4())
    db.execute("INSERT INTO server_channels(id,server_id,name,kind,topic,created_at) VALUES(?,?,?,?,?,?)", (cid,server_id,body.name.lower(),body.kind,body.topic,now()))
    db.commit()
    return {"id":cid,"server_id":server_id,"name":body.name.lower(),"kind":body.kind,"topic":body.topic}


@router.post("/servers/{server_id}/roles", status_code=201)
def create_role(server_id: str, body: RoleCreate, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    server_owner(db, server_id, user.id)
    allowed = {"view_channels","read_messages","send_messages","manage_channels","manage_roles","manage_members","manage_server","connect_voice","speak"}
    if not set(body.permissions).issubset(allowed):
        raise HTTPException(422, "Unknown permission.")
    rid = str(uuid.uuid4())
    try:
        db.execute("INSERT INTO server_roles(id,server_id,name,permissions,position,created_at) VALUES(?,?,?,?,?,?)", (rid,server_id,body.name.strip(),json.dumps(sorted(set(body.permissions))),1,now()))
        db.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "A role with that name already exists.")
    return {"id":rid,"server_id":server_id,"name":body.name.strip(),"permissions":sorted(set(body.permissions))}


@router.put("/servers/{server_id}/members/{member_id}/roles")
def assign_role(server_id: str, member_id: str, body: MemberRoleUpdate, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    server_owner(db, server_id, user.id)
    if not db.execute("SELECT 1 FROM server_members WHERE server_id=? AND user_id=?", (server_id,member_id)).fetchone():
        raise HTTPException(404, "Server member not found.")
    if not db.execute("SELECT 1 FROM server_roles WHERE id=? AND server_id=?", (body.role_id,server_id)).fetchone():
        raise HTTPException(404, "Role not found.")
    db.execute("INSERT OR IGNORE INTO server_member_roles(server_id,user_id,role_id) VALUES(?,?,?)", (server_id,member_id,body.role_id)); db.commit()
    return {"server_id":server_id,"user_id":member_id,"role_id":body.role_id}


@router.post("/bot/create", status_code=201)
def create_bot(body: BotCreate, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    bot_id, token, stamp = str(uuid.uuid4()), "cw_bot_"+secrets.token_urlsafe(32), now()
    db.execute("INSERT INTO server_bots(id,owner_id,name,description,token_hash,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", (bot_id,user.id,body.name.strip(),body.description.strip(),hashlib.sha256(token.encode()).hexdigest(),stamp,stamp))
    db.commit()
    return {"id":bot_id,"name":body.name.strip(),"description":body.description.strip(),"token":token,"warning":"Copy this token now. It will not be shown again."}


@router.get("/bot/list")
def list_bots(user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    """List bots owned by the authenticated user without exposing token hashes."""
    rows = db.execute(
        "SELECT id,name,description,permissions,created_at,updated_at FROM server_bots WHERE owner_id=? ORDER BY created_at DESC",
        (user.id,),
    ).fetchall()
    return [{**dict(row), "permissions": json.loads(row["permissions"] or "[]")} for row in rows]


@router.patch("/bot/edit")
def edit_bot(bot_id: str = Query(...), body: BotUpdate = None, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    bot = db.execute("SELECT * FROM server_bots WHERE id=? AND owner_id=?", (bot_id,user.id)).fetchone()
    if bot is None: raise HTTPException(404, "Bot not found.")
    body = body or BotUpdate()
    name = body.name.strip() if body.name else bot["name"]
    description = body.description.strip() if body.description is not None else bot["description"]
    db.execute("UPDATE server_bots SET name=?,description=?,updated_at=? WHERE id=?", (name,description,now(),bot_id)); db.commit()
    return {"id":bot_id,"name":name,"description":description}


@router.put("/bot/add/{botid}/permissions")
def set_bot_permissions(botid: str, body: BotPermissions | None = None, perms: str | None = Query(default=None), user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    allowed = {"view_channels","read_messages","send_messages","manage_channels","manage_roles","manage_members","manage_server","connect_voice","speak"}
    if body is None and perms is None:
        raise HTTPException(422, "Provide permissions in JSON or with ?perms=read_messages,send_messages.")
    requested = body.permissions if body is not None else [item.strip() for item in perms.split(",") if item.strip()]
    if not set(requested).issubset(allowed): raise HTTPException(422, "Unknown permission.")
    bot = db.execute("SELECT id FROM server_bots WHERE id=? AND owner_id=?", (botid,user.id)).fetchone()
    if bot is None: raise HTTPException(404, "Bot not found.")
    perms_list = sorted(set(requested))
    db.execute("UPDATE server_bots SET permissions=?,updated_at=? WHERE id=?", (json.dumps(perms_list),now(),botid)); db.commit()
    return {"bot_id":botid,"permissions":perms_list}


@router.post("/servers/{server_id}/bots/{botid}", status_code=201)
def install_bot(server_id: str, botid: str, user: UserProfile = Depends(get_current_user), db: sqlite3.Connection = Depends(database_connection)):
    server_owner(db, server_id, user.id)
    bot = db.execute("SELECT id,owner_id,permissions FROM server_bots WHERE id=?", (botid,)).fetchone()
    if bot is None: raise HTTPException(404, "Bot not found.")
    if bot["owner_id"] != user.id: raise HTTPException(403, "Only the bot owner can install this bot in this initial version.")
    db.execute("INSERT OR REPLACE INTO server_bot_installs(server_id,bot_id,installed_by,permissions,installed_at) VALUES(?,?,?,?,?)", (server_id,botid,user.id,bot["permissions"],now()))
    db.commit()
    return {"server_id":server_id,"bot_id":botid,"permissions":json.loads(bot["permissions"])}
