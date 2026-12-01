# NewsVane

"What everyone's talking about": a public, self-refreshing dashboard showing
the last few hours of American conversation. That covers what every major
newsroom is leading with, what's trending on Google, X, Bluesky, Reddit and
TikTok, what people are watching and streaming, and the No. 1 touchstones.

**Live page:** https://michaelgcorn-sys.github.io/newsvane/

## How it works

- `.github/workflows/refresh.yml` runs every 30 minutes on GitHub's servers.
  It runs `collector/collect.py`, which checks every source in parallel (about
  30 seconds), writes `snapshot.json`, and publishes the page to GitHub Pages.
- `site/` is the page itself: plain HTML/CSS/JS that reads `snapshot.json`.
  It re-checks for a new snapshot every 2 minutes while open.
- No server, no database, no accounts, no cost.

## The rules it follows (from the spec)

- **True data age** in the header: "Updated … ET · Checked … ET". It goes
  red with a banner once the data is more than 45 minutes old.
- **Run window:** a run over 20 minutes is killed, and a new run always
  replaces an old one (`concurrency: cancel-in-progress`). A dead run can't
  block later cycles. If a run fails, the last good snapshot stays up with a
  "latest refresh failed" banner.
- **Blocked sources are omitted** for that cycle and listed at the bottom.
  They are never filled with old or guessed data.
- **Every item links to the item itself**: the story, the post, the video's
  youtube.com page, the TikTok sound, or a per-topic search for trend terms.
  Items without a real title or link are dropped (`collector/common.py`, `valid_item`).

## Editing by hand

`data/manual.json` holds what has no public live source:
- **#1 cable news show:** fill in title, link and "as of" date. The card
  stays hidden until it's filled in.
- **Card notes:** for example the Steam/GTA 6 explainer on the game card.

Edit it on GitHub with the pencil icon and commit. The next run picks it up.

## Optional keys (free) that turn on more sources

Add these in repo Settings → Secrets and variables → Actions:

| Secret | Turns on | Where to get it |
|---|---|---|
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | Reddit top posts | reddit.com/prefs/apps → create "script" app |
| `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET` | Twitch live | dev.twitch.tv/console → Register application |

## Instant refresh button (optional)

See `worker/README.md`. Without it, Refresh reloads the newest snapshot.

## Sources

| Section | Source | Method |
|---|---|---|
| News | Drudge splash, Fox, CNN, NYT, WaPo, LA Times, Washington Times, NBC, RedState, NewsNationNow.com, AP | Homepage, first story links in page order. NYT, Fox and NewsNationNow fall back to their live RSS feed (labelled) when the homepage blocks. AP and WaPo have no fallback and are omitted when blocked. |
| Trends | Google Trends realtime RSS; X via trends24 (GetDayTrends backup); Bluesky public API; Reddit API; TikTok sounds via Tokchart | |
| Boards | MostViewed.today (YouTube), Kworb (Spotify US), Wikimedia API (Wikipedia most-read, previous full day), Netflix Top 10 (official), Twitch API, IMDb MOVIEmeter, PodEngine (Spotify) + Apple Podcasts | |
| Touchstones | The Numbers (weekend box office), Steam most played, Spotify US #1, Apple Podcasts #1, Netflix US TV #1, manual cable news #1 | |

Not used (no public, working source): X direct, Facebook, NewsWhip, official
YouTube Trending/Charts, Spotify Charts, TikTok Creative Center songs, Virlo,
Trakt, Shazam, Letterboxd, JustWatch, Threads (no ranked public list), vidIQ
(no public page), BookRiot (weekly column, not automated yet).
