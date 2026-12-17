"""Optional Supabase accounts and saved lists.

Guest mode is the default. When ``SUPABASE_URL`` and ``SUPABASE_ANON_KEY``
are configured, users can sign up and their likes, passes, watchlist, and seen
history are stored in Postgres and restored on the next sign-in.

The module never raises at import time and never blocks the app: if the
``supabase`` package is missing, the project is not configured, or the tables
have not been created yet, callers fall back to session-only state.
"""

from __future__ import annotations

import os

import streamlit as st

try:
    from supabase import create_client
except ImportError:  # pragma: no cover - depends on the environment
    create_client = None

CLIENT_KEY = "supabase_client"
ACTION_LIKE = "like"
ACTION_PASS = "pass"
ACTION_WATCHLIST = "watchlist"
ACTION_SEEN = "seen"


def _setting(name):
    try:
        value = st.secrets.get(name, "")
    except Exception:
        value = ""
    return str(value or os.getenv(name, "")).strip()


def is_configured():
    """True when the client library and both secrets are available."""
    return bool(
        create_client
        and _setting("SUPABASE_URL")
        and _setting("SUPABASE_ANON_KEY")
    )


def client():
    """Return one Supabase client per browser session (it holds the token)."""
    if not is_configured():
        return None
    cached = st.session_state.get(CLIENT_KEY)
    if cached is None:
        cached = create_client(
            _setting("SUPABASE_URL"), _setting("SUPABASE_ANON_KEY")
        )
        st.session_state[CLIENT_KEY] = cached
    return cached


def current_user():
    return st.session_state.get("user")


def _remember(user):
    st.session_state.user = {"id": user.id, "email": user.email}


def sign_in(email, password):
    """Sign in and remember the user. Raises on bad credentials."""
    result = client().auth.sign_in_with_password(
        {"email": email, "password": password}
    )
    if result.user is None or result.session is None:
        raise RuntimeError("Supabase did not return a session.")
    _remember(result.user)
    return st.session_state.user


def sign_up(email, password):
    """Create an account.

    With email confirmation disabled, Supabase returns a session and the user
    is signed in immediately. Returns ``True`` when signed in, ``False`` when
    the project requires email confirmation.
    """
    result = client().auth.sign_up({"email": email, "password": password})
    if result.session is not None and result.user is not None:
        _remember(result.user)
        return True
    return False


def sign_out():
    try:
        auth = client()
        if auth is not None:
            auth.auth.sign_out()
    except Exception:
        # A dead token should still clear the local session.
        pass
    st.session_state.pop(CLIENT_KEY, None)


def load_progress(user_id):
    """Return ``{"likes", "passes", "watchlist", "seen"}`` movie id lists."""
    rows = (
        client()
        .table("movie_actions")
        .select("movie_id,action,created_at")
        .eq("user_id", user_id)
        .order("created_at")
        .execute()
        .data
        or []
    )
    likes, passes, watchlist, seen = [], [], [], []
    for row in rows:
        action = row.get("action")
        movie_id = int(row["movie_id"])
        if action == ACTION_LIKE:
            likes.append(movie_id)
        elif action == ACTION_PASS:
            passes.append(movie_id)
        elif action == ACTION_WATCHLIST:
            watchlist.append(movie_id)
        elif action == ACTION_SEEN:
            seen.append(movie_id)
    return {
        "likes": likes,
        "passes": passes,
        "watchlist": watchlist,
        "seen": seen,
    }


def save_action(user_id, movie_id, action):
    """Idempotently record one like, pass, watchlist, or seen entry."""
    (
        client()
        .table("movie_actions")
        .upsert(
            {
                "user_id": user_id,
                "movie_id": int(movie_id),
                "action": action,
            },
            on_conflict="user_id,movie_id,action",
        )
        .execute()
    )


def save_actions(user_id, movie_ids, action):
    """Idempotently record several entries in one request."""
    rows = [
        {
            "user_id": user_id,
            "movie_id": int(movie_id),
            "action": action,
        }
        for movie_id in dict.fromkeys(int(value) for value in movie_ids)
    ]
    if not rows:
        return
    (
        client()
        .table("movie_actions")
        .upsert(rows, on_conflict="user_id,movie_id,action")
        .execute()
    )


def delete_action(user_id, movie_id, action):
    (
        client()
        .table("movie_actions")
        .delete()
        .eq("user_id", user_id)
        .eq("movie_id", int(movie_id))
        .eq("action", action)
        .execute()
    )


def clear_action(user_id, action):
    (
        client()
        .table("movie_actions")
        .delete()
        .eq("user_id", user_id)
        .eq("action", action)
        .execute()
    )
