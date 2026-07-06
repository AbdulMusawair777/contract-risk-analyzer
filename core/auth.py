"""
Authentication and user management.
Passwords hashed with bcrypt. Sessions tracked via Streamlit session_state
(JWT included for completeness / future API use).
"""
import bcrypt
import jwt
import os
import re
from datetime import datetime, timedelta, timezone
from core.database import get_connection, init_db, log_action

JWT_SECRET = os.environ.get("JWT_SECRET", "dev-secret-change-me")
JWT_ALGO = "HS256"
TOKEN_EXPIRY_HOURS = 24

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    pass


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))


def _validate_registration(username, email, password):
    if not username or len(username) < 3:
        raise AuthError("Username must be at least 3 characters.")
    if not EMAIL_RE.match(email or ""):
        raise AuthError("Please enter a valid email address.")
    if not password or len(password) < 8:
        raise AuthError("Password must be at least 8 characters.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
        raise AuthError("Password must contain both letters and numbers.")


def register_user(username: str, email: str, password: str, full_name: str = "", role: str = "user") -> dict:
    init_db()
    username = username.strip()
    email = email.strip().lower()
    _validate_registration(username, email, password)

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE username = ? OR email = ?", (username, email)
        ).fetchone()
        if existing:
            raise AuthError("A user with that username or email already exists.")

        cur = conn.execute(
            """INSERT INTO users (username, email, password_hash, full_name, role, created_at, is_active)
               VALUES (?, ?, ?, ?, ?, ?, 1)""",
            (username, email, _hash_password(password), full_name.strip(), role, datetime.now(timezone.utc).isoformat()),
        )
        user_id = cur.lastrowid

    log_action(user_id, "user_registered", {"username": username})
    return get_user_by_id(user_id)


def login_user(username_or_email: str, password: str) -> dict:
    init_db()
    identifier = username_or_email.strip().lower()

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE (LOWER(username) = ? OR LOWER(email) = ?) AND is_active = 1",
            (identifier, identifier),
        ).fetchone()

    if row is None or not _verify_password(password, row["password_hash"]):
        raise AuthError("Invalid username/email or password.")

    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET last_login = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), row["id"]),
        )

    log_action(row["id"], "user_login")

    user = dict(row)
    user.pop("password_hash", None)
    user["token"] = generate_token(user)
    return user


def generate_token(user: dict) -> str:
    payload = {
        "user_id": user["id"],
        "username": user["username"],
        "role": user["role"],
        "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRY_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)


def verify_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])
    except jwt.ExpiredSignatureError:
        raise AuthError("Session expired. Please log in again.")
    except jwt.InvalidTokenError:
        raise AuthError("Invalid session token.")


def get_user_by_id(user_id: int) -> dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        return None
    user = dict(row)
    user.pop("password_hash", None)
    return user


def update_profile(user_id: int, full_name: str = None, email: str = None) -> dict:
    fields, values = [], []
    if full_name is not None:
        fields.append("full_name = ?")
        values.append(full_name.strip())
    if email is not None:
        email = email.strip().lower()
        if not EMAIL_RE.match(email):
            raise AuthError("Please enter a valid email address.")
        fields.append("email = ?")
        values.append(email)

    if not fields:
        return get_user_by_id(user_id)

    values.append(user_id)
    with get_connection() as conn:
        conn.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", values)

    log_action(user_id, "profile_updated")
    return get_user_by_id(user_id)


def change_password(user_id: int, old_password: str, new_password: str):
    with get_connection() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None or not _verify_password(old_password, row["password_hash"]):
        raise AuthError("Current password is incorrect.")
    if len(new_password) < 8:
        raise AuthError("New password must be at least 8 characters.")

    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (_hash_password(new_password), user_id),
        )
    log_action(user_id, "password_changed")


def is_admin(user: dict) -> bool:
    return bool(user) and user.get("role") == "admin"


def require_admin(user: dict):
    if not is_admin(user):
        raise AuthError("Admin access required for this action.")


def list_all_users() -> list:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, username, email, full_name, role, created_at, last_login, is_active FROM users ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def set_user_active(admin_user: dict, target_user_id: int, is_active: bool):
    require_admin(admin_user)
    with get_connection() as conn:
        conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if is_active else 0, target_user_id))
    log_action(admin_user["id"], "user_status_changed", {"target": target_user_id, "active": is_active})


def set_user_role(admin_user: dict, target_user_id: int, role: str):
    require_admin(admin_user)
    if role not in ("user", "admin"):
        raise AuthError("Invalid role.")
    with get_connection() as conn:
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, target_user_id))
    log_action(admin_user["id"], "user_role_changed", {"target": target_user_id, "role": role})
