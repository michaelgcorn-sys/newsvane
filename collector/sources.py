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
    """Prefer an explicit headline element inside the link."""
    for el in a.find_all(True):
        cls = " ".join(el.get("class", [])).lower()
        if el.name in ("h1", "h2", "h3", "h4") or re.search(r"(headline|title|hed\b|-hed)", cls):
            t = clean_headline(el.get_text(" ", strip=True))
            if len(t.split()) >= 4:
                return t
    return clean_headline(a.get_text(" ", strip=True))


def homepage_top(base, pattern, n=2, html_text=None):
    """Top stories by homepage prominence = first story links in page order."""
    s = soup(html_text or get(base))
    items, seen = [], set()
    for a in s.find_all("a", href=True):
        url = absolutize(base, a["href"]).split("?")[0]
        if not re.search(pattern, url) or url in seen or not recent_date_in_url(url):
            continue
        title = _anchor_title(a)
        if len(title.split()) < 4:
            continue
        seen.add(url)
        items.append({"title": title, "url": url, "meta": "homepage"})
        if len(items) >= n + 2:
            break
    return finalize(items, n)


def rss_top(feed, n=2, meta="RSS feed"):
    items = [{"title": clean(i["title"]), "url": (i["link"] or "").strip(), "meta": meta}
             for i in rss_items(get(feed, allow_wall_check=False))]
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
]


RSS_LABELS = {"https://feeds.washingtonpost.com/rss/national": "national-news RSS feed (homepage blocked)"}


def make_outlet(base, pattern, feed):
    def fn():
        return homepage_or_rss(base, pattern, feed,
                               RSS_LABELS.get(feed, "RSS feed (homepage blocked)"))
    return fn


def drudge():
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
    title = clean(f.get_text(" ", strip=True))
    url = a["href"].strip()
    # strip tracking query noise but keep paywall-unlock codes intact
    return finalize([{"title": title.title() if title.isupper() else title,
                      "url": url, "meta": "splash"}], 1)


# =========================================================================
# TRENDS & SOCIAL
# =========================================================================

def google_trends():
    xml = get("https://trends.google.com/trending/rss?geo=US", allow_wall_check=False)
    out = []
    for it in rss_items(xml):
        el = it["el"]
        traffic, news_title, news_url = "", None, None
        for ch in el.iter():
            tag = ch.tag.split("}")[-1]
            if tag == "approx_traffic":
                traffic = ch.text or ""
            elif tag == "news_item_title" and not news_title:
                news_title = clean(ch.text)
            elif tag == "news_item_url" and not news_url:
                news_url = (ch.text or "").strip()
        term = clean(it["title"])
        out.append({"title": term, "url": search_url("gtrends", term),
                    "meta": f"{traffic} searches" if traffic else "",
                    "related": {"title": news_title, "url": news_url} if news_url else None,
                    "_traffic": int(re.sub(r"\D", "", traffic) or 0)})
    out.sort(key=lambda x: -x["_traffic"])
    for o in out:
        o.pop("_traffic")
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
    return finalize(out, 10)


def _kworb_spotify(n):
    s = soup(get("https://kworb.net/spotify/country/us_daily.html"))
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
                    "meta": f"#{clean(tds[0].get_text())} · {clean(tds[6].get_text())} streams yesterday"})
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
