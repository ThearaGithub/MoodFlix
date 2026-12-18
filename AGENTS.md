# AGENTS.md

## Run and verify

- Install with `pip install -r requirements.txt` (Python 3.11+). Camera extras (`deepface`, `opencv-python-headless`, `tf-keras`) are included in `requirements.txt` and also listed in `requirements-vision.txt`.
- Run from the repo root: `python -m streamlit run app.py`. Do not run `python app.py`.
- Health check: `(Invoke-WebRequest http://localhost:8501/_stcore/health).Content` must return `ok`. Reuse a healthy server on 8501; restart after changing `src/` because imported modules stay cached.
- Tests use the standard library plus `streamlit.testing.v1.AppTest`:
  - `python -m unittest discover -s tests -q` covers store helpers (`tests/test_store.py`) and the Streamlit UI flows (`tests/test_app.py`).
  - `python -m compileall -q app.py src scripts tests` is the syntax check. There is no linter, typechecker, or lockfile.
- `tests/test_app.py` leaves Supabase unconfigured for guest tests and mocks `src.store` for the signed-in flow, so no real Supabase secrets are needed. AppTest cannot click arbitrary widgets inside `st.dialog`, play video, or exercise the webcam; verify those in a browser.
- `AppTest.from_file()` resolves relative paths against the calling script, so tests pass the absolute `app.py` path.
- Regenerate model metrics with `python scripts/evaluate_model.py`. It prints the numbers and writes gitignored `data/model_metrics.json`; the app never reads that file (Insights uses `model_metrics()` from the trained model). Keep its output and the README table in sync.

## Architecture

- `app.py` is the only entrypoint. It contains the sidebar router and every page; there is no `pages/` directory.
- `src/data_loader.py` builds the cached catalog, parses the title year, adds rating stats, and merges optional `posters.csv` and `links.csv`.
- `src/recommender.py` uses fixed weights: 45% content, 20% rating quality, 10% popularity, 15% personal match, 10% mood. `randomize=True` samples from the top `n * 5`; `refresh_queue()` records dealt movies in `session_state.seen` to prevent repeats.
- `src/model.py` trains a biased 20-factor SVD on `ratings.csv`, caches it, and supplies `personal_scores`; `_collaborative_scores()` is the fallback. `predicted_rating()` is a soft estimate (about 0.8 stars of error), so keep that caveat. The trained model also keeps its holdout actual/predicted arrays for the Insights scatter plot.
- Do not rank by latent taste alone: it ignores quality and loses to popularity. User-facing picks go through `ranking_scores()`, not `taste_scores()`. `may_like_picks()` handles both cases: with likes it blends taste and quality, without likes (and without a seed) it falls back to the quality prior.
- `src/ui.py` owns all custom CSS and HTML components. `src/extras.py` owns trailers, cast, plot, and watch providers. `src/mood.py` holds the `MOOD_GENRES` and `MOOD_EMOJI` tables. `src/vision.py` is optional camera support.
- `src/store.py` handles Supabase accounts and saves likes, passes, watchlist, and seen history. There is no local SQLite account store. Guests stay in session-only state.

## Accounts and persistence

- Guest mode is the default. Only a signed-in Supabase account calls persistence.
- When `SUPABASE_URL` and `SUPABASE_ANON_KEY` (secrets or env vars) are set and the `supabase` package is installed, `store.is_configured()` is true and the sidebar shows the email/password form. Otherwise accounts are off, the sidebar says so, and guest mode still works. Missing package, secrets, or table must degrade to session-only state, never an error.
- One Supabase table: `public.movie_actions(user_id uuid, movie_id int, action text, created_at)`, primary key `(user_id, movie_id, action)`, `action in ('like','pass','watchlist','seen')`. `supabase/schema.sql` is safe to re-run and updates the action check constraint for older tables.
- RLS policies compare `auth.uid() = user_id` for select/insert/update/delete and are scoped to `authenticated`; anon has no policy and reads nothing. Do not add anon policies.
- The publishable/anon key (`sb_publishable_...`) can read/write rows but **cannot create tables**. Schema changes need the SQL Editor or a service-role/database connection; never ship the service-role key.
- Supabase Auth is email/password only. Keep email confirmation off for demos; otherwise `sign_up()` returns no session and the UI asks the user to confirm. Login lives in `session_state`: a browser refresh or new server session signs the user out, and the next sign-in reloads lists.
- `app.py` maps Supabase rows to session lists: `like` → `liked`, `pass` → `disliked`, `watchlist` → `watchlist`, `seen` → `seen`; `apply_progress()` / `load_saved_progress()` do the load.
- In `app.py`, `signed_in()` returns `session_state.user`. `persist_action()`, `forget_action()`, `persist_seen()` (batch via `store.save_actions()`), and `clear_saved()` write to Supabase when signed in and are no-ops for guests. Call the matching helper after every list mutation, including `seen` in `refresh_queue()`, Discover Like/Pass, `clear_history()`, and Start over. Errors go through `session_state.account_notice` and must keep the app usable in session-only mode.
- Password reset and account deletion are not implemented; removing a Supabase auth user needs the dashboard or an admin key.

## UI and behavior to preserve

- Theme changes touch two files: `.streamlit/config.toml` for the palette and `inject_css()` in `src/ui.py` for gradients, cards, and buttons.
- `src/ui.py` owns the custom CSS. Poster tiles use an invisible `st.button` overlay inside `st.container(key="mfposter_<prefix>_<id>")`; the Discover card uses `mfcard_<prefix>_<id>` via `clickable_movie_card()`. CSS must target the wrapping container via `:has(> div.stButton)`. Preserve both key prefixes and overlay rules. Do not add visible quick-action buttons under Home posters; actions live in the details dialog.
- The details dialog is state-driven: `show_movie_details()` takes no argument, reads `session_state.details_movie_id`, and is opened once at the bottom of `app.py`. Poster callbacks only set the id; dialogs cannot nest. A dialog opened inside a widget callback is closed by the following rerun.
- `on_dismiss=close_movie_details` clears the id so a dismissed dialog stays closed.
- When the dialog switches movies, `scroll_dialog_to_top(movie_id)` scrolls to the new card and shows the floating Top button. Do not use a fresh nonce on same-movie reruns, or adding to the watchlist jumps to the top.
- `st.markdown` HTML blocks must stay on one line with no blank lines. A blank line ends the HTML block and renders the rest as a code block.
- Home has, in order: title/Start discovering, **Browse by mood** grid (`home_mood_<mood>` keys, `go_to_mood()`), **Trending now** (top 6 by `rating_count`; `trending` prefix), **Top rated** (top 6 by `avg_rating` with `rating_count >= 50`; `toprated` prefix), **You may like** (`maylike` prefix), **How it works** cards (`mf-step`), and catalog snapshot. Use unique `poster_grid` key prefixes.
- The **My Movies** page (nav label `My Movies`) has Watchlist / Liked / History tabs with poster grids (`my_watchlist`, `my_liked`, `my_history`). Watchlist keeps CSV export and remove-selected; History renders `session_state.seen` and has `Clear history` via `clear_history()`. Open details from any poster instead of adding per-poster buttons.
- Search is case-insensitive substring matching (`regex=False`) with 24 results per page and sort options `Most popular`, `Highest rated`, `Newest`, `Title A–Z`. `search_key` includes query, genres, and sort so changing any resets to page 1.
- The details dialog always shows, in order: the movie card, plot or fallback, taste-match meter once likes exist, predicted rating (or fallback), Trailer, Cast, Where to watch, Like/Unlike, Dislike/Remove dislike, and Add/Remove watchlist side by side, then a "You may like" grid of four model picks. Every section needs a graceful fallback.
- `toggle_like()` and `toggle_dislike()` power the details-dialog actions and call `persist_action`/`forget_action` plus `save_session_account()`. Liking adds to liked/seen, clears disliked and queue membership; unliking removes only from liked. Disliking adds to disliked/seen, removes from liked, and clears queue membership; removing a dislike clears only disliked. Likes and the watchlist are separate: like/dislike never add to or remove from the watchlist; only `add_to_watchlist()`/`remove_from_watchlist()` change it. Guests cannot like, dislike, or change the watchlist: the buttons stay clickable, but every action callback calls `require_sign_in()`, which sets `session_state.auth_prompt = True` (initialised to False at the top of `app.py`) so the sidebar sign-in/sign-up expander opens with a warning, and then returns without saving. Discover Like/Pass call `require_sign_in()` inline and rerun. While `auth_prompt` is true and the user is signed out, the dialog and Discover also show a warning directly above the action buttons. Clear `auth_prompt` on sign-in, sign-up, and sign-out. Discover Like/Pass use the same persistence helpers and also record `seen`.
- Discover shows a mood-match caption on the current card (matched `MOOD_GENRES` genres, or a fallback line for the full ranking model) and a `taste_match()` meter once the session has likes.
- The Insights genre/rating distribution charts use `themed_count_chart()` (red Altair bars) rather than `st.bar_chart`; model performance charts and the predicted-vs-actual scatter remain Altair.
- Mobile CSS in `src/ui.py` turns poster rows containing `.mf-tile` into swipeable horizontal strips below 700px, styles Home mood buttons under the `mf_moods` container key, and adds visible `:focus-visible` outlines. Keep those container keys when editing markup.

## Camera mood detection

- `src/vision.py` imports DeepFace lazily. Keep DeepFace out of `requirements.txt` and do not import it at module scope. `is_available()` checks only `deepface`, not `tensorflow`. `EMOTION_TO_MOOD` maps every classifier emotion, so six moods are camera-reachable (`disgust` maps to `Thoughtful`); only `MANUAL_ONLY_MOODS` (`Romantic`, `Nostalgic`) are manual-only.
- The manual mood radio is the source of truth. The camera only offers a `Use <mood>` button whose callback (`set_mood()`) sets `session_state.mood` and clears the queue. Never set `session_state.mood` after the radio is instantiated.
- Privacy contract: a captured frame or uploaded JPG/PNG goes to a temp file only because DeepFace takes a path, and the file is deleted in `finally`. Nothing is uploaded, cached, or kept in `session_state`.
- The preview mirror is display-only; do not modify the captured frame bytes.
- The camera expander is open by default (`expanded=True`), and an upload fallback (`mood_photo_upload`) feeds the same `suggest_mood()` path. `st.camera_input` cannot be exercised by AppTest and needs a real webcam plus localhost/HTTPS; verify camera and upload paths by hand.

## External APIs

- TMDB is optional. With credentials it is used first for posters, trailers, cast, plot, and watch providers. Without credentials, trailers use Bing video and YouTube concurrently, and cast/plot use Wikipedia/Wikidata. The details dialog must work without a key.
- `src/extras.py` uses background futures: `movie_info_future()`/`prefetch_movie_info()` for cast/plot/watch and `request_trailer()` for trailers. The dialog renders info first and polls the trailer in a fragment; do not make the trailer block the rest of the dialog.
- Trailer matching is strict: the movie title must appear as a contiguous token run surrounded only by trailer boilerplate or its year. Do not relax it to substring matching.
- Bing parsing is HTML scraping and is the fragile part. Run Bing and YouTube concurrently; making them sequential adds seconds to every dialog.
- `_read_response()` enforces a wall-clock deadline while reading a response body. Keep it; plain `response.read()` hangs because socket timeouts reset per chunk.
- `watch` is always a dict with `region`, `available`, `link`, `groups`, and `search_url`. Without TMDB offers, `available` is false and `search_url` is a JustWatch search link. The region comes from `TMDB_WATCH_REGION` (default `US`).
- Everything keyless must stay usable: missing credentials, trailers, cast, posters, or streaming offers show captions/fallbacks, not errors.

## Data and secrets

- The committed CSVs in `data/` are required (`movies.csv`, `ratings.csv`, `tags.csv`, `links.csv`, `posters.csv`). `posters.csv` is generated by `scripts/fetch_posters.py` and needs `TMDB_API_KEY` or `TMDB_API_TOKEN`; the download script does not create it.
- `load_movies`, `load_ratings`, `load_movie_stats`, and `load_catalog` have no TTL; `load_posters` and `load_links` use 300s. Restart the server or clear caches after editing CSVs.
- `.streamlit/secrets.toml` and `data/model_metrics.json` are gitignored. Use `.streamlit/secrets.toml.example` as the template; never commit or share real keys or account data.
- Keep `README.md` in sync with user-visible behavior.
