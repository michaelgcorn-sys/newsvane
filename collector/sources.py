"""One function per source. Each returns a list of items:
    {"title": str, "url": str, "meta": str (optional)}
or raises Blocked / Empty. Items are checked against the link rules in
common.finalize(). Never return placeholder or list-page links."""
import re
import json
import datetime as dt
import os
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from common import (get, rss_items, clean, clean_headline, search_url, finalize,
                    recent_date_in_url, absolutize, Blocked, Empty)


def soup(html_text):
    return BeautifulSoup(html_text, "html.parser")


# =========================================================================
# NEWS
# =========================================================================

def _anchor_title(a):
    """Prefer the tightest headline element inside the link (so a wrapper that
    also holds the summary or a timestamp isn't used)."""
    best = None
    for el in a.find_all(True):
        cls = " ".join(el.get("class", [])).lower()
        if el.name in ("h1", "h2", "h3", "h4") or re.search(r"(headline|title|hed\b|[-_]hed)", cls):
            tx = clean_headline(el.get_text(" ", strip=True))
            if len(tx.split()) >= 4 and (best is None or len(tx) < len(best)):
                best = tx
    return best or clean_headline(a.get_text(" ", strip=True))


def homepage_top(base, pattern, n=5, html_text=None):
    """Top stories by homepage prominence = first story links in page order."""
    s = soup(html_text or get(base))
    items, seen = [], set()
    for a in s.find_all("a", href=True):
        url = absolutize(base, a["href"])
        url = url if "story?id=" in url else url.split("?")[0]
        if not re.search(pattern, url) or url in seen or not recent_date_in_url(url):
            continue
        title = _anchor_title(a)
        if len(title.split()) < 4:
            continue
        seen.add(url)
        items.append({"title": title, "url": url, "meta": "homepage"})
        if len(items) >= n:
            break
    return finalize(items, n)


def rss_top(feed, n=5, meta="RSS feed", max_age_h=24):
    from email.utils import parsedate_to_datetime
    now = dt.datetime.now(dt.timezone.utc)
    items = []
    for i in rss_items(get(feed, allow_wall_check=False)):
        pub = None
        for ch in i["el"]:
            if ch.tag.split("}")[-1] in ("pubDate", "published", "updated") and ch.text:
                try:
                    pub = parsedate_to_datetime(ch.text) if "," in ch.text else dt.datetime.fromisoformat(ch.text.replace("Z", "+00:00"))
                except Exception:
                    pub = None
                break
        if pub and pub.tzinfo and (now - pub).total_seconds() > max_age_h * 3600:
            continue  # old story
        items.append({"title": clean(i["title"]), "url": (i["link"] or "").strip(), "meta": meta,
                      **({"published": pub.isoformat()} if pub and pub.tzinfo else {})})
    return finalize(items, n)


def homepage_or_rss(base, pattern, feed, rss_meta="RSS feed (homepage blocked)"):
    try:
        return homepage_top(base, pattern)
    except (Blocked, Empty) as e:
        if not feed:
            raise
        items = rss_top(feed, meta=rss_meta)
        return items


NEWS_OUTLETS = [
    # key, label, homepage, story-URL pattern, RSS fallback (live, labelled)
    ("fox", "Fox News", "https://www.foxnews.com/",
     r"foxnews\.com/(politics|us|world|media|entertainment|opinion|sports|lifestyle|health|science|tech|travel|faith-values|auto|food-drink)/[a-z0-9-]{15,}$",
     "https://moxie.foxnews.com/google-publisher/latest.xml"),
    ("cnn", "CNN", "https://www.cnn.com/", r"cnn\.com/20\d\d/\d\d/\d\d/", None),
    ("nyt", "New York Times", "https://www.nytimes.com/", r"nytimes\.com/20\d\d/\d\d/\d\d/",
     "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml"),
    ("wapo", "Washington Post", "https://www.washingtonpost.com/",
     r"washingtonpost\.com/.+/20\d\d/\d\d/\d\d/", "https://feeds.washingtonpost.com/rss/national"),
    ("lat", "LA Times", "https://www.latimes.com/", r"latimes\.com/.+/story/20\d\d-\d\d-\d\d/", None),
    ("wtimes", "Washington Times", "https://www.washingtontimes.com/",
     r"washingtontimes\.com/news/20\d\d/[a-z]{3}/\d+/", None),
    ("nbc", "NBC News", "https://www.nbcnews.com/", r"nbcnews\.com/.+-rcna\d+$", None),
    ("redstate", "RedState", "https://redstate.com/", r"redstate\.com/[a-z0-9_-]+/20\d\d/\d\d/\d\d/", None),
    ("newsnation", "NewsNationNow.com", "https://www.newsnationnow.com/",
     r"newsnationnow\.com/[a-z0-9-]+/(?:[a-z0-9-]+/)*[a-z0-9-]{20,}/?$",
     "https://www.newsnationnow.com/feed/"),
    ("ap", "AP News", "https://apnews.com/", r"apnews\.com/article/", None),
    ("nypost", "New York Post", "https://nypost.com/", r"nypost\.com/20\d\d/\d\d/\d\d/(?:[a-z0-9-]+/)+$", None),
    ("dailymail", "Daily Mail (US)", "https://www.dailymail.co.uk/ushome/index.html",
     r"dailymail\.co\.uk/[a-z/]+/article-\d+/[^/]+\.html$", None),
    ("abc", "ABC News", "https://abcnews.go.com/", r"abcnews\.(?:go\.)?com/[A-Za-z/]+/[^/]+/story\?id=\d+$", None),
    ("cbs", "CBS News", "https://www.cbsnews.com/", r"cbsnews\.com/news/[a-z0-9-]{12,}/?$", None),
    ("npr", "NPR", "https://www.npr.org/", r"npr\.org/(?:sections/[a-z-]+/)?20\d\d/\d\d/\d\d/[a-z0-9-]+/", None),
    ("bbc", "BBC News", "https://www.bbc.com/news", r"bbc\.com/news/articles/[a-z0-9]+$", None),
    ("wsj", "Wall Street Journal", "https://www.wsj.com/", r"wsj\.com/[a-z-]+/[a-z0-9-]{20,}$",
     "https://feeds.content.dowjones.io/public/rss/RSSWorldNews"),
    ("bloomberg", "Bloomberg", "https://www.bloomberg.com/", r"bloomberg\.com/news/articles/",
     "https://feeds.bloomberg.com/politics/news.rss"),
    ("thehill", "The Hill", "https://thehill.com/", r"thehill\.com/[a-z-]+/\d+-", "https://thehill.com/news/feed/"),
    ("breitbart", "Breitbart", "https://www.breitbart.com/", r"breitbart\.com/[a-z-]+/20\d\d/\d\d/\d\d/[a-z0-9-]+/?$", None),
    ("tmz", "TMZ", "https://www.tmz.com/", r"tmz\.com/20\d\d/\d\d/\d\d/[a-z0-9-]+/?$", None),
    ("yahoo", "Yahoo News", "https://news.yahoo.com/", r"yahoo\.com/news/[a-z-]+/articles?/[a-z0-9-]+\.html$", None),
    ("foxbiz", "Fox Business", "https://www.foxbusiness.com/", r"foxbusiness\.com/[a-z-]+/[a-z0-9-]{15,}$", None),
    ("semafor", "Semafor", "https://www.semafor.com/", r"semafor\.com/article/\d\d/\d\d/20\d\d/[a-z0-9-]+$", None),
    ("huffpost", "HuffPost", "https://www.huffpost.com/", r"huffpost\.com/entry/[a-z0-9-]+_n_[0-9a-f]+$", None),
    ("dailywire", "Daily Wire", "https://www.dailywire.com/", r"dailywire\.com/news/[a-z0-9-]{12,}$", None),
]


RSS_LABELS = {"https://feeds.washingtonpost.com/rss/national": "national-news RSS feed (homepage blocked)"}


def make_outlet(base, pattern, feed):
    def fn():
        return homepage_or_rss(base, pattern, feed,
                               RSS_LABELS.get(feed, "RSS feed (homepage blocked)"))
    return fn


ABBR = {"US", "U.S.", "UK", "CA", "NY", "NYC", "LA", "DC", "TX", "FL", "AI", "FBI", "CIA", "DOJ", "ICE",
        "GOP", "CEO", "NFL", "NBA", "TV", "EU", "UN", "NATO", "IRS", "CDC", "FDA", "SEC", "MAGA", "ABC",
        "CBS", "NBC", "CNN", "MSNBC", "OK", "EV", "COVID", "II", "III"}
SMALL = {"a", "an", "the", "and", "but", "or", "for", "nor", "on", "at", "to", "by", "of", "in", "as", "vs"}


def _headline_case(s):
    out = []
    for i, w in enumerate(s.split()):
        core = re.sub(r"[^A-Za-z.]", "", w)
        if core.upper() in ABBR:
            out.append(w.upper())
        elif i and w.lower() in SMALL:
            out.append(w.lower())
        else:
            low = w.lower()
            m = re.search(r"[a-z]", low)
            out.append(low[:m.start()] + low[m.start()].upper() + low[m.start() + 1:] if m else w)
    return " ".join(out)


def drudge(n_more=7):
    """Drudge splash plus the top headlines in page order (the top-left
    items above the splash, then the first column stories)."""
    s = soup(get("https://www.drudgereport.com/"))
    best, best_size = None, -1
    for f in s.find_all("font", size=True):
        m = re.match(r"\+?(\d)", f["size"])
        if not m:
            continue
        size = int(m.group(1))
        a = f.find("a", href=True) or f.find_parent("a", href=True)
        if a and size > best_size:
            best, best_size = (f, a), size
    if not best:
        raise Empty("splash headline not found")
    f, a = best
    splash_title = clean(f.get_text(" ", strip=True))
    splash_url = a["href"].strip()
    splash_links = {x["href"].strip() for x in f.find_all("a", href=True)} | {splash_url}
    items = [{"title": _headline_case(splash_title) if splash_title.isupper() else splash_title,
              "url": splash_url, "meta": "splash"}]
    seen = set(splash_links)
    for x in s.find_all("a", href=True):
        href = x["href"].strip()
        title = clean(x.get_text(" ", strip=True)).rstrip(". ")
        if (href in seen or not href.startswith("http") or "drudgereport.com" in href
                or len(title.split()) < 3):
            continue
        seen.add(href)
        items.append({"title": title, "url": href, "meta": "top headline"})
        if len(items) >= 1 + n_more:
            break
    return finalize(items, 1 + n_more)


# =========================================================================
# TRENDS & SOCIAL
# =========================================================================

def google_trends():
    """Google Trends 'Trending now' (US). Kept in Google's order, which is
    newest-first, with the time each trend started."""
    from email.utils import parsedate_to_datetime
    from zoneinfo import ZoneInfo
    xml = get("https://trends.google.com/trending/rss?geo=US", allow_wall_check=False)
    out = []
    for it in rss_items(xml):
        el = it["el"]
        traffic, news_title, news_url, started = "", None, None, ""
        for ch in el.iter():
            tag = ch.tag.split("}")[-1]
            if tag == "approx_traffic":
                traffic = ch.text or ""
            elif tag == "news_item_title" and not news_title:
                news_title = clean(ch.text)
            elif tag == "news_item_url" and not news_url:
                news_url = (ch.text or "").strip()
            elif tag == "pubDate" and ch.text:
                try:
                    started = parsedate_to_datetime(ch.text).astimezone(
                        ZoneInfo("America/New_York")).strftime("%-I:%M %p ET")
                except Exception:
                    started = ""
        term = clean(it["title"])
        meta = " · ".join(x for x in [f"started {started}" if started else "",
                                       f"{traffic} searches" if traffic else ""] if x)
        out.append({"title": term, "url": search_url("gtrends", term), "meta": meta,
                    "related": {"title": news_title, "url": news_url} if news_url else None})
    return finalize(out, 12)


NEWSY = re.compile(
    r"(senate|house|congress|trump|biden|schumer|democrat|republican|gop|court|justice|"
    r"president|governor|mayor|election|vote|bill|law|war|israel|ukraine|russia|china|"
    r"iran|storm|earthquake|flood|fire|shooting|police|ice\b|fbi|doj|nato|tariff|"
    r"minister|military|strike|attack|killed|dead|crash|hurricane|tornado|indict|fed\b|"
    r"economy|inflation|stocks?|layoffs?|recall|outage)", re.I)


def x_trends():
    """X trends US via mirrors (X's own page is login-walled)."""
    errors = []
    try:
        s = soup(get("https://trends24.in/united-states/"))
        card = s.select_one(".trend-card") or s
        out = []
        for li in card.select("ol li")[:30]:
            a = li.find("a")
            if not a:
                continue
            name = clean(a.get_text())
            count = li.select_one(".tweet-count")
            out.append({"title": name, "url": search_url("x", name),
                        "meta": (clean(count.get("data-count") or count.get_text()) + " posts")
                        if count and clean(count.get_text()) else "",
                        "via": "trends24"})
        return finalize(out, 20)
    except (Blocked, Empty, Exception) as e:
        errors.append(f"trends24: {e}")
    s = soup(get("https://getdaytrends.com/united-states/"))
    out = []
    for tr in s.select("table tr")[:30]:
        a = tr.find("a")
        if not a:
            continue
        name = clean(a.get_text())
        cells = [clean(td.get_text()) for td in tr.find_all("td")]
        posts = next((c for c in cells if "tweet" in c.lower()), "")
        out.append({"title": name, "url": search_url("x", name),
                    "meta": posts.replace("tweets", "posts"), "via": "GetDayTrends"})
    return finalize(out, 20)


def x_news_from(general):
    """News-related items extracted from the general X list (labelled)."""
    return [dict(i, meta=(i.get("meta") or "") + (" · " if i.get("meta") else "") +
                 "news-related (from general list)")
            for i in general if NEWSY.search(i["title"])][:8]


def bluesky():
    d = get("https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrendingTopics?limit=15",
            json=True)
    out = []
    for t in d.get("topics", []):
        name = clean(t.get("displayName") or t.get("topic"))
        out.append({"title": name, "url": search_url("bsky", t.get("topic") or name),
                    "meta": clean(t.get("description"))[:140]})
    return finalize(out, 10)


def reddit():
    """Actual posts. Uses Reddit's official API if REDDIT_CLIENT_ID/SECRET are
    set (free app key); otherwise tries the public JSON (often blocked)."""
    cid, sec = os.environ.get("REDDIT_CLIENT_ID"), os.environ.get("REDDIT_CLIENT_SECRET")
    import requests
    ua = "cultural-pulse/1.0 (public dashboard)"
    if cid and sec:
        tok = requests.post("https://www.reddit.com/api/v1/access_token",
                            auth=(cid, sec), data={"grant_type": "client_credentials"},
                            headers={"User-Agent": ua}, timeout=20).json()["access_token"]
        d = requests.get("https://oauth.reddit.com/r/popular/top?t=hour&limit=25&geo_filter=US",
                         headers={"Authorization": f"bearer {tok}", "User-Agent": ua},
                         timeout=20).json()
    else:
        d = get("https://www.reddit.com/r/popular/top.json?t=hour&limit=25&geo_filter=US",
                json=True, headers={"User-Agent": ua})
    out = []
    for c in d["data"]["children"]:
        p = c["data"]
        if p.get("over_18"):
            continue
        out.append({"title": clean(p["title"]),
                    "url": "https://www.reddit.com" + p["permalink"],
                    "meta": f"r/{p['subreddit']} · {p.get('score', 0):,} upvotes"})
    return finalize(out, 10)


def tiktok_sounds():
    s = soup(get("https://tokchart.com/tiktok-trending-sounds/united-states"))
    out = []
    for tr in s.select("table tbody tr"):
        a = tr.select_one("a.ch-t, a.ui-t")
        if not a:
            continue
        href = a["href"]
        title = clean(a.get_text())
        by = tr.select_one(".ui-a")
        by = clean(by.get_text()) if by else ""
        by = re.sub(r"^by\s+", "", by)
        m = re.search(r"/sounds/([a-z0-9-]+)_(\d+)", href)
        if m:
            url = f"https://www.tiktok.com/music/{m.group(1)}-{m.group(2)}"
        elif "tiktok.com/music/" in href:
            url = href  # negative/malformed ids are dropped by link rules
        else:
            continue
        if title.lower() == "original audio" and by:
            title = f"Original audio — {by}"
            by_meta = ""
        else:
            by_meta = by
        tds = tr.find_all("td")
        perday = clean(tds[2].get_text()) if len(tds) > 2 else ""
        meta = " · ".join(x for x in [by_meta, f"{perday} videos/day" if perday else ""] if x)
        out.append({"title": title, "url": url, "meta": meta})
    return finalize(out, 10)


# =========================================================================
# ENGAGEMENT BOARDS
# =========================================================================

def youtube_trending():
    html_text = get("https://mostviewed.today/")
    s = soup(html_text)
    out = []
    for sc in s.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(sc.string or "")
        except Exception:
            continue
        if d.get("@type") != "ItemList":
            continue
        for el in d.get("itemListElement", []):
            m = re.search(r"/video/([A-Za-z0-9_-]{11})", el.get("url", ""))
            if not m:
                continue
            out.append({"title": clean(el.get("name")),
                        "url": f"https://www.youtube.com/watch?v={m.group(1)}",
                        "meta": f"#{el.get('position')} · " + clean(el.get("description"))})
        if out:
            break
    if not out:
        return youtube_kworb()
    return finalize(out, 10)


def youtube_kworb(n=10):
    """Backup: Kworb's YouTube trending chart for the US."""
    s = soup(get("https://kworb.net/youtube/trending/us.html"))
    out = []
    for tr in s.select("table tbody tr"):
        a = tr.find("a", href=re.compile(r"youtu\.?be"))
        tds = tr.find_all("td")
        if not a:
            continue
        m = re.search(r"(?:youtu\.be/|v=)([A-Za-z0-9_-]{11})", a["href"])
        if not m:
            continue
        out.append({"title": clean(a.get_text()) or clean(tds[2].get_text() if len(tds) > 2 else ""),
                    "url": f"https://www.youtube.com/watch?v={m.group(1)}",
                    "meta": f"#{clean(tds[0].get_text())} trending in the US (Kworb)"})
    return finalize(out, n)


def _kworb_spotify(n):
    s = soup(get("https://kworb.net/spotify/country/us_daily.html"))
    head = s.select_one("span.pagetitle") or s
    m = re.search(r"(20\d\d)/(\d\d)/(\d\d)", head.get_text())
    day = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%b %-d") if m else None
    when = f"streams on {day}" if day else "daily streams"
    out = []
    for tr in s.select("table tbody tr"):
        tds = tr.find_all("td")
        a = tr.find("a", href=re.compile(r"track/"))
        if len(tds) < 7 or not a:
            continue
        tid = re.search(r"track/([A-Za-z0-9]+)\.html", a["href"]).group(1)
        artist = tr.find("a", href=re.compile(r"artist/"))
        name = (f"{clean(a.get_text())} — {clean(artist.get_text())}" if artist
                else clean(tds[2].get_text()))
        out.append({"title": name, "url": f"https://open.spotify.com/track/{tid}",
                    "meta": f"#{clean(tds[0].get_text())} · {clean(tds[6].get_text())} {when}"})
    return finalize(out, n)


def music():
    return _kworb_spotify(10)


def wikipedia():
    """Official Wikimedia API — most-read English Wikipedia articles, latest full day."""
    skip = re.compile(r"^(Main_Page|Special:|Wikipedia:|Portal:|File:|Help:|Talk:|Template:|"
                      r"XXX|Cleopatra|Bible|Pornhub|Xvideos|Xxx|.*\.xxx$)", re.I)
    for back in (1, 2):
        day = dt.datetime.utcnow().date() - dt.timedelta(days=back)
        try:
            d = get("https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/"
                    f"all-access/{day:%Y/%m/%d}", json=True,
                    headers={"User-Agent": "cultural-pulse/1.0 (public dashboard)"})
            break
        except Blocked:
            d = None
    if not d:
        raise Blocked("Wikimedia API unavailable")
    out = []
    for a in d["items"][0]["articles"]:
        t = a["article"]
        if skip.match(t) or t == "-":
            continue
        out.append({"title": t.replace("_", " "),
                    "url": f"https://en.wikipedia.org/wiki/{quote_plus(t, safe='()_,')}",
                    "meta": f"{a['views']:,} views on {day:%b %-d}"})
    return finalize(out, 10)


def streaming_top10():
    out = []
    for kind, path in (("TV", "/tv"), ("Film", "")):
        s = soup(get(f"https://www.netflix.com/tudum/top10/united-states{path}"))
        for i, tr in enumerate(s.select("table tbody tr")[:5], 1):
            td = tr.find("td")
            if not td:
                continue
            name = clean(re.sub(r"^\d+\s*", "", td.get_text(" ", strip=True)))
            weeks = tr.find_all("td")
            wk = clean(weeks[1].get_text()) if len(weeks) > 1 else ""
            out.append({"title": name, "url": search_url("netflix", name),
                        "meta": f"Netflix {kind} #{i}" + (f" · {wk} wk in Top 10" if wk else "")})
    return finalize(out, 10)


def twitch_live():
    cid, sec = os.environ.get("TWITCH_CLIENT_ID"), os.environ.get("TWITCH_CLIENT_SECRET")
    if not (cid and sec):
        raise Blocked("needs free Twitch API key (TWITCH_CLIENT_ID/SECRET)")
    import requests
    tok = requests.post("https://id.twitch.tv/oauth2/token",
                        params={"client_id": cid, "client_secret": sec,
                                "grant_type": "client_credentials"}, timeout=20).json()["access_token"]
    d = requests.get("https://api.twitch.tv/helix/streams?first=15",
                     headers={"Client-Id": cid, "Authorization": f"Bearer {tok}"}, timeout=20).json()
    out = [{"title": f"{s['user_name']} — {clean(s['title'])[:90]}",
            "url": f"https://www.twitch.tv/{s['user_login']}",
            "meta": f"{s['viewer_count']:,} watching · {s.get('game_name', '')}"}
           for s in d.get("data", [])]
    return finalize(out, 8)


def imdb_moviemeter():
    html_text = get("https://www.imdb.com/chart/moviemeter/")
    s = soup(html_text)
    out = []
    for sc in s.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(sc.string or "")
        except Exception:
            continue
        for el in d.get("itemListElement", []):
            it = el.get("item", {})
            if it.get("url"):
                out.append({"title": clean(it.get("name")), "url": it["url"].split("?")[0],
                            "meta": "IMDb MOVIEmeter"})
    return finalize(out, 8)


def podcasts():
    s = soup(get("https://www.podengine.ai/podcasts/charts/spotify/us/top-podcasts"))
    out = []
    for a in s.find_all("a", href=re.compile(r"^/podcasts/(?!charts)[a-z0-9-]+$")):
        out.append({"title": clean(a.get_text(" ", strip=True)),
                    "url": absolutize("https://www.podengine.ai/", a["href"]),
                    "meta": "Spotify US"})
    try:
        sp = finalize(out, 5)
        for i, x in enumerate(sp, 1):
            x["meta"] = f"Spotify US #{i}"
    except Empty:
        sp = []
    try:
        ap = apple_podcasts(5)
    except Exception:
        ap = []
    if not (sp or ap):
        raise Empty("neither Spotify nor Apple chart loaded")
    return sp + ap


def apple_podcasts(n=5):
    d = get("https://rss.applemarketingtools.com/api/v2/us/podcasts/top/10/podcasts.json",
            json=True)
    out = [{"title": r["name"], "url": r["url"], "meta": f"Apple US #{i} · {r.get('artistName', '')}"}
           for i, r in enumerate(d["feed"]["results"], 1)]
    return finalize(out, n)


# =========================================================================
# TOUCHSTONES
# =========================================================================

def touch_movie():
    s = soup(get("https://www.the-numbers.com/weekend-box-office-chart"))
    for tr in s.find_all("tr"):
        a = tr.find("a", href=re.compile(r"^/movie/"))
        tds = tr.find_all("td")
        if a and len(tds) >= 4:
            gross = next((clean(t.get_text()) for t in tds if "$" in t.get_text()), "")
            return finalize([{"title": clean(a.get_text()),
                              "url": absolutize("https://www.the-numbers.com/", a["href"]),
                              "meta": f"#1 at the weekend box office · {gross}"}], 1)
    raise Empty("chart table not found")


def touch_game():
    d = get("https://api.steampowered.com/ISteamChartsService/GetMostPlayedGames/v1/", json=True)
    top = d["response"]["ranks"][0]
    appid = top["appid"]
    info = get(f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=basic",
               json=True)
    name = info[str(appid)]["data"]["name"]
    return finalize([{"title": name, "url": f"https://store.steampowered.com/app/{appid}/",
                      "meta": f"#1 most played on Steam · {top.get('peak_in_game', 0):,} peak players"}], 1)


def touch_song():
    x = _kworb_spotify(1)[0]
    x["meta"] = "#1 on Spotify US daily · " + x["meta"].split("· ", 1)[-1]
    return [x]


def touch_podcast():
    try:
        x = apple_podcasts(1)[0]
        x["meta"] = "#1 on Apple Podcasts US"
    except Exception:
        x = podcasts()[0]
        x["meta"] = "#1 on Spotify podcasts US"
    return [x]


def touch_tv():
    s = soup(get("https://www.netflix.com/tudum/top10/united-states/tv"))
    td = s.select_one("table tbody tr td")
    if not td:
        raise Empty("table not found")
    name = clean(re.sub(r"^\d+\s*", "", td.get_text(" ", strip=True)))
    return finalize([{"title": name, "url": search_url("netflix", name),
                      "meta": "#1 show on Netflix US this week"}], 1)


# =========================================================================
# ADDED: Google News route for outlets that block (AP, Washington Times)
# =========================================================================

def google_news_top(site, n=3, label="via Google News (homepage blocked)"):
    """Latest stories from one outlet via Google News' public RSS. Each Google
    link is resolved to the outlet's own story URL (the item itself)."""
    from googlenewsdecoder import gnewsdecoder
    xml = get(f"https://news.google.com/rss/search?q=site:{site}+when:4h&hl=en-US&gl=US&ceid=US:en",
              allow_wall_check=False)
    out = []
    for it in rss_items(xml)[:12]:
        title = re.sub(r"\s+-\s+[^-]+$", "", clean(it["title"]))  # drop " - Outlet"
        if re.match(r"(letter to the editor|opinion|editorial|photos?:|video:)", title, re.I):
            continue
        try:
            r = gnewsdecoder(it["link"], interval=0)
        except Exception:
            continue
        url = r.get("decoded_url") if isinstance(r, dict) and (r.get("success") or r.get("status")) else None
        if url and site in url and not GN_SKIP_URL.search(url):
            out.append({"title": title, "url": url.split("?")[0], "meta": label})
        if len(out) >= n:
            break
    return finalize(out, n)


GN_ONLY = [
    # key, label, Google News site filter
    ("reuters", "Reuters", "reuters.com"),
    ("usatoday", "USA Today", "usatoday.com/story/news"),  # news section only (its feed is mostly sports otherwise)
    ("guardian", "Guardian US", "theguardian.com/us-news"),
    ("politico", "Politico", "politico.com"),
    ("axios", "Axios", "axios.com"),
    ("newsmax", "Newsmax", "newsmax.com"),
    ("people", "People", "people.com"),
    ("cnbc", "CNBC", "cnbc.com"),
    ("mediaite", "Mediaite", "mediaite.com"),
]

GN_SKIP_URL = re.compile(r"/(opinion|commentisfree|newsletters?|video|videos|podcasts?|live-?blog|sports?|"
                         r"betting|shopping|deals|reviewed)/", re.I)


def make_gn_only(site):
    def fn():
        return google_news_top(site, label="via Google News (homepage blocks automated checks)")
    return fn


def make_outlet_gn(base, pattern, site):
    def fn():
        try:
            return homepage_top(base, pattern)
        except (Blocked, Empty):
            return google_news_top(site)
    return fn


# =========================================================================
# ADDED: Nielsen weekly Top 10s (streaming, linear TV, video games)
# =========================================================================

_NIELSEN = {}


def _nielsen_tables():
    if "t" not in _NIELSEN:
        s = soup(get("https://www.nielsen.com/data-center/top-ten/"))
        tables = []
        for tb in s.find_all("table"):
            heading = tb.find_previous(string=re.compile(r"(Week|Nov|Dec|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct)\.?\s.*20\d\d"))
            rows = [[clean(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
                    for tr in tb.find_all("tr")]
            tables.append({"rows": rows, "when": clean(heading) if heading else ""})
        _NIELSEN["t"] = tables
    return _NIELSEN["t"]


def _nielsen_find(header_has, first_col_test=None, skip=0):
    """Find the n-th Nielsen table whose header row contains header_has."""
    hits = [t for t in _nielsen_tables() if t["rows"] and header_has in " ".join(t["rows"][0]).upper()]
    if first_col_test:
        hits = [t for t in hits if len(t["rows"]) > 1 and first_col_test(t)]
    if len(hits) <= skip:
        raise Empty(f"Nielsen table '{header_has}' not found")
    return hits[skip]


def _week(t):
    w = re.sub(r"^Week (of|ended)\s*", "", t["when"]).split("|")[0].strip()
    return w


def nielsen_streaming(n=10):
    t = _nielsen_find("STREAMING PROVIDER")  # first = Overall
    out = []
    for r in t["rows"][1:]:
        if len(r) < 3:
            continue
        name, rank, mins = r[0], r[1], r[2]
        prov = r[-1]
        out.append({"title": name, "url": search_url("justwatch", name),
                    "meta": f"#{rank} · {mins}M minutes · {prov} · week of {_week(t)}"})
    return finalize(out, n)


ACRO = {"CBS", "NBC", "ABC", "FOX", "ESPN", "NFL", "NBA", "NHL", "MLB", "CNN", "HGTV", "TNT", "TBS",
        "FS1", "NCAA", "SEC", "ACC", "UFC", "WWE", "AMC", "TLC", "USA", "PBS", "HBO", "BET", "MSNBC",
        "CNBC", "ESPN2", "MTV", "VH1", "II", "III", "IV", "SNL", "NCIS", "FBI", "CSI", "TV"}


def _tv_case(s):
    words = []
    for w in s.split():
        core = re.sub(r"[^A-Za-z0-9]", "", w).upper()
        if core in ACRO:
            words.append(w.upper())
        elif w.upper() in ("VS.", "VS"):
            words.append("vs.")
        else:
            words.append(w.capitalize() if w.isupper() else w)
    return " ".join(words)


def nielsen_linear(n=10):
    t = _nielsen_find("VIEWERS P2+")  # first = Total (broadcast + cable + syndication)
    out = []
    for r in t["rows"][1:]:
        if len(r) < 3:
            continue
        name = _tv_case(r[0])
        out.append({"title": name, "url": search_url("google", f"{name} {r[-1]}"),
                    "meta": f"#{r[1]} · {r[2]}K viewers · {r[-1]} · week of {_week(t)}"})
    return finalize(out, n)


def nielsen_games(n=10):
    t = _nielsen_find("PREVIOUS WEEK")
    out = []
    for r in t["rows"][1:]:
        if len(r) < 2:
            continue
        out.append({"title": r[0], "url": search_url("google", f"{r[0]} video game"),
                    "meta": f"#{r[1]} console & PC · last week #{r[2] if len(r) > 2 else '—'} · week ended {_week(t)}"})
    return finalize(out, n)


# =========================================================================
# ADDED: books, movies, music, streaming culture boards
# =========================================================================

PW_NONFICTION = "https://www.publishersweekly.com/pw/nielsen/HardcoverNonfiction.html"


def books_pw(n=10, url=PW_NONFICTION):
    """Publishers Weekly bestsellers — Circana BookScan unit sales.
    Default: Hardcover Nonfiction."""
    html_text = get(url)
    s = soup(html_text)
    week = re.search(r"for the week ended ([A-Z][a-z]+\.? \d+, 20\d\d)", html_text)
    week = week.group(1) if week else ""
    out = []
    for tr in s.select("table tr"):
        t = tr.select_one(".nielsen-booktitle")
        if not t:
            continue
        title = re.sub(r"\s*\((?:Special|Deluxe|Collector).*?\)", "", clean(t.get_text()))
        if len(title) > 55:
            parts, acc = title.split(":"), ""
            for part in parts:
                nxt = (acc + ":" + part) if acc else part
                if len(nxt) > 55 and acc:
                    break
                acc = nxt
            title = acc.strip()
        info = tr.select_one(".nielsen-bookinfo")
        divs = info.find_all("div", recursive=False) if info else []
        author = clean(divs[1].get_text()).split(",")[0] if len(divs) > 1 else ""
        isbn = re.search(r"97[89]-?\d[\d-]{9,15}", tr.get_text())
        units = tr.select_one(".nielsen-small-info")
        units = re.search(r"UNITS SOLD:\s*([\d,]+)", units.get_text()) if units else None
        if not isbn:
            continue
        isbn = isbn.group(0).replace("-", "")
        rank = clean(tr.select_one(".nielsen-rank").get_text())
        out.append({"title": f"{title} — {author}" if author else title,
                    "url": f"https://bookshop.org/book/{isbn}",
                    "meta": f"#{rank} · {units.group(1) if units else '?'} copies sold" +
                            (f" · week ended {week}" if week else "")})
    return finalize(out, n)


def books_apple(n=5):
    d = get("https://rss.applemarketingtools.com/api/v2/us/books/top-paid/10/books.json", json=True)
    out = [{"title": f"{r['name']} — {r.get('artistName', '')}", "url": r["url"],
            "meta": f"Apple Books #{i} paid"} for i, r in enumerate(d["feed"]["results"], 1)]
    return finalize(out, n)


def books():
    return books_pw(10)


def billboard_hot100(n=10):
    html_text = get("https://www.billboard.com/charts/hot-100/")
    s = soup(html_text)
    week = re.search(r"Week of ([A-Z][a-z]+ \d+, 20\d\d)", html_text)
    out = []
    for i, row in enumerate(s.select("ul.o-chart-results-list-row"), 1):
        t = row.select_one("h3#title-of-a-story")
        if not t:
            continue
        a = t.find_next("span")
        song, artist = clean(t.get_text()), clean(a.get_text()) if a else ""
        out.append({"title": f"{song} — {artist}",
                    "url": "https://open.spotify.com/search/" + quote_plus(f"{song} {artist}").replace("+", "%20"),
                    "meta": f"Hot 100 #{i}" + (f" · week of {week.group(1)}" if week else "")})
    return finalize(out, n)


def itunes_movies(n=10):
    d = get("https://itunes.apple.com/us/rss/topmovies/limit=10/json", json=True)
    out = []
    for i, e in enumerate(d["feed"]["entry"], 1):
        link = e["link"]
        link = link if isinstance(link, dict) else link[0]
        out.append({"title": e["im:name"]["label"], "url": link["attributes"]["href"].split("?")[0],
                    "meta": f"#{i} digital purchase/rental · {e.get('im:price', {}).get('label', '')}"})
    return finalize(out, n)


def box_office_weekend(n=10):
    s = soup(get("https://www.the-numbers.com/weekend-box-office-chart"))
    out = []
    for tr in s.find_all("tr"):
        a = tr.find("a", href=re.compile(r"^/movie/"))
        tds = tr.find_all("td")
        if not (a and len(tds) >= 4):
            continue
        gross = next((clean(t.get_text()) for t in tds if "$" in t.get_text()), "")
        out.append({"title": clean(a.get_text()), "url": absolutize("https://www.the-numbers.com/", a["href"]),
                    "meta": f"#{clean(tds[0].get_text())} · {gross} weekend"})
    return finalize(out, n)


def rotten_tomatoes():
    out = []
    for kind, path in (("In theaters", "movies_in_theaters"), ("At home", "movies_at_home")):
        s = soup(get(f"https://www.rottentomatoes.com/browse/{path}/sort:popular"))
        for i, tile in enumerate(s.select('div.flex-container'), 1):
            p = tile.select_one('[data-qa="discovery-media-list-item"]')
            t = tile.select_one('[data-qa="discovery-media-list-item-title"]')
            if not (p and t and p.get("media-url")):
                continue
            score = tile.select_one('[slot="criticsScore"]')
            sc = clean(score.get_text()) if score else ""
            out.append({"title": clean(t.get_text()),
                        "url": "https://www.rottentomatoes.com" + p["media-url"],
                        "meta": f"{kind} #{i}" + (f" · {sc} critics" if sc else ""),
                        "_k": kind})
            if sum(1 for o in out if o["_k"] == kind) >= 5:
                break
    for o in out:
        o.pop("_k")
    return finalize(out, 10)


def twitch_metrics(n=8):
    s = soup(get("https://www.twitchmetrics.net/channels/viewership"))
    out, seen = [], set()
    for li in s.select("li.list-group-item"):
        a = li.find("a", href=re.compile(r"^/c/\d+-"))
        if not a:
            continue
        login = a["href"].split("-", 1)[1]
        if login in seen:
            continue
        seen.add(login)
        txt = li.get_text(" | ", strip=True)
        game = re.search(r"\|\s*(?:EN|ES|PT|FR|DE|KO|JA|RU)\s*\|\s*([^|]+)\|", txt)
        out.append({"title": login, "url": f"https://www.twitch.tv/{login}",
                    "meta": "most watched this month" + (f" · {game.group(1).strip()}" if game else "")})
    for it in out:
        name = next((clean(x.get_text()) for x in s.find_all("a", href=re.compile(rf"-{re.escape(it['title'])}$"))
                     if clean(x.get_text())), None)
        if name:
            it["title"] = name
    return finalize(out, n)


SPORTS_SLUG = re.compile(r"^(nba|nfl|nhl|mlb|ncaa|cbb|cfb|epl|ucl|uel|mls|wnba|atp|wta|ufc|f1|lal|sea|bun|fl1|"
                         r"ser|tennis|soccer|golf|boxing|nascar)-|-vs-", re.I)


def polymarket(n=8):
    d = get("https://gamma-api.polymarket.com/events?order=volume24hr&ascending=false&closed=false&limit=40",
            json=True)
    out = []
    for e in d:
        slug = e.get("slug") or ""
        if SPORTS_SLUG.search(slug) or " vs. " in (e.get("title") or ""):
            continue
        vol = float(e.get("volume24hr") or 0)
        out.append({"title": clean(e.get("title")), "url": f"https://polymarket.com/event/{slug}",
                    "meta": f"${vol/1e6:,.1f}M traded in 24h" if vol >= 1e6 else f"${vol/1e3:,.0f}K traded in 24h"})
    return finalize(out, n)


# ---- touchstones from the new sources ----

def touch_book():
    x = books_pw(1)[0]
    x["meta"] = "#1 nonfiction book, hardcover (Circana BookScan via PW) · " + x["meta"].split("· ", 1)[-1]
    return [x]


def touch_game_nielsen():
    x = nielsen_games(1)[0]
    x["meta"] = "#1 video game, console & PC · " + x["meta"].split(" · ", 2)[-1]
    return [x]


def touch_streaming():
    x = nielsen_streaming(1)[0]
    x["meta"] = "#1 streaming show, all platforms (Nielsen) · " + x["meta"].split(" · ", 1)[-1]
    return [x]


def touch_broadcast():
    x = nielsen_linear(1)[0]
    x["meta"] = "#1 on TV (broadcast & cable, Nielsen) · " + x["meta"].split(" · ", 1)[-1]
    return [x]


def touch_song_billboard():
    x = billboard_hot100(1)[0]
    x["meta"] = "#1 on the Billboard Hot 100 · " + x["meta"].split(" · ", 1)[-1]
    return [x]
