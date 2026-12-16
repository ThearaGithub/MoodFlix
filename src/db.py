"""SQLite account storage for MoodFlix.

This is the project's Streamlit-native backend storage: it uses Python's
built-in ``sqlite3`` module and the database is created on first use at
``data/moodflix.db`` (gitignored). No separate server or ORM is needed.

Accounts have salted PBKDF2 password hashes (stdlib ``hashlib``/``secrets``).
When a user logs in, their liked, disliked, watchlist, and seen movies are
loaded from SQLite into ``st.session_state`` and saved back on every mutation.
Guest sessions never read or write this database.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "moodflix.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_salt BLOB NOT NULL,
    password_hash BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_movies (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    movie_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('liked', 'disliked', 'watchlist', 'seen')),
    PRIMARY KEY (user_id, movie_id, kind)
);
"""

_KINDS = ("liked", "disliked", "watchlist", "seen")
_PBKDF2_ITERATIONS = 200_000
_MIN_PASSWORD_LENGTH = 6
_MAX_USERNAME_LENGTH = 32


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _ensure_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(_SCHEMA)


def _clean_username(username: str) -> str:
    return " ".join(str(username or "").split())[:_MAX_USERNAME_LENGTH].strip()


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
        dklen=32,
    )


def create_user(username: str, password: str) -> dict:
    """Create an account and return ``{"id", "username"}``.

    Raises ``ValueError`` with a user-facing message for invalid input or a
    duplicate username.
    """
    cleaned = _clean_username(username)
    if not cleaned:
        raise ValueError("Enter a username.")
    if len(cleaned) < 2:
        raise ValueError("Username must be at least 2 characters.")
    if not password or len(password) < _MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at least {_MIN_PASSWORD_LENGTH} characters."
        )

    salt = secrets.token_bytes(16)
    digest = _hash_password(password, salt)
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with closing(_connect()) as connection:
        _ensure_schema(connection)
        try:
            with connection:
                cursor = connection.execute(
                    """
                    INSERT INTO users
                        (username, password_salt, password_hash, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (cleaned, salt, digest, created_at),
                )
        except sqlite3.IntegrityError:
            raise ValueError("That username is already taken.") from None
        user_id = int(cursor.lastrowid)
        row = connection.execute(
            "SELECT id, username FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    return {"id": int(row["id"]), "username": str(row["username"])}


def authenticate_user(username: str, password: str) -> dict | None:
    """Return ``{"id", "username"}`` for valid credentials, else ``None``."""
    cleaned = _clean_username(username)
    if not cleaned or not password:
        return None

    with closing(_connect()) as connection:
        _ensure_schema(connection)
        row = connection.execute(
            """
            SELECT id, username, password_salt, password_hash
            FROM users
            WHERE username = ? COLLATE NOCASE
            """,
            (cleaned,),
        ).fetchone()
    if row is None:
        return None

    candidate = _hash_password(password, bytes(row["password_salt"]))
    if not hmac.compare_digest(candidate, bytes(row["password_hash"])):
        return None
    return {"id": int(row["id"]), "username": str(row["username"])}


def get_user_state(user_id: int) -> dict[str, list[int]]:
    """Return the four saved movie-id lists for an account."""
    state: dict[str, list[int]] = {kind: [] for kind in _KINDS}
    with closing(_connect()) as connection:
        _ensure_schema(connection)
        rows = connection.execute(
            """
            SELECT kind, movie_id
            FROM user_movies
            WHERE user_id = ?
            ORDER BY rowid
            """,
            (int(user_id),),
        ).fetchall()
    for row in rows:
        kind = str(row["kind"])
        if kind in state:
            state[kind].append(int(row["movie_id"]))
    return state


def save_user_state(
    user_id: int,
    liked=(),
    disliked=(),
    watchlist=(),
    seen=(),
) -> bool:
    """Replace an account's saved movie lists in one transaction."""
    with closing(_connect()) as connection:
        _ensure_schema(connection)
        row = connection.execute(
            "SELECT id FROM users WHERE id = ?", (int(user_id),)
        ).fetchone()
        if row is None:
            return False

        values = {
            "liked": liked,
            "disliked": disliked,
            "watchlist": watchlist,
            "seen": seen,
        }
        with connection:
            connection.execute(
                "DELETE FROM user_movies WHERE user_id = ?",
                (int(user_id),),
            )
            for kind in _KINDS:
                ordered: list[int] = []
                seen_ids: set[int] = set()
                for movie_id in values[kind]:
                    try:
                        value = int(movie_id)
                    except (TypeError, ValueError):
                        continue
                    if value not in seen_ids:
                        seen_ids.add(value)
                        ordered.append(value)
                connection.executemany(
                    """
                    INSERT INTO user_movies (user_id, movie_id, kind)
                    VALUES (?, ?, ?)
                    """,
                    [(int(user_id), movie_id, kind) for movie_id in ordered],
                )
    return True


def delete_user(user_id: int) -> bool:
    """Delete an account and all of its movie rows."""
    with closing(_connect()) as connection:
        _ensure_schema(connection)
        with connection:
            cursor = connection.execute(
                "DELETE FROM users WHERE id = ?", (int(user_id),)
            )
    return cursor.rowcount > 0
