from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from . import storage


PASSWORD_ITERATIONS = 600_000
SESSION_HOURS = 12
DUMMY_SALT = bytes.fromhex("f1e2d3c4b5a697887766554433221100")
DUMMY_HASH = bytes.fromhex("0" * 64)


def validate_username(value: str) -> str:
    username = value.strip()
    if not 1 <= len(username) <= 64:
        raise ValueError("Username must be between 1 and 64 characters.")
    if any(ord(character) < 32 or ord(character) == 127 for character in username):
        raise ValueError("Username cannot contain control characters.")
    return username


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str, int]:
    validate_password(password)
    actual_salt = salt or secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), actual_salt, PASSWORD_ITERATIONS
    )
    return actual_salt.hex(), derived.hex(), PASSWORD_ITERATIONS


def validate_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters.")
    if len(password) > 1024:
        raise ValueError("Password must be no more than 1024 characters.")
    if password.strip() != password:
        raise ValueError("Password cannot start or end with whitespace.")


def verify_password(password: str, user: dict[str, object] | None) -> bool:
    if user is None:
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), DUMMY_SALT, PASSWORD_ITERATIONS
        )
        hmac.compare_digest(candidate, DUMMY_HASH)
        return False
    try:
        salt = bytes.fromhex(str(user["password_salt"]))
        expected = bytes.fromhex(str(user["password_hash"]))
        iterations = int(user["password_iterations"])
    except (ValueError, KeyError, TypeError):
        return False
    if iterations < 100_000 or iterations > 2_000_000 or len(salt) != 16:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(candidate, expected)


def create_session() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).isoformat(
        timespec="seconds"
    )
    storage.create_auth_session(token_hash, expires_at)
    return token, token_hash


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def reset_password(username: str, password: str) -> None:
    validate_password(password)
    user = storage.get_auth_user()
    if user is None:
        raise RuntimeError("No account has been set up yet. Start the app and create one first.")
    salt, password_hash, iterations = hash_password(password)
    with storage.connection() as db:
        db.execute(
            """
            UPDATE auth_users SET username = ?, password_salt = ?,
                password_hash = ?, password_iterations = ? WHERE id = 1
            """,
            (validate_username(username), salt, password_hash, iterations),
        )
        db.execute("DELETE FROM auth_sessions")

