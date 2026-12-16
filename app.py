import threading
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from src.data_loader import load_catalog, load_ratings
from src.extras import (
    movie_info_future,
    prefetch_movie_info,
    request_trailer,
)
from src.model import (
    get_model,
    model_metrics,
    predicted_rating,
    ranking_scores,
    similarity_scores,
    taste_match,
    taste_scores,
)
from src import db, store, vision
from src.mood import MOOD_EMOJI, MOOD_GENRES
from src.recommender import recommend
from src.ui import (
    cast_grid,
    clickable_movie_card,
    inject_css,
    movie_card,
    overview_block,
    poster_grid,
    scroll_dialog_to_top,
    taste_meter,
    trailer_block,
    watch_providers_block,
)

LOGO_PATH = Path(__file__).resolve().parent / "assets" / "logo.jpe"

st.set_page_config(
    page_title="MoodFlix",
    page_icon=str(LOGO_PATH),
    layout="wide",
)
inject_css()

PAGES = ["Home", "Discover", "Search", "My Movies", "Insights", "About"]
TEAM = ["Khon Sotheara", "Cheang Youpheng", "Chea Sela", "Khann Udomvirak"]
ACCOUNT_STATE_KEYS = ("liked", "disliked", "watchlist", "seen")


def go_to(page_name):
    st.session_state.nav = page_name


def go_to_mood(mood):
    """Jump from a Home mood shortcut into Discover with that mood selected."""
    st.session_state.mood = mood
    st.session_state.queue = []
    st.session_state.nav = "Discover"


if "nav" not in st.session_state:
    st.session_state.nav = "Home"
if "user" not in st.session_state:
    st.session_state.user = None
if "user_id" not in st.session_state:
    st.session_state.user_id = None
if "username" not in st.session_state:
    st.session_state.username = None
if "account_notice" not in st.session_state:
    st.session_state.account_notice = None
if "liked" not in st.session_state:
    st.session_state.liked = []
if "disliked" not in st.session_state:
    st.session_state.disliked = []
if "watchlist" not in st.session_state:
    st.session_state.watchlist = []
if "queue" not in st.session_state:
    st.session_state.queue = []
if "seen" not in st.session_state:
    st.session_state.seen = []
if "fresh_batch" not in st.session_state:
    st.session_state.fresh_batch = False
if "search_page" not in st.session_state:
    st.session_state.search_page = 1
if "search_key" not in st.session_state:
    st.session_state.search_key = ""
if "mood" not in st.session_state:
    st.session_state.mood = "Happy"
if "details_movie_id" not in st.session_state:
    st.session_state.details_movie_id = None
if "prefetched_movies" not in st.session_state:
    st.session_state.prefetched_movies = set()


try:
    catalog = load_catalog()
    ratings = load_ratings()
except FileNotFoundError:
    st.error(
        "Movie data was not found. Run `python scripts/download_data.py` "
        "and then refresh this page."
    )
    st.stop()


@st.cache_resource
def warm_model():
    """Train the latent model in the background at startup.

    The first details dialog otherwise pays the ~2.5 s training time while
    the user waits for the "You may like" grid.
    """
    threading.Thread(
        target=get_model, name="mf-model", daemon=True
    ).start()
    return True


warm_model()


def movie_by_id(movie_id):
    match = catalog[catalog["movieId"] == movie_id]
    return match.iloc[0] if not match.empty else None


def catalog_for_ids(movie_ids, newest_first=False):
    """Catalog rows for a saved id list, preserving (or reversing) order."""
    unique = [int(movie_id) for movie_id in dict.fromkeys(movie_ids)]
    if newest_first:
        unique.reverse()
    if not unique:
        return catalog.iloc[0:0]
    order = {movie_id: position for position, movie_id in enumerate(unique)}
    subset = catalog[catalog["movieId"].isin(unique)].copy()
    subset["_order"] = subset["movieId"].map(order)
    return subset.sort_values("_order").drop(columns="_order")


def movie_extras_args(movie):
    """The ``(tmdbId, imdbId, title, year)`` tuple used for extras lookups."""
    year_value = movie.get("year")
    year_value = (
        int(year_value)
        if year_value is not None and pd.notna(year_value)
        else None
    )
    tmdb_value = movie.get("tmdbId")
    tmdb_value = (
        int(tmdb_value)
        if tmdb_value is not None and pd.notna(tmdb_value)
        else None
    )
    imdb_value = movie.get("imdbId")
    imdb_value = (
        str(imdb_value)
        if imdb_value is not None and pd.notna(imdb_value)
        else ""
    )
    return tmdb_value, imdb_value, str(movie.get("title", "")), year_value


def prefetch_picks(picks):
    """Warm the plot/cast cache for posters the user is likely to open."""
    for _, movie in picks.iterrows():
        movie_id = int(movie["movieId"])
        if movie_id in st.session_state.prefetched_movies:
            continue
        st.session_state.prefetched_movies.add(movie_id)
        prefetch_movie_info(*movie_extras_args(movie))


def model_bar_chart(values, axis_title, zero, highlight):
    """Themed bar chart for the model metrics on the Insights page."""
    frame = pd.DataFrame(
        {
            "label": list(values.keys()),
            "value": list(values.values()),
        }
    )
    frame["is_highlight"] = frame["label"] == highlight
    base = alt.Chart(frame).encode(
        x=alt.X("label:N", title=None, sort=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(
            "value:Q",
            title=axis_title,
            scale=alt.Scale(zero=zero),
            axis=alt.Axis(format=".3f"),
        ),
    )
    bars = base.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        color=alt.condition(
            alt.datum.is_highlight,
            alt.value("#e50914"),
            alt.value("#6b1116"),
        ),
        tooltip=[
            alt.Tooltip("label:N", title="Ranker"),
            alt.Tooltip("value:Q", title=axis_title, format=".4f"),
        ],
    )
    labels = base.mark_text(dy=-8, color="#f5f5f5", fontSize=11).encode(
        text=alt.Text("value:Q", format=".3f")
    )
    return (bars + labels).properties(height=260)


def themed_count_chart(
    frame, x_field, y_field, x_title, y_title, angle=0, height=300
):
    """Red-themed Altair bar chart for the Insights catalog distributions."""
    base = alt.Chart(frame).encode(
        x=alt.X(
            f"{x_field}:N",
            title=x_title,
            sort=None,
            axis=alt.Axis(labelAngle=angle),
        ),
        y=alt.Y(f"{y_field}:Q", title=y_title),
    )
    bars = base.mark_bar(
        cornerRadiusTopLeft=4,
        cornerRadiusTopRight=4,
        color="#e50914",
        opacity=0.86,
    ).encode(
        tooltip=[
            alt.Tooltip(f"{x_field}:N", title=x_title or x_field),
            alt.Tooltip(f"{y_field}:Q", title=y_title, format=","),
        ]
    )
    labels = base.mark_text(dy=-8, color="#f5f5f5", fontSize=10).encode(
        text=alt.Text(f"{y_field}:Q", format=",")
    )
    return (bars + labels).properties(height=height)


def model_scatter_chart(actual, predicted, limit=2000):
    """Held-out ratings against the model's guesses, with a perfect-fit line."""
    frame = pd.DataFrame({"actual": actual, "predicted": predicted})
    if len(frame) > limit:
        frame = frame.sample(limit, random_state=0)
    diagonal = pd.DataFrame({"actual": [0.5, 5.0], "predicted": [0.5, 5.0]})
    points = (
        alt.Chart(frame)
        .mark_circle(size=8, opacity=0.35, color="#e50914")
        .encode(
            x=alt.X(
                "actual:Q",
                title="Actual rating",
                scale=alt.Scale(domain=[0.5, 5]),
                axis=alt.Axis(values=[1, 2, 3, 4, 5]),
            ),
            y=alt.Y(
                "predicted:Q",
                title="Predicted rating",
                scale=alt.Scale(domain=[0.5, 5]),
            ),
            tooltip=[
                alt.Tooltip("actual:Q", title="Actual", format=".1f"),
                alt.Tooltip("predicted:Q", title="Predicted", format=".2f"),
            ],
        )
    )
    perfect = (
        alt.Chart(diagonal)
        .mark_line(color="#f5f5f5", strokeDash=[4, 4])
        .encode(x="actual:Q", y="predicted:Q")
    )
    return (points + perfect).properties(height=320)


def may_like_picks(n=6, seed_movie_id=None):
    """Movies ranked for the session user, excluding what is already handled.

    With likes the score is personal (taste + quality); without them it falls
    back to the latent similarity to ``seed_movie_id``.
    """
    scores = (
        ranking_scores(catalog, st.session_state.liked)
        if st.session_state.liked
        else similarity_scores(catalog, seed_movie_id)
        if seed_movie_id is not None
        # No likes and no seed movie: the quality prior alone, so the row can
        # show popular, well-rated starters instead of sitting empty.
        else ranking_scores(catalog, [])
    )
    if scores is None:
        return None

    skip = set(st.session_state.liked) | set(st.session_state.disliked)
    if seed_movie_id is not None:
        skip.add(int(seed_movie_id))
    return (
        catalog.assign(match=scores)
        .loc[lambda frame: ~frame["movieId"].isin(skip)]
        .nlargest(n, "match")
    )


def add_to_watchlist(movie_id):
    movie_id = int(movie_id)
    if movie_id not in st.session_state.watchlist:
        st.session_state.watchlist.append(movie_id)
    persist_action(movie_id, store.ACTION_WATCHLIST)
    save_session_account()


def remove_from_watchlist(movie_id):
    movie_id = int(movie_id)
    st.session_state.watchlist = [
        value for value in st.session_state.watchlist if value != movie_id
    ]
    forget_action(movie_id, store.ACTION_WATCHLIST)
    save_session_account()


def toggle_like(movie_id):
    """Like/unlike a movie from the details dialog."""
    movie_id = int(movie_id)
    if movie_id in st.session_state.liked:
        st.session_state.liked = [
            value for value in st.session_state.liked if value != movie_id
        ]
        forget_action(movie_id, store.ACTION_LIKE)
    else:
        st.session_state.liked.append(movie_id)
        st.session_state.disliked = [
            value for value in st.session_state.disliked if value != movie_id
        ]
        if movie_id not in st.session_state.watchlist:
            st.session_state.watchlist.append(movie_id)
        if movie_id not in st.session_state.seen:
            st.session_state.seen.append(movie_id)
        st.session_state.queue = [
            value for value in st.session_state.queue if value != movie_id
        ]
        persist_action(movie_id, store.ACTION_LIKE)
        forget_action(movie_id, store.ACTION_PASS)
        persist_action(movie_id, store.ACTION_WATCHLIST)
    save_session_account()


def toggle_dislike(movie_id):
    """Dislike/undislike a movie from the details dialog."""
    movie_id = int(movie_id)
    if movie_id in st.session_state.disliked:
        st.session_state.disliked = [
            value for value in st.session_state.disliked if value != movie_id
        ]
        forget_action(movie_id, store.ACTION_PASS)
    else:
        st.session_state.disliked.append(movie_id)
        st.session_state.liked = [
            value for value in st.session_state.liked if value != movie_id
        ]
        st.session_state.watchlist = [
            value for value in st.session_state.watchlist if value != movie_id
        ]
        if movie_id not in st.session_state.seen:
            st.session_state.seen.append(movie_id)
        st.session_state.queue = [
            value for value in st.session_state.queue if value != movie_id
        ]
        persist_action(movie_id, store.ACTION_PASS)
        forget_action(movie_id, store.ACTION_LIKE)
        forget_action(movie_id, store.ACTION_WATCHLIST)
    save_session_account()


def signed_in():
    return st.session_state.get("user")


def user_backend():
    """Return ``"sqlite"`` or ``"supabase"`` for the signed-in account."""
    user = signed_in()
    if not user:
        return None
    return user.get("backend", "supabase")


def _notice(message):
    st.session_state.account_notice = message


def persist_action(movie_id, action):
    """Write one action to Supabase when signed in there; guests stay local."""
    user = signed_in()
    if not user or user_backend() != "supabase":
        return
    try:
        store.save_action(user["id"], movie_id, action)
        st.session_state.account_notice = None
    except Exception:
        _notice(
            "Could not save to Supabase. Run `supabase/schema.sql` in the "
            "Supabase SQL Editor, then try again."
        )


def forget_action(movie_id, action):
    user = signed_in()
    if not user or user_backend() != "supabase":
        return
    try:
        store.delete_action(user["id"], movie_id, action)
    except Exception:
        _notice("Could not update Supabase. Your local change was kept.")


def save_session_account():
    """Persist all movie lists for a local SQLite account."""
    user = signed_in()
    if not user or user_backend() != "sqlite":
        return
    try:
        db.save_user_state(
            user["id"],
            liked=st.session_state.liked,
            disliked=st.session_state.disliked,
            watchlist=st.session_state.watchlist,
            seen=st.session_state.seen,
        )
    except Exception:
        _notice("Could not save account data. Continuing with this session only.")


def clear_movie_state():
    for kind in ACCOUNT_STATE_KEYS:
        st.session_state[kind] = []
    st.session_state.queue = []
    st.session_state.details_movie_id = None
    st.session_state.fresh_batch = False


def apply_progress(progress):
    st.session_state.liked = list(progress.get("likes", []))
    st.session_state.disliked = list(progress.get("passes", []))
    st.session_state.watchlist = list(progress.get("watchlist", []))
    st.session_state.seen = list(progress.get("seen", []))
    st.session_state.queue = []
    st.session_state.details_movie_id = None
    st.session_state.fresh_batch = False


def load_saved_progress():
    user = signed_in()
    if not user:
        return
    try:
        if user_backend() == "sqlite":
            state = db.get_user_state(user["id"])
            apply_progress(
                {
                    "likes": state["liked"],
                    "passes": state["disliked"],
                    "watchlist": state["watchlist"],
                    "seen": state["seen"],
                }
            )
        else:
            apply_progress(store.load_progress(user["id"]))
        st.session_state.account_notice = None
    except Exception:
        if user_backend() == "sqlite":
            _notice("Could not load saved lists. Starting with an empty session.")
        else:
            _notice(
                "Signed in, but saved lists could not be loaded. Run "
                "`supabase/schema.sql` in the Supabase SQL Editor."
            )


def clear_saved(action):
    user = signed_in()
    if not user or user_backend() != "supabase":
        return
    try:
        store.clear_action(user["id"], action)
    except Exception:
        _notice("Could not reset that list in Supabase.")


def _remember_user_aliases():
    user = signed_in()
    st.session_state.user_id = user["id"] if user else None
    st.session_state.username = (
        user.get("username") or user.get("email") if user else None
    )


def _do_sign_in(email, password):
    if not email.strip() or not password:
        st.error("Enter your email and password.")
        return
    try:
        store.sign_in(email.strip(), password)
    except Exception as exc:
        st.error(f"Sign in failed: {exc}")
        return
    _remember_user_aliases()
    st.session_state.account_notice = None
    load_saved_progress()
    st.rerun()


def _do_sign_up(email, password):
    if not email.strip() or not password:
        st.error("Enter an email and a password.")
        return
    if len(password) < 6:
        st.error("Use a password with at least 6 characters.")
        return
    try:
        signed_up = store.sign_up(email.strip(), password)
    except Exception as exc:
        st.error(f"Could not create the account: {exc}")
        return
    if signed_up:
        _remember_user_aliases()
        st.session_state.account_notice = None
        load_saved_progress()
        st.rerun()
    else:
        st.info("Check your email to confirm the account, then sign in.")


def _log_in_sqlite_user(user):
    st.session_state.user = {
        "id": int(user["id"]),
        "username": str(user["username"]),
        "email": str(user["username"]),
        "backend": "sqlite",
    }
    _remember_user_aliases()
    st.session_state.account_notice = None
    load_saved_progress()


def sign_out_user():
    if user_backend() == "supabase":
        store.sign_out()
    st.session_state.user = None
    st.session_state.user_id = None
    st.session_state.username = None
    st.session_state.account_notice = None
    clear_movie_state()


def delete_current_account():
    user = signed_in()
    if not user or user_backend() != "sqlite":
        return
    try:
        db.delete_user(user["id"])
    except Exception:
        _notice("Could not delete the account.")
    else:
        st.session_state.user = None
        st.session_state.user_id = None
        st.session_state.username = None
        st.session_state.account_notice = None
        clear_movie_state()


def render_account():
    """Sidebar sign-in / sign-out, with guest mode as the default."""
    if st.session_state.account_notice:
        st.warning(st.session_state.account_notice)

    user = signed_in()
    if user:
        with st.container(key="mf_account"):
            if user_backend() == "sqlite":
                st.success(f"Logged in as {user['username']}")
                st.caption(
                    "Likes, passes, watchlist, and seen history are saved to "
                    "this account in local SQLite (data/moodflix.db)."
                )
                st.button(
                    "Log out",
                    key="logout_button",
                    on_click=sign_out_user,
                    width="stretch",
                )
                with st.expander("Delete account"):
                    st.caption(
                        "This permanently removes the account and its saved likes, "
                        "watchlist, and seen history from this computer."
                    )
                    confirm_delete = st.checkbox(
                        "I understand this cannot be undone",
                        key="confirm_delete_account",
                    )
                    st.button(
                        "Delete my account",
                        key="delete_account_button",
                        on_click=delete_current_account,
                        disabled=not confirm_delete,
                        width="stretch",
                    )
            else:
                st.caption(f"Signed in as **{user['email']}**")
                st.caption(
                    "Likes and watchlist are saved to this account in Supabase."
                )
                st.button(
                    "Sign out",
                    key="sign_out",
                    on_click=sign_out_user,
                    width="stretch",
                )
        return

    with st.container(key="mf_account"):
        if store.is_configured():
            with st.expander("Sign in to save your lists"):
                email = st.text_input("Email", key="auth_email")
                password = st.text_input(
                    "Password", type="password", key="auth_password"
                )
                sign_in_col, sign_up_col = st.columns(2)
                if sign_in_col.button(
                    "Sign in", key="auth_sign_in", width="stretch"
                ):
                    _do_sign_in(email, password)
                if sign_up_col.button(
                    "Create", key="auth_sign_up", width="stretch"
                ):
                    _do_sign_up(email, password)
                st.caption(
                    "Guest mode: lists reset when the session ends. "
                    "Never reuse a real password here."
                )
            return

        st.caption(
            "Guest mode: likes, passes, watchlist, and seen history are not saved."
        )
        login_tab, signup_tab = st.tabs(["Log in", "Sign up"])
        with login_tab:
            with st.form("login_form", clear_on_submit=False):
                login_username = st.text_input("Username", key="login_username")
                login_password = st.text_input(
                    "Password", type="password", key="login_password"
                )
                login_submitted = st.form_submit_button("Log in", width="stretch")
            if login_submitted:
                try:
                    local_user = db.authenticate_user(
                        login_username, login_password
                    )
                except Exception:
                    st.error(
                        "Account storage is unavailable (check data/ permissions). "
                        "Guest mode still works."
                    )
                else:
                    if local_user is None:
                        st.error("Incorrect username or password.")
                    else:
                        _log_in_sqlite_user(local_user)
                        st.rerun()
        with signup_tab:
            with st.form("signup_form", clear_on_submit=False):
                signup_username = st.text_input(
                    "Choose a username", key="signup_username"
                )
                signup_password = st.text_input(
                    "Choose a password (6+ characters)",
                    type="password",
                    key="signup_password",
                )
                signup_confirm = st.text_input(
                    "Confirm password", type="password", key="signup_confirm"
                )
                signup_submitted = st.form_submit_button(
                    "Create account", width="stretch"
                )
            if signup_submitted:
                if signup_password != signup_confirm:
                    st.error("Passwords do not match.")
                else:
                    try:
                        local_user = db.create_user(
                            signup_username, signup_password
                        )
                    except ValueError as exc:
                        st.error(str(exc))
                    except Exception:
                        st.error(
                            "Could not create the account. Check that data/ is "
                            "writable."
                        )
                    else:
                        _log_in_sqlite_user(local_user)
                        st.rerun()



def refresh_queue():
    # Movies already dealt out in the deck count as seen, so a refresh
    # serves a genuinely fresh batch instead of the same top results.
    for movie_id in st.session_state.queue:
        if movie_id not in st.session_state.seen:
            st.session_state.seen.append(movie_id)

    recommendations = recommend(
        catalog,
        ratings,
        st.session_state.liked,
        st.session_state.disliked,
        mood=st.session_state.mood,
        n=20,
        exclude_ids=st.session_state.seen,
        randomize=True,
        personal_scores=taste_scores(catalog, st.session_state.liked),
    )
    st.session_state.queue = recommendations["movieId"].tolist()
    save_session_account()


def reset_queue():
    st.session_state.queue = []


def clear_history():
    st.session_state.seen = []
    save_session_account()


def set_mood(mood):
    """Apply a mood picked outside the radio (e.g. the camera detector)."""
    st.session_state.mood = mood
    st.session_state.queue = []


def close_movie_details():
    """Forget the selected movie so a dismissed dialog stays closed."""
    st.session_state.details_movie_id = None


@st.fragment(run_every=1.0)
def wait_for_trailer(title, year):
    """Poll the background trailer search; rerun when it has an answer.

    The trailer lookup is the slowest part of the details dialog (YouTube
    regularly takes several seconds), so it runs in a daemon thread. This
    one-second poll keeps the dialog responsive, and its app rerun swaps the
    placeholder for the video once the search finishes.
    """
    _, ready = request_trailer(title, year)
    if ready:
        st.rerun()
    st.caption("Searching YouTube… this usually takes a few seconds.")


@st.dialog("Movie details", width="large", on_dismiss=close_movie_details)
def show_movie_details():
    # The movie comes from session state instead of an argument because a
    # dialog cannot open another dialog: clicking a poster inside this one
    # stores a new id and the dialog's fragment rerun renders that movie.
    movie = movie_by_id(st.session_state.details_movie_id)
    if movie is None:
        st.caption("This movie is no longer available.")
        return

    movie_card(movie)
    tmdb_value, imdb_value, title, year_value = movie_extras_args(movie)

    # Plot and cast only: the slow trailer search is started separately below.
    # The future is shared with the picks grid, so a prefetched movie opens
    # without repeating the same Wikipedia requests.
    with st.spinner("Loading plot and cast…"):
        info = movie_info_future(
            tmdb_value, imdb_value, title, year_value
        ).result()

    overview_block(info.get("overview"))

    match = taste_match(movie["movieId"], st.session_state.liked)
    if match is not None:
        taste_meter(
            match,
            f"Model taste match · {len(st.session_state.liked)} liked",
        )

    estimate = predicted_rating(movie["movieId"], st.session_state.liked)
    if estimate is not None:
        if st.session_state.liked:
            note = "taste-neighbour estimate, usually within about 0.8★"
        else:
            note = "community estimate — like movies in Discover for a personal one"
        st.caption(f"★ Predicted rating: **{estimate:.1f}** · {note}")

    st.divider()
    st.subheader("Trailer")
    trailer = info.get("trailer")
    if trailer is None:
        trailer, trailer_ready = request_trailer(title, year_value)
        if trailer_ready:
            trailer_block(trailer)
        else:
            with st.container():
                wait_for_trailer(title, year_value)
    else:
        trailer_block(trailer)

    st.subheader("Cast")
    cast_grid(info.get("cast") or [])

    if info.get("source") == "TMDB":
        if info.get("trailer"):
            st.caption("Trailer and cast via TMDB.")
        else:
            st.caption("Cast via TMDB · Trailer via YouTube.")
    elif info.get("source") == "web":
        st.caption("Trailer via YouTube · Cast via Wikipedia/Wikidata.")

    st.subheader("Where to watch")
    watch_providers_block(info.get("watch"))

    movie_id = int(movie["movieId"])
    is_liked = movie_id in st.session_state.liked
    is_disliked = movie_id in st.session_state.disliked
    like_col, dislike_col, watch_col = st.columns(3)
    with like_col:
        st.button(
            "Unlike" if is_liked else "👍 Like",
            key=f"dialog_like_{movie_id}",
            on_click=toggle_like,
            args=(movie_id,),
            width="stretch",
            help=(
                "Remove from liked movies."
                if is_liked
                else "Like this movie and add it to your watchlist."
            ),
        )
    with dislike_col:
        st.button(
            "Remove dislike" if is_disliked else "👎 Dislike",
            key=f"dialog_dislike_{movie_id}",
            on_click=toggle_dislike,
            args=(movie_id,),
            width="stretch",
            help=(
                "Remove from disliked movies."
                if is_disliked
                else "Dislike this movie so it is avoided in recommendations."
            ),
        )
    with watch_col:
        if movie_id in st.session_state.watchlist:
            st.button(
                "Remove from watchlist",
                key=f"dialog_remove_{movie_id}",
                on_click=remove_from_watchlist,
                args=(movie_id,),
                width="stretch",
            )
        else:
            st.button(
                "➕ Add to watchlist",
                key=f"dialog_add_{movie_id}",
                on_click=add_to_watchlist,
                args=(movie_id,),
                width="stretch",
            )

    picks = may_like_picks(n=4, seed_movie_id=movie_id)
    if picks is not None and not picks.empty:
        st.divider()
        st.subheader("You may like")
        st.caption(
            "Chosen by the recommendation model"
            + (
                " from your taste profile."
                if st.session_state.liked
                else " as movies with a similar latent signature."
            )
        )
        poster_grid(
            picks,
            columns=4,
            on_select=open_movie_details,
            key_prefix=f"dialog_{movie_id}",
        )
        prefetch_picks(picks)

    # Also adds the floating "↑ Top" button for long dialogs.
    scroll_dialog_to_top(movie_id)


def open_movie_details(movie):
    """Show the details dialog for a clicked poster.

    Only the id is stored here; the dialog itself is opened at the bottom
    of this script. A dialog created inside a widget callback is closed
    again by the rerun that follows the callback.
    """
    st.session_state.details_movie_id = int(movie["movieId"])


with st.sidebar:
    st.image(str(LOGO_PATH), width=96)
    st.title("MoodFlix")
    st.caption("Mood-first movie discovery")
    st.radio("Navigate", PAGES, key="nav")
    st.divider()
    metric_cols = st.columns(2)
    metric_cols[0].metric("Liked", len(st.session_state.liked))
    metric_cols[1].metric("Watchlist", len(st.session_state.watchlist))
    st.divider()
    render_account()

page = st.session_state.nav

if page == "Home":
    st.title("Find a movie that fits your mood.")
    st.write(
        "MoodFlix learns from the movies you like, blends content, rating, "
        "popularity, and collaborative signals, and serves a swipeable shortlist."
    )
    st.button("Start discovering", on_click=go_to, args=("Discover",))

    st.divider()
    st.subheader("Browse by mood")
    st.caption(
        "Pick how you feel for an instant recommendation deck — or open "
        "Discover and use the camera mood check to guess your mood from a photo."
    )
    with st.container(key="mf_moods"):
        mood_names = list(MOOD_GENRES.keys())
        for start in range(0, len(mood_names), 4):
            mood_cols = st.columns(4)
            for column, mood_name in zip(
                mood_cols, mood_names[start : start + 4]
            ):
                column.button(
                    f"{MOOD_EMOJI[mood_name]} {mood_name}",
                    key=f"home_mood_{mood_name}",
                    on_click=go_to_mood,
                    args=(mood_name,),
                    width="stretch",
                )

    st.divider()
    st.subheader("Trending now")
    st.caption(
        "The most-rated movies in the catalog. Click a poster for details, "
        "Like, or Dislike."
    )
    trending = catalog.sort_values(
        ["rating_count", "avg_rating"], ascending=False
    ).head(6)
    if trending.empty:
        st.info("No movies are available in the catalog right now.")
    else:
        poster_grid(
            trending,
            on_select=open_movie_details,
            key_prefix="trending",
        )

    st.subheader("Top rated")
    st.caption(
        "Highest-rated movies with at least 50 ratings. Click a poster for details."
    )
    top_home = (
        catalog[catalog["rating_count"] >= 50]
        .sort_values(["avg_rating", "rating_count"], ascending=False)
        .head(6)
    )
    if top_home.empty:
        st.info("Not enough ratings yet to rank top-rated movies.")
    else:
        poster_grid(
            top_home,
            on_select=open_movie_details,
            key_prefix="toprated",
        )

    st.divider()
    st.subheader("You may like")
    picks = may_like_picks(n=6)
    if picks is None or picks.empty:
        st.caption("The recommendation model is not available right now.")
    else:
        if st.session_state.liked:
            st.caption(
                "Picked by the recommendation model from the "
                f"{len(st.session_state.liked)} movie"
                f"{'s' if len(st.session_state.liked) != 1 else ''} you liked. "
                "Click a poster for details."
            )
        else:
            st.caption(
                "Starter picks ranked by rating quality and popularity. Like a "
                "few movies in Discover and this row becomes personalized."
            )
        poster_grid(
            picks,
            on_select=open_movie_details,
            key_prefix="maylike",
        )
        prefetch_picks(picks)

    st.divider()
    st.subheader("How it works")
    step_cols = st.columns(3)
    steps = [
        (
            "01",
            "Pick your mood",
            "Choose how you are feeling, or let the optional camera suggestion "
            "pick a mood for you.",
        ),
        (
            "02",
            "Like or pass",
            "Swipe through a fresh personalized deck. Liked movies move straight "
            "to your watchlist and sharpen the model.",
        ),
        (
            "03",
            "Save your picks",
            "Log in to keep your likes and history across visits, and export "
            "your watchlist as a CSV.",
        ),
    ]
    for column, (number, title, text) in zip(step_cols, steps):
        with column:
            st.markdown(
                f'<div class="mf-step"><div class="mf-step-num">Step {number}</div>'
                f'<div class="mf-step-title">{title}</div>'
                f'<div class="mf-step-text">{text}</div></div>',
                unsafe_allow_html=True,
            )

    st.divider()
    st.subheader("Catalog snapshot")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Movies", f"{len(catalog):,}")
    with col2:
        st.metric("Ratings", f"{len(ratings):,}")
    with col3:
        st.metric("Genres", catalog["genres"].str.get_dummies(sep="|").shape[1])
    with col4:
        st.metric("Users", f"{ratings['userId'].nunique():,}" if not ratings.empty else "0")

elif page == "Discover":
    st.title("Discover")

    if st.session_state.fresh_batch:
        st.success("Fresh batch loaded — new random picks you haven't been shown yet.")
        st.session_state.fresh_batch = False

    moods = list(MOOD_GENRES.keys())
    st.radio(
        "How are you feeling?",
        moods,
        key="mood",
        horizontal=True,
        format_func=lambda mood: f"{MOOD_EMOJI[mood]} {mood}",
        on_change=reset_queue,
    )

    with st.expander("📷 Detect my mood from a photo", expanded=True):
        st.caption(
            "The browser asks for camera access when this page opens, but "
            "nothing is captured or analysed until you press Take Photo or "
            "upload one. The photo is read on this machine to guess your "
            "expression, then deleted — never stored or uploaded. The mood "
            "buttons above always win."
        )
        if not vision.is_available():
            st.info(vision.INSTALL_HINT)
        else:
            photo = st.camera_input("Look at the camera", key="mood_photo")
            uploaded = st.file_uploader(
                "No webcam? Upload a photo instead",
                type=["jpg", "jpeg", "png"],
                key="mood_photo_upload",
            )
            st.caption(
                "Uploaded photos are read on this machine with the same "
                "privacy rules: analysed for a mood suggestion, then deleted."
            )
            image_source = photo if photo is not None else uploaded
            if image_source is not None:
                with st.spinner("Reading your expression…"):
                    try:
                        suggestion = vision.suggest_mood(image_source.getvalue())
                    except vision.VisionUnavailable:
                        st.info(vision.INSTALL_HINT)
                        suggestion = None
                    except vision.VisionError as exc:
                        st.warning(str(exc))
                        suggestion = None

                if suggestion:
                    taste_meter(
                        suggestion["confidence"],
                        f"{suggestion['emoji']} Looks {suggestion['emotion']}",
                    )
                    st.write(
                        f"Suggested mood: {MOOD_EMOJI[suggestion['mood']]} "
                        f"**{suggestion['mood']}**"
                    )
                    runner_up = suggestion.get("runner_up")
                    if runner_up:
                        st.caption(
                            "Second guess: "
                            f"{MOOD_EMOJI[runner_up['mood']]} "
                            f"{runner_up['mood']} "
                            f"({runner_up['confidence'] * 100:.0f}%)"
                        )
                    st.button(
                        f"Use {suggestion['mood']}",
                        key="use_camera_mood",
                        on_click=set_mood,
                        args=(suggestion["mood"],),
                    )
                    st.caption(
                        f"Expressions map onto {len(vision.CAMERA_MOODS)} of the "
                        f"{len(MOOD_GENRES)} moods. "
                        f"{' and '.join(vision.MANUAL_ONLY_MOODS)} have no facial "
                        "signal — pick those above."
                    )

    if not st.session_state.queue:
        refresh_queue()

    if not st.session_state.queue:
        st.warning("No unseen movies left for this mood. Start over to replay the deck.")
        if st.button("Start over"):
            st.session_state.disliked = []
            st.session_state.seen = []
            st.session_state.queue = []
            clear_saved(store.ACTION_PASS)
            save_session_account()
            st.rerun()
    else:
        current_id = st.session_state.queue[0]
        movie = movie_by_id(current_id)
        if movie is None:
            st.session_state.queue.pop(0)
            st.rerun()

        clickable_movie_card(
            movie,
            on_select=open_movie_details,
            key_prefix="discover",
        )

        mood_name = st.session_state.mood
        movie_genres = set(str(movie.get("genres", "")).split("|"))
        matched_genres = [
            genre
            for genre in MOOD_GENRES.get(mood_name, [])
            if genre in movie_genres
        ]
        if matched_genres:
            st.caption(
                f"{MOOD_EMOJI[mood_name]} {mood_name} mood match · "
                f"{', '.join(matched_genres)}"
            )
        else:
            st.caption(
                f"{MOOD_EMOJI[mood_name]} Picked for your {mood_name} mood by "
                "the full ranking model."
            )
        taste = taste_match(current_id, st.session_state.liked)
        if taste is not None:
            taste_meter(taste, "Model taste match")

        like_col, pass_col, refresh_col = st.columns([1, 1, 2])
        with like_col:
            if st.button("👍 Like", width="stretch"):
                if current_id not in st.session_state.liked:
                    st.session_state.liked.append(current_id)
                if current_id in st.session_state.disliked:
                    st.session_state.disliked = [
                        value
                        for value in st.session_state.disliked
                        if value != current_id
                    ]
                    forget_action(current_id, store.ACTION_PASS)
                if current_id not in st.session_state.seen:
                    st.session_state.seen.append(current_id)
                persist_action(current_id, store.ACTION_LIKE)
                add_to_watchlist(current_id)
                save_session_account()
                st.session_state.queue.pop(0)
                st.rerun()
        with pass_col:
            if st.button("👎 Pass", width="stretch"):
                if current_id not in st.session_state.disliked:
                    st.session_state.disliked.append(current_id)
                if current_id not in st.session_state.seen:
                    st.session_state.seen.append(current_id)
                persist_action(current_id, store.ACTION_PASS)
                save_session_account()
                st.session_state.queue.pop(0)
                st.rerun()
        with refresh_col:
            if st.button("🔁 New recommendations", width="stretch"):
                refresh_queue()
                st.session_state.fresh_batch = True
                st.rerun()

        st.caption(
            f"{len(st.session_state.queue)} movies left in this batch · "
            f"{len(st.session_state.seen)} dealt this session · "
            f"{len(st.session_state.liked)} liked"
        )

elif page == "Search":
    st.title("Search the catalog")
    st.caption(
        "Search ignores upper and lower case. Every match is shown as a poster — "
        "use the page buttons to browse long result lists."
    )

    search_col, sort_col = st.columns([3, 1])
    with search_col:
        query = st.text_input("Search by title", placeholder="e.g. toy story")
    with sort_col:
        sort_by = st.selectbox(
            "Sort by",
            ["Most popular", "Highest rated", "Newest", "Title A–Z"],
            key="search_sort",
        )
    all_genres = sorted(
        {
            genre
            for value in catalog["genres"].fillna("")
            for genre in value.split("|")
            if genre
        }
    )
    selected_genres = st.multiselect("Filter by genre", all_genres)

    results = catalog.copy()
    if query.strip():
        results = results[
            results["title"].str.contains(
                query.strip(), case=False, regex=False, na=False
            )
        ]
    if selected_genres:
        results = results[
            results["genres"].fillna("").apply(
                lambda value: any(
                    genre in value.split("|") for genre in selected_genres
                )
            )
        ]

    if sort_by == "Most popular":
        results = results.sort_values(
            ["rating_count", "avg_rating", "title"],
            ascending=[False, False, True],
        )
    elif sort_by == "Highest rated":
        results = results.sort_values(
            ["avg_rating", "rating_count", "title"],
            ascending=[False, False, True],
        )
    elif sort_by == "Newest":
        results = results.sort_values(
            ["year", "rating_count", "title"],
            ascending=[False, False, True],
            na_position="last",
        )
    else:
        results = results.assign(
            _title_key=results["title"].str.casefold()
        ).sort_values(["_title_key", "year"], ascending=[True, False]).drop(
            columns="_title_key"
        )

    st.write(f"{len(results):,} movies found · sorted by {sort_by}")

    if results.empty:
        st.info(
            "No movies matched. Try a shorter title, check the spelling, "
            "or clear the genre filter."
        )
    else:
        page_size = 24
        total_pages = max((len(results) + page_size - 1) // page_size, 1)
        search_key = (
            f"{query.strip().lower()}|{','.join(sorted(selected_genres))}|{sort_by}"
        )
        if st.session_state.search_key != search_key:
            st.session_state.search_key = search_key
            st.session_state.search_page = 1

        page_number = min(max(st.session_state.search_page, 1), total_pages)
        st.session_state.search_page = page_number
        start = (page_number - 1) * page_size
        page_results = results.iloc[start : start + page_size]

        st.caption("Click any movie poster to see its full details.")
        poster_grid(
            page_results,
            on_select=open_movie_details,
            key_prefix="search",
        )

        prev_col, info_col, next_col = st.columns([1, 3, 1])
        with prev_col:
            if st.button(
                "← Previous", disabled=page_number <= 1, width="stretch"
            ):
                st.session_state.search_page = page_number - 1
                st.rerun()
        with info_col:
            st.caption(
                f"Page {page_number} of {total_pages} · showing "
                f"{start + 1}–{min(start + page_size, len(results))} of "
                f"{len(results):,} matches"
            )
        with next_col:
            if st.button(
                "Next →", disabled=page_number >= total_pages, width="stretch"
            ):
                st.session_state.search_page = page_number + 1
                st.rerun()

elif page == "My Movies":
    st.title("My movies")
    st.caption(
        "Your watchlist, liked movies, and viewing history in one place. "
        "Guest activity lasts for this session; logged-in accounts keep it."
    )
    watchlist_tab, liked_tab, history_tab = st.tabs(
        ["Watchlist", "Liked", "History"]
    )

    with watchlist_tab:
        watchlist = catalog_for_ids(
            st.session_state.watchlist, newest_first=True
        )
        if watchlist.empty:
            st.info(
                "Your watchlist is empty. Like movies in Discover or add one "
                "from Search or a details dialog."
            )
        else:
            st.caption(
                f"{len(watchlist)} saved "
                f"movie{'s' if len(watchlist) != 1 else ''}. "
                "Click a poster for details."
            )
            poster_grid(
                watchlist,
                on_select=open_movie_details,
                key_prefix="my_watchlist",
            )
            action_cols = st.columns([1, 2])
            with action_cols[0]:
                st.download_button(
                    "Download watchlist CSV",
                    watchlist.to_csv(index=False).encode("utf-8"),
                    "moodflix_watchlist.csv",
                    "text/csv",
                )
            with action_cols[1]:
                with st.expander("Remove movies from watchlist"):
                    remove_titles = st.multiselect(
                        "Select movies",
                        watchlist["title"].tolist(),
                        key="remove_watchlist_titles",
                    )
                    if st.button(
                        "Remove selected",
                        key="remove_watchlist_button",
                        disabled=not remove_titles,
                    ):
                        remove_ids = watchlist[
                            watchlist["title"].isin(remove_titles)
                        ]["movieId"].tolist()
                        st.session_state.watchlist = [
                            movie_id
                            for movie_id in st.session_state.watchlist
                            if movie_id not in remove_ids
                        ]
                        for movie_id in remove_ids:
                            forget_action(movie_id, store.ACTION_WATCHLIST)
                        save_session_account()
                        st.rerun()

    with liked_tab:
        liked = catalog_for_ids(st.session_state.liked, newest_first=True)
        if liked.empty:
            st.info(
                "No liked movies yet. Like a movie in Discover or from a "
                "details dialog and it will show up here along with better "
                "recommendations."
            )
        else:
            st.caption(
                f"{len(liked)} liked "
                f"movie{'s' if len(liked) != 1 else ''}. "
                "Click a poster for details."
            )
            poster_grid(
                liked,
                on_select=open_movie_details,
                key_prefix="my_liked",
            )

    with history_tab:
        history = catalog_for_ids(st.session_state.seen, newest_first=True)
        if history.empty:
            st.info(
                "No history yet. Movies you like or pass in Discover will be "
                "recorded here."
            )
        else:
            header_cols = st.columns([3, 1])
            with header_cols[0]:
                st.caption(
                    f"{len(history)} movie"
                    f"{'s' if len(history) != 1 else ''} seen. "
                    "Click a poster for details."
                )
            with header_cols[1]:
                st.button(
                    "Clear history",
                    key="clear_history_button",
                    on_click=clear_history,
                    width="stretch",
                    help=(
                        "Clears the viewed/liked/passed history for this guest "
                        "session or account."
                    ),
                )
            poster_grid(
                history,
                on_select=open_movie_details,
                key_prefix="my_history",
            )

elif page == "Insights":
    st.title("Model insights")

    genre_counts = (
        catalog["genres"]
        .fillna("")
        .str.get_dummies(sep="|")
        .sum()
        .drop(labels=["(no genres listed)"], errors="ignore")
        .sort_values(ascending=False)
    )

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Movies", f"{len(catalog):,}")
    with col2:
        st.metric("Ratings", f"{len(ratings):,}")
    with col3:
        st.metric("Genres", len(genre_counts))
    with col4:
        st.metric("Users", f"{ratings['userId'].nunique():,}" if not ratings.empty else "0")

    st.subheader("Genre distribution")
    genre_frame = (
        genre_counts.head(15).rename_axis("genre").reset_index(name="movies")
    )
    st.altair_chart(
        themed_count_chart(
            genre_frame,
            "genre",
            "movies",
            None,
            "Movies",
            angle=-35,
            height=320,
        ),
        width="stretch",
    )

    if not ratings.empty:
        st.subheader("Rating distribution")
        rating_frame = (
            ratings["rating"]
            .value_counts()
            .sort_index()
            .rename_axis("rating")
            .reset_index(name="count")
        )
        rating_frame["rating"] = rating_frame["rating"].map(
            lambda value: f"{value:g}"
        )
        st.altair_chart(
            themed_count_chart(
                rating_frame,
                "rating",
                "count",
                "Rating",
                "Ratings",
                height=260,
            ),
            width="stretch",
        )

    st.subheader("Top rated movies (minimum 50 ratings)")
    top_rated = catalog[catalog["rating_count"] >= 50].sort_values(
        ["avg_rating", "rating_count"], ascending=False
    )
    st.dataframe(
        top_rated[["title", "genres", "avg_rating", "rating_count"]].head(10),
        width="stretch",
        hide_index=True,
    )

    st.subheader("How the score is built")
    st.write(
        "45% content similarity · 20% rating quality · 10% popularity · "
        "15% latent-factor personal match · 10% mood match"
    )

    st.subheader("Recommendation model")
    st.caption(
        "Biased matrix factorisation (truncated SVD, 20 latent factors) "
        "trained on MovieLens ratings with a per-user holdout of the "
        "latest 20% of ratings."
    )
    metrics = model_metrics()
    if not metrics:
        st.info("The recommendation model could not be trained on this dataset.")
    else:
        metric_cols = st.columns(3)
        with metric_cols[0]:
            st.metric(
                "RMSE (model)",
                f"{metrics['rmse_model']:.3f}",
                delta=f"{metrics['rmse_model'] - metrics['rmse_baseline']:+.3f} vs mean",
                delta_color="inverse",
            )
        with metric_cols[1]:
            st.metric("MAE (model)", f"{metrics['mae_model']:.3f}")
        with metric_cols[2]:
            st.metric(
                f"Precision@{metrics['k']}",
                f"{metrics['precision_model']:.3f}",
                delta=f"{metrics['precision_model'] - metrics['precision_popularity']:+.3f} vs popularity",
            )

        st.subheader("Model performance")
        chart_cols = st.columns(2)
        with chart_cols[0]:
            st.caption("Rating error — lower is better")
            st.altair_chart(
                model_bar_chart(
                    {
                        "Global mean": metrics["rmse_baseline"],
                        "Movie + user biases": metrics["rmse_item_bias"],
                        "SVD model": metrics["rmse_model"],
                    },
                    "RMSE",
                    zero=False,
                    highlight="SVD model",
                ),
                width="stretch",
            )
        with chart_cols[1]:
            st.caption(
                f"Ranking quality — precision@{metrics['k']}, higher is better"
            )
            st.altair_chart(
                model_bar_chart(
                    {
                        "Popularity": metrics["precision_popularity"],
                        "Quality prior": metrics["precision_quality"],
                        "Model + quality": metrics["precision_model"],
                    },
                    f"Precision@{metrics['k']}",
                    zero=True,
                    highlight="Model + quality",
                ),
                width="stretch",
            )

        st.dataframe(
            pd.DataFrame(
                {
                    "Ranking baseline": [
                        "Popularity",
                        "Rating quality + popularity",
                        "Model (latent taste + quality)",
                    ],
                    f"Precision@{metrics['k']}": [
                        metrics["precision_popularity"],
                        metrics["precision_quality"],
                        metrics["precision_model"],
                    ],
                }
            ),
            width="stretch",
            hide_index=True,
        )

        holdout = get_model().get("holdout")
        if holdout is not None:
            st.subheader("Predicted vs actual")
            st.caption(
                "Each dot is one held-out rating; the dashed line is a perfect "
                "prediction. The tighter the cloud hugs the line, the better "
                "the model's star guess."
            )
            st.altair_chart(
                model_scatter_chart(holdout["actual"], holdout["predicted"]),
                width="stretch",
            )

        st.caption(
            f"Trained on {metrics['train_ratings']:,} ratings, tested on "
            f"{metrics['test_ratings']:,} held-out ratings · "
            f"{metrics['users']} users · {metrics['items']:,} movies · "
            f"{metrics['factors']} latent factors. Item-bias-only baseline "
            f"RMSE: {metrics['rmse_item_bias']:.3f}."
        )

elif page == "About":
    st.title("About MoodFlix")
    st.write(
        "MoodFlix is a mood-first movie recommender built with Streamlit, "
        "Pandas, and NumPy for the Web App Development for Data Science project."
    )

    st.subheader("Team")
    for member in TEAM:
        st.write(f"- {member}")

    st.subheader("Data")
    st.write(
        "MovieLens Latest Small dataset from GroupLens Research. "
        "Ratings are used to compute movie quality and collaborative signals."
    )
    st.caption(
        "Poster images courtesy of TMDB. This product uses the TMDB API "
        "but is not endorsed or certified by TMDB."
    )

    st.subheader("Ethics")
    st.info(
        "Recommendations are suggestions, not judgments. Guest mode keeps likes "
        "and watchlists in the current session only. When Supabase accounts are "
        "configured, only your email and movie ids are stored there and only you "
        "can read them; otherwise accounts and lists stay on this computer in "
        "data/moodflix.db with salted password hashes."
    )
    st.caption(
        "Optional camera mood detection reads a single photo on this machine "
        "to guess an expression. Access is only requested on the Discover page "
        "and nothing is captured until you take a photo or upload one; the "
        "image is deleted immediately, never uploaded or saved. It is a guess, "
        "not a diagnosis, and the manual mood buttons always override it."
    )


# Opened during the normal script run, never inside a callback: a dialog
# created in a callback is closed again by the rerun that follows it.
if st.session_state.details_movie_id is not None:
    show_movie_details()
