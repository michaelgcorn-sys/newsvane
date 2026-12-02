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

## Freshness and link checks (every refresh)

- Every item link is opened. Pages that are gone (404/410) are dropped.
  Sites that refuse automated checks are kept, because those links work for people.
- Every news story's publish time is read from the story itself, and anything
  older than 24 hours is dropped. The age ("2h ago") is shown next to it.
  RSS feed items older than 24 hours are dropped too, and the Google News route
  only looks at the last 4 hours.
- The top section always aims for three different stories: names trending on
  3+ sources, plus names several newsrooms are using in headlines at once.
  Names that point at the same story are merged into one card.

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

## Reddit

Reddit closed self-service API access in November 2025. New keys need manual
approval under its Responsible Builder Policy, and unauthenticated access is
blocked. The Reddit board turns on automatically only if approved
`REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` secrets are added.

## Instant refresh button (optional)

See `worker/README.md`. Without it, Refresh reloads the newest snapshot.

## Sources

| Section | Source | Method / cadence |
|---|---|---|
| News (36 newsrooms, 4 groups) | NY Post, Drudge (splash + top headlines), Daily Mail US, Yahoo News, Mediaite, People, TMZ · Fox, CNN, NBC, ABC, CBS, NewsNationNow.com, NPR · AP, Reuters, NYT, WaPo, WSJ, Bloomberg, USA Today, LA Times, Guardian US, BBC · Politico, Axios, Semafor, The Hill, HuffPost, Washington Times, RedState, Breitbart, Daily Wire, Newsmax; plus CNBC and Fox Business with the networks | Homepage first links in page order where the homepage allows it. Otherwise the outlet's own live RSS feed (NYT, WaPo, WSJ, Bloomberg, The Hill, NewsNationNow) or Google News' public feed resolved to the outlet's story URL (AP, Reuters, USA Today, Guardian, Politico, Axios, Washington Times, Newsmax, People, CNBC, Mediaite). Opinion, newsletters and video are skipped on the Google News route. Every fallback is labelled. |
| Trends | Google Trends realtime RSS · X via trends24 (GetDayTrends backup) · Bluesky public API · TikTok sounds via Tokchart · Polymarket most-traded events (sports excluded) | live / hourly |
| Watching | Nielsen Streaming Top 10, all platforms (weekly, ~3 wk lag) · Netflix Top 10 US (weekly) · Nielsen TV Top 10, broadcast & cable (weekly) · The Numbers weekend box office · Rotten Tomatoes most popular (theaters + at home) · iTunes top movie purchases/rentals · MostViewed.today (YouTube) · TwitchMetrics most-watched streamers | |
| Reading & listening | Publishers Weekly Hardcover Nonfiction = Circana BookScan unit sales (weekly) · Billboard Hot 100 (weekly) · Kworb Spotify US daily · PodEngine Spotify + Apple Podcasts · Nielsen video games Top 10, console & PC (weekly) · Wikimedia most-read | |
| Touchstones | #1 movie (weekend box office), #1 nonfiction book (BookScan), #1 streaming show (Nielsen), #1 on TV (Nielsen), #1 song (Billboard), #1 video game (Nielsen), #1 podcast (Apple), #1 cable news (manual) | |

Not used: X direct, Facebook, NewsWhip, official YouTube/Spotify charts, TikTok
Creative Center, Virlo, Trakt, Shazam, Letterboxd, JustWatch charts (need
JavaScript), IMDb (blocks automated checks; Rotten Tomatoes is used instead),
Reelgood (blocks), Amazon Charts (no data without JavaScript), NYT Books API
(needs key; BookScan via PW is the underlying sales data anyway), Threads, vidIQ.
