"""Shared helpers: fetching, link rules, title cleanup."""
import re
import html
import datetime as dt
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse, quote_plus

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
TIMEOUT = 25


class Blocked(Exception):
    """Source refused the automated check (403, bot wall, etc.)."""


class Empty(Exception):
    """Source loaded but nothing usable could be extracted."""


_session = requests.Session()
_session.headers.update({
    "User-Agent": UA,
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
})

BOT_WALL_MARKERS = ("just a moment", "cf-chl", "access denied", "captcha",
                    "are you a robot", "verify you are human")


def get(url, *, json=False, headers=None, allow_wall_check=True):
    try:
        r = _session.get(url, timeout=TIMEOUT, headers=headers or {})
    except (requests.Timeout, requests.ConnectionError) as e:
        raise Blocked(f"no response ({type(e).__name__})")
    if r.status_code in (401, 403, 429, 202) or (r.status_code == 200 and not r.content):
        raise Blocked(f"HTTP {r.status_code}")
    if r.status_code >= 400:
        raise Blocked(f"HTTP {r.status_code}")
    if json:
        return r.json()
    if "charset" not in r.headers.get("Content-Type", "").lower():
        r.encoding = "utf-8"  # pages that don't declare a charset are almost always UTF-8
    text = r.text
    if allow_wall_check and len(text) < 20000:
        low = text.lower()
        if any(m in low for m in BOT_WALL_MARKERS):
            raise Blocked("bot check page")
    return text


def rss_items(xml_text):
    """Return list of dicts (title, link, element) from an RSS/Atom feed."""
    root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    out = []
    for item in root.iter():
        tag = item.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        title, link = None, None
        for ch in item:
            ctag = ch.tag.split("}")[-1]
            if ctag == "title" and ch.text:
                title = ch.text
            elif ctag == "link":
                link = ch.text or ch.attrib.get("href")
        out.append({"title": title, "link": link, "el": item})
    return out


def clean(text):
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


KICKERS = re.compile(
    r"^(?:•\s*)?(?:live updates?|live|video|analysis|opinion|exclusive|breaking|watch|"
    r"for subscribers|developing|new|updated)\b[:\s|•-]*", re.I)


def clean_headline(text):
    text = clean(text)
    for _ in range(3):
        text = KICKERS.sub("", text).strip()
        text = re.sub(r"^(?:a|an|\d+)\s+(?:sec|secs|min|mins|minutes?|hours?|hrs?)\s+ago\s*",
                      "", text, flags=re.I)
    text = re.sub(r"\s+\d{1,2}:\d{2}$", "", text)  # trailing video duration
    return text.strip(" |•-")


def search_url(engine, term):
    q = quote_plus(term)
    return {
        "x": f"https://x.com/search?q={q}&src=trend_click",
        "bsky": f"https://bsky.app/search?q={q}",
        "gtrends": f"https://trends.google.com/trends/explore?q={q}&geo=US&date=now%201-d",
        "netflix": f"https://www.netflix.com/search?q={q}",
        "google": f"https://www.google.com/search?q={q}",
        "justwatch": f"https://www.justwatch.com/us/search?q={q}",
    }[engine]


# ---- link rules -----------------------------------------------------------
PLACEHOLDER = re.compile(r"^(spotify|apple|global|us|top|chart|#)\s*.*#\d+$", re.I)
LIST_PAGE_HINTS = ("mostviewed.today", "/charts", "/chart/", "/top10", "trends24.in",
                   "getdaytrends", "xtwittertrends", "kworb.net", "tokchart.com")


PHOTO_CREDIT = re.compile(r"(getty images|ap photo|/ap$|reuters/|photo by|photograph:|courtesy of|"
                          r"\bimagn\b|shutterstock|/afp|afp via|bloomberg via)", re.I)


def valid_item(item):
    """Enforce spec link rules. Returns cleaned item or None (drop)."""
    title = clean(item.get("title"))
    url = (item.get("url") or "").strip()
    if not title or len(title) < 2 or PLACEHOLDER.match(title) or PHOTO_CREDIT.search(title):
        return None
    if not url.startswith(("http://", "https://")):
        return None
    host = urlparse(url).netloc.lower()
    if any(h in url for h in LIST_PAGE_HINTS):
        return None
    if "tiktok.com" in host:
        m = re.search(r"/music/[^/?#]*?-?(\d+)$", url.split("?")[0])
        if not m or re.search(r"/music/-", url) or int(m.group(1)) <= 0:
            return None
    if "youtube" in host or "youtu.be" in host:
        if not re.match(r"https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}$", url):
            return None
    if "bsky.app" in host and "/feed/" in url:
        return None
    item = dict(item)
    item["title"] = title
    item["url"] = url
    return item


def finalize(items, limit):
    out, seen = [], set()
    for it in items:
        it = valid_item(it)
        if not it or it["url"] in seen:
            continue
        seen.add(it["url"])
        out.append(it)
        if len(out) >= limit:
            break
    if not out:
        raise Empty("no items with a real title and link")
    return out


def recent_date_in_url(url, days=3):
    """True if URL has no date, or a date within `days` days."""
    m = (re.search(r"/(20\d\d)/(\d\d)/(\d\d)/", url)
         or re.search(r"/(20\d\d)-(\d\d)-(\d\d)/", url))
    if not m:
        return True
    try:
        d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return True
    return (dt.date.today() - d).days <= days


def absolutize(base, href):
    return urljoin(base, href).split("#")[0]
