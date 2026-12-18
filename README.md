# MoodFlix

Mood-first movie discovery built with Streamlit, Pandas, and NumPy.

**Live Demo:** https://moodflix-nzcb8zx4aetxgbqbs2suqv.streamlit.app/

MoodFlix learns from the movies you like, blends content similarity, rating quality, popularity, collaborative signals, and mood match, then serves a swipeable shortlist with a Netflix-inspired red-and-black theme.

## Features

- Netflix-style dark theme with a custom MoodFlix logo and a slowly drifting red gradient background
- Mood-based discovery across 8 moods (Happy, Excited, Relaxed, Romantic, Thoughtful, Scared, Nostalgic, Sad)
- Optional camera mood detection: take or upload one photo and the app suggests a mood
- Home mood shortcuts, mood-match feedback on each Discover card, and a model taste-match meter
- Swipe-style Like / Pass deck
- Randomized recommendation batches: every new batch is sampled from the best candidates, so the same movie does not come up every time
- No repeats within a session — movies already shown, liked, or passed are excluded from later batches
- Content-based recommendations from genres
- Trained latent-factor model (biased matrix factorisation / SVD) that supplies the personal match signal, evaluated on held-out ratings
- Collaborative filtering from MovieLens ratings as the model's fallback
- Case-insensitive search with poster grids, genre filters, sorting, and pagination
- Like / Unlike, Dislike / Remove dislike, and Add / Remove watchlist actions inside every movie details dialog
- Click any poster to open a detail dialog with trailer, cast, poster, rating, genres, and tags
- Trailer playback and top-billed cast with photos
- Predicted star rating and a "Where to watch" streaming-logo row with JustWatch links
- My Movies page with Watchlist, Liked, and History tabs, clear-history control, and watchlist CSV export
- TMDB movie posters with a graceful fallback
- Model insights, predicted-vs-actual scatter plot, and catalog statistics
- Guest session-only preferences (nothing saved, no tracking)
- Supabase email accounts that save likes, dislikes, watchlist, and history in the cloud

## Preview

![MoodFlix demo: Home, Discover, the recommendation model and catalog analytics](assets/preview.gif)

The loop walks through the four pages that matter: **Home** (mood shortcuts, trending
and top-rated poster rows, and the "You may like" row), **Discover** (mood picker, the
optional camera panel, and the swipe card), **Model insights** (the recommendation model's
measured error, ranking quality, and predicted-vs-actual scatter) and the catalog charts.
Stills live in `assets/`: `home.png`, `discover.png`, `model.png`, `insights.png`.

## Tech Stack

- Python
- Streamlit
- Pandas
- NumPy
- Altair
- BeautifulSoup
- MovieLens Latest Small dataset
- Supabase (cloud accounts and saved lists)

## Project Structure

```text
MoodFlix/
├── app.py
├── requirements.txt
├── README.md
├── .streamlit/
│   ├── config.toml
│   └── secrets.toml.example
├── assets/
│   ├── logo.jpe
│   ├── preview.gif
│   ├── home.png
│   ├── discover.png
│   ├── model.png
│   └── insights.png
├── data/
│   ├── movies.csv
│   ├── ratings.csv
│   ├── tags.csv
│   ├── links.csv
│   └── posters.csv
├── scripts/
│   ├── download_data.py
│   ├── evaluate_model.py
│   └── fetch_posters.py
├── supabase/
│   └── schema.sql
├── tests/
│   ├── test_app.py
│   └── test_store.py
├── requirements-vision.txt
└── src/
    ├── data_loader.py
    ├── extras.py
    ├── model.py
    ├── mood.py
    ├── recommender.py
    ├── store.py
    ├── ui.py
    └── vision.py
```

## Setup

MoodFlix needs Python 3.11 or newer. Create and activate a virtual environment:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

The MovieLens data is included. To re-download it:

```bash
python scripts/download_data.py
```

### Accounts (Supabase)

Guest mode works with no setup, but likes, dislikes, and the watchlist need an
account. The Like, Dislike, and watchlist buttons and the Discover Like/Pass
buttons stay clickable for guests. A click shows a short warning above those
buttons, opens the sign-in / sign-up form in the sidebar, and does not save the
action.

**Supabase accounts** save likes, dislikes, watchlist, and history in the cloud
so they survive restarts and work on other devices. Create a free Supabase
project, run `supabase/schema.sql` in its SQL Editor, and add the project URL and
publishable/anon key to `.streamlit/secrets.toml` (or set them as env vars):

```toml
SUPABASE_URL = "https://your-project.supabase.co"
SUPABASE_ANON_KEY = "sb_publishable_..."
```

The app never needs the `service_role` key. Row-level security in the schema
means each signed-in user can only read and write their own rows. Supabase
Auth email/password is used for sign-up and sign-in; keep email confirmation
off for demos, otherwise the app asks the user to confirm their email first.

If Supabase is not configured, accounts are off and the sidebar says so; guest
mode still works. There is no local SQLite account fallback.

Poster data is optional. To generate the cached TMDB posters, copy
`.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`, add your TMDB
API key, and run:

```bash
python scripts/fetch_posters.py
```

Trailers and cast work without any key: the app searches Bing video and
YouTube for a trailer and reads cast information from Wikipedia/Wikidata.
Adding a TMDB key makes the lookups richer and faster — TMDB is used first,
and the public sources fill in anything missing.

Streaming availability (the "Where to watch" row) needs a TMDB key, since the
provider data comes from TMDB's watch-provider endpoint. The region defaults
to `US`; set `TMDB_WATCH_REGION` in `.streamlit/secrets.toml` or the
environment (for example `GB`) to change it. Without a key, the dialog shows a
JustWatch search link for the movie instead.

### Checks

Run the database and Streamlit UI regression tests:

```bash
python -m unittest discover -s tests -q
python -m compileall -q app.py src scripts tests
```

Run the app:

```bash
python -m streamlit run app.py
```

Open `http://localhost:8501`.

## Theme

The look is defined in two places:

- `.streamlit/config.toml` sets the Streamlit palette: Netflix red `#E50914`
  on a dark red-black background, dark panels, and light text.
- `src/ui.py` injects the custom CSS: red gradient page titles, red-tinted
  cards and posters, red buttons, red metric panels, hover effects, the Home
  mood tiles, step cards, sidebar styling, mobile swipeable poster rows, focus
  outlines, and the logo styling.

The MoodFlix logo (`assets/logo.jpe`) is shown in the sidebar and used as the
browser tab icon.

## Home rows and You May Like

The **Home** page opens with **Browse by mood** shortcuts: clicking a mood jumps
straight into Discover with that mood selected and a fresh deck. Below it are
**Trending now** (the six most-rated movies) and **Top rated** (the six
highest-rated movies with at least 50 ratings), both as clickable poster grids.
There are no Like buttons under the posters; clicking a poster opens the details
dialog, where the Like / Dislike / watchlist actions live.

A "You may like" row follows: before the first like it shows six starter picks
ranked by rating quality and popularity, and once you have liked at least one
movie it switches to six movies combining your latent taste match and rating
quality. A "How it works" card row and the catalog snapshot close the page.

On **Discover**, each current card shows a mood-match line naming the genres
shared with the selected mood (or notes that the full ranking model supplied the
pick), plus a **Model taste match** meter once the session has liked movies.

## Search

The Search page matches any part of a title, ignoring upper and lower case
(`toy`, `TOY`, and `ToY` all find Toy Story). Movies can be filtered by genre
and sorted by **Most popular**, **Highest rated**, **Newest**, or
**Title A–Z**. Every match is displayed as a poster tile; results are paginated
24 movies at a time, so even a broad query like "the" (over 3,000 matches) is
fully browsable. Changing the query, genre filter, or sort resets to page 1.
Clicking any poster opens the movie-details dialog.

## My Movies

The **My Movies** page has three tabs:

- **Watchlist** - saved poster grid, CSV download, and a remove-movies control.
- **Liked** - every movie you liked in Discover or from a details dialog.
- **History** - every movie you liked, passed, or had dealt from a batch, with a
  **Clear history** button.

Poster rows become swipeable horizontal strips on narrow screens, and the theme
includes visible keyboard focus outlines. Guest activity lives in the current
session only. Signed-in accounts save all lists to Supabase.

## Camera Mood Detection (optional)

The Discover page has a **Detect my mood from a photo** panel. Take one photo
with your webcam (or upload a JPG/PNG if you have no camera) and a pre-trained
facial-expression classifier ([DeepFace](https://github.com/serengil/deepface))
guesses your expression, shows the confidence, and suggests a mood. You stay in
control: the mood buttons always override the guess. The panel is open by
default, so the browser asks for camera access when Discover loads — nothing is
captured or analysed until you press **Take Photo** or upload a photo, and
denying access leaves the rest of the page fully usable.

The camera uses `deepface`, `opencv-python-headless`, and `tf-keras`, which
are now included in `requirements.txt` (and also listed in `requirements-vision.txt`).
They are lazy-loaded only when a photo is analysed, so the app stays light until used.

The preview and the captured photo are mirrored, like a bathroom mirror, so
the image matches what you see in the camera. The mirror is a display effect
only; the frame handed to the model is unchanged.

Expressions map onto six of the eight moods: happy to Happy, surprise and
anger to Excited, fear to Scared, disgust to Thoughtful, sadness to Sad, and
neutral to Relaxed. Romantic and Nostalgic have no facial signal, so they stay
manual.

**Privacy:** a captured or uploaded photo is analysed on your machine, deleted
immediately, and never uploaded or stored. Accuracy is a guess, not a diagnosis
— webcam lighting and head angle change the result, which is why the manual
picker is always there.

## Movie Details and Extras

The dialog shows, in order: the movie card, the plot description (or a fallback
caption), a red **taste-match meter** once likes exist, a **predicted rating**
in stars, the trailer, the cast, a **Where to watch** row of streaming-provider
logos, **Like / Unlike**, **Dislike / Remove dislike**, and **Add to /
Remove from watchlist** actions side by side, and a **You may like** grid of
four model picks that can be clicked through to their own details. Every
section has a graceful fallback.

- Like, Dislike, and watchlist actions need a signed-in account. When a guest
  clicks one, the sidebar sign-in / sign-up form opens with a warning and the
  action does nothing.
- **Like** adds the movie to Liked and History, removes it from Disliked and
  the current deck, and updates recommendations. It does not change the
  watchlist. **Unlike** removes it from Liked only.
- **Dislike** adds the movie to Disliked and History, removes it from Liked,
  and avoids it in future recommendations. It does not change the watchlist.
  **Remove dislike** clears only Disliked.
- **Add to watchlist** / **Remove from watchlist** changes the watchlist only.
- The predicted rating is a soft estimate — about 0.8 stars of average error —
  built from the MovieLens users who share your liked movies; before your first
  like it falls back to the movie's own rating bias.
- Cast, plot, and watch offers are cached for six hours per movie. Cast and plot for the
  "You may like" posters are preloaded while the dialog is open, so clicking one
  usually opens it instantly.
- The trailer is searched in the background: the rest of the dialog is ready
  first, and the video appears when the search finishes. Clicking a pick
  switches the dialog to that movie and scrolls back up to its title; other
  same-movie actions leave the dialog where it is. A floating **↑ Top** button
  returns to the movie title at any time.

Descriptions come from TMDB when credentials exist and from the Wikipedia page
summary otherwise. If neither is available the dialog says so instead of
breaking.

- With TMDB credentials, cast and trailers come from TMDB first.
- Without credentials, the app searches Bing video and YouTube at the same time
  and reads cast information from Wikipedia/Wikidata.
- If a trailer or cast list is unavailable, the dialog shows a friendly
  fallback instead of an error.
- **Where to watch** groups providers into Stream, Free, Free with ads, Rent,
  and Buy. Clicking a logo opens the movie's TMDB watch page, which redirects
  to JustWatch. When no offers are listed for the region (or no TMDB key is
  configured), the section shows a link to search the movie on JustWatch.

## How Recommendations Work

The score for each candidate movie is:

```text
45% content similarity
20% rating quality
10% popularity
15% latent-factor personal match
10% mood match
```

Content similarity compares genre profiles of liked movies with the catalog. The
personal match comes from a model (see below); when the model is unavailable it
falls back to finding MovieLens users with similar taste based on the movies you
liked.

### The recommendation model

`src/model.py` trains a biased matrix factorisation with a truncated SVD on
`ratings.csv`:

```text
rating(user, movie) ≈ global mean + movie bias + user bias + user factors · movie factors
```

20 latent factors, trained in about 2.5 seconds and cached in the running app,
so nothing has to be shipped as a model file. Your likes are folded into the
latent space at recommendation time, which gives every deck a personal match
score without needing an account.

Evaluation uses a per-user holdout: the latest 20% of each user's ratings by
timestamp (80,672 train / 20,164 test). Reproduce the numbers with:

```bash
python scripts/evaluate_model.py
```

| Ranking | Precision@10 |
| --- | --- |
| Popularity | 0.050 |
| Rating quality + popularity | 0.055 |
| Model (latent taste + quality) | 0.062 |

For rating prediction the model reaches **RMSE 0.935 / MAE 0.713**, against
1.069 for the global-mean baseline and 0.939 for movie and user biases alone.
The Insights page shows the same metrics, plus a predicted-vs-actual scatter of
the held-out ratings so the model's error is visible, not just summarised.
Ranking by latent match alone is worse than popularity, because it ignores
whether a movie is any good — which is why the app blends it with the quality
prior instead.

### Random batches and no repeats

After scoring, MoodFlix takes the top 100 candidates and randomly samples 20 for
the deck. That keeps quality high while making each mood change or
**New recommendations** click produce a different set of movies.

Every movie dealt into the deck is remembered for the session, and liked,
passed, and already-shown movies are excluded from future batches. When a batch
runs out it refills automatically with fresh unseen movies. **Start over** on
the Discover page clears passes and history if you want to replay the catalog.

## Data

MovieLens Latest Small dataset from GroupLens Research:

```text
https://grouplens.org/datasets/movielens/
```

Poster images courtesy of TMDB. This product uses the TMDB API but is not
endorsed or certified by TMDB.

Trailer playback uses YouTube embeds. Cast information comes from Wikipedia
and Wikidata when no TMDB key is configured, and from TMDB when one is.

Streaming availability is provided by JustWatch through TMDB.

## Team

- Khon Sotheara
- Cheang Youpheng
- Chea Sela
- Khann Udomvirak

## Roadmap

- Account recovery / password reset
- Live deployment
