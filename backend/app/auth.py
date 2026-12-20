import sqlite3
import uuid
from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .db import database_connection
from .schemas import AuthResponse, LoginRequest, RegisterRequest, UserProfile, UserProfileUpdate
from .security import (
    ACCESS_TOKEN_MINUTES,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

router = APIRouter(tags=["authentication and profiles"])
bearer_scheme = HTTPBearer(auto_error=False)


def _profile(row: sqlite3.Row) -> UserProfile:
    return UserProfile(
        id=row["id"],
        email=row["email"],
        display_name=row["display_name"],
        bio=row["bio"],
        avatar_url=row["avatar_url"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    connection: sqlite3.Connection = Depends(database_connection),
) -> UserProfile:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Valid bearer token required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = payload.get("sub")
        if payload.get("type") != "access" or not isinstance(user_id, str):
            raise unauthorized
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized
    row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise unauthorized
    return _profile(row)


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    connection: sqlite3.Connection = Depends(database_connection),
):
    email = str(body.email).strip().lower()
    user_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    try:
        connection.execute(
            """INSERT INTO users (id, email, password_hash, display_name, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (user_id, email, hash_password(body.password), body.display_name, now, now),
        )
        connection.commit()
    except sqlite3.IntegrityError:
        connection.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return AuthResponse(
        access_token=create_access_token(user_id),
        expires_in=ACCESS_TOKEN_MINUTES * 60,
        user=_profile(row),
    )


@router.post("/auth/login", response_model=AuthResponse)
def login(
    body: LoginRequest,
    connection: sqlite3.Connection = Depends(database_connection),
):
    email = str(body.email).strip().lower()
    row = connection.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    # A dummy Argon2 verification reduces the timing difference for unknown emails.
    if row is None:
        verify_password(body.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    if not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    return AuthResponse(
        access_token=create_access_token(row["id"]),
        expires_in=ACCESS_TOKEN_MINUTES * 60,
        user=_profile(row),
    )


@router.get("/users/me", response_model=UserProfile)
def read_my_profile(current_user: UserProfile = Depends(get_current_user)):
    return current_user


@router.patch("/users/me", response_model=UserProfile)
def update_my_profile(
    body: UserProfileUpdate,
    current_user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Provide at least one profile field to update.")
    if ("display_name" in changes and changes["display_name"] is None) or ("bio" in changes and changes["bio"] is None):
        raise HTTPException(status_code=422, detail="display_name and bio cannot be null.")
    fields = list(changes)
    assignments = ", ".join(f"{field} = ?" for field in fields)
    values = [changes[field] for field in fields]
    values.extend([datetime.now(timezone.utc).isoformat(), current_user.id])
    connection.execute(
        f"UPDATE users SET {assignments}, updated_at = ? WHERE id = ?",
        values,
    )
    connection.commit()
    row = connection.execute("SELECT * FROM users WHERE id = ?", (current_user.id,)).fetchone()
    return _profile(row)


# One fixed dummy hash is generated at process startup for unknown-account login checks.
_DUMMY_PASSWORD_HASH = hash_password("chatwave-dummy-password-not-a-real-account")


@router.get("/users")
def list_users(
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=30, ge=1, le=50),
    current_user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    """Search the authenticated ChatWave member directory by display name or email."""
    term = q.strip().lower()
    if len(term) < 2:
        return []
    pattern = "%" + term.replace("%", "\\%").replace("_", "\\_") + "%"
    rows = connection.execute(
        """SELECT * FROM users
           WHERE id != ? AND (lower(display_name) LIKE ? ESCAPE '\\'
                              OR lower(email) LIKE ? ESCAPE '\\')
           ORDER BY lower(display_name), lower(email) LIMIT ?""",
        (current_user.id, pattern, pattern, limit),
    ).fetchall()
    return [_profile(row) for row in rows]


@router.get("/users/search", response_model=UserProfile)
def search_user_by_email(
    email: str = Query(min_length=3, max_length=254),
    current_user: UserProfile = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(database_connection),
):
    """Find a ChatWave user by exact email so authenticated users can start a direct chat."""
    normalized_email = email.strip().lower()
    row = connection.execute(
        "SELECT * FROM users WHERE email = ? AND id != ?",
        (normalized_email, current_user.id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No other ChatWave user was found with that email.")
    return _profile(row)
