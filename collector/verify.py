"""Post-collection checks, run on every refresh.

1. Dead links: every item link (except per-topic search links) is opened.
   404 / 410 means the page is gone, so the item is dropped. Sites that refuse
   automated checks (403, 429, timeouts) are kept: those links work for people.
2. Old stories: for news items, the story's own publish time is read from the
   page (article:published_time, JSON-LD datePublished, <time datetime>) and
   anything older than MAX_NEWS_AGE_H is dropped. The age is shown on the page.
3. Each newsroom box is then trimmed to its normal size.
"""
import re
import json
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

import requests

from common import UA

MAX_NEWS_AGE_H = 24
NEWS_LIMIT = {"drudge": 5}
DEFAULT_NEWS_LIMIT = 2
SEARCH = re.compile(r"(google\.com/search|x\.com/search|bsky\.app/search|trends\.google|"
                    r"justwatch\.com/us/search|netflix\.com/search|open\.spotify\.com/search)")
DATE_PATTERNS = [
    r'property=["\']article:published_time["\']\s+content=["\']([^"\']+)',
    r'content=["\']([^"\']+)["\']\s+property=["\']article:published_time',
    r'itemprop=["\']datePublished["\']\s+content=["\']([^"\']+)',
    r'name=["\'](?:pubdate|publish-date|parsely-pub-date|date)["\']\s+content=["\']([^"\']+)',
    r'"datePublished"\s*:\s*"([^"]+)"',
    r'<time[^>]+datetime=["\']([^"\']+)',
]
H = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}


def _parse_time(s):
    s = s.strip()
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        m = re.match(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)", s)
        if not m:
            return None
        d = dt.datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:00+00:00")
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d


def check(url, want_date):
    """Returns (status, published_datetime_or_None)."""
    try:
        r = requests.get(url, headers=H, timeout=12, allow_redirects=True, stream=True)
        status = r.status_code
        pub = None
        if want_date and status == 200 and "html" in r.headers.get("Content-Type", ""):
            chunk = b""
            for part in r.iter_content(65536):
                chunk += part
                if len(chunk) > 600_000:
                    break
            html = chunk.decode("utf-8", "ignore")
            for pat in DATE_PATTERNS:
                m = re.search(pat, html, re.I)
                if m:
                    pub = _parse_time(m.group(1))
                    if pub:
                        break
        r.close()
        return status, pub
    except Exception as e:
        return type(e).__name__, None


def age_label(pub, now):
    mins = int((now - pub).total_seconds() // 60)
    if mins < 60:
        return f"{max(mins, 1)}m ago"
    if mins < 48 * 60:
        return f"{mins // 60}h ago"
    return f"{mins // 1440}d ago"


def verify(results, news_keys):
    now = dt.datetime.now(dt.timezone.utc)
    jobs = []
    for k, r in results.items():
        for it in r.get("items", []):
            if not SEARCH.search(it["url"]):
                jobs.append((k, it))
    with ThreadPoolExecutor(max_workers=32) as pool:
        outcomes = list(pool.map(lambda kv: check(kv[1]["url"], kv[0] in news_keys), jobs))
    verdict = {}
    for (k, it), (status, pub) in zip(jobs, outcomes):
        verdict[id(it)] = (status, pub)
    stats = {"checked": len(jobs), "dead": 0, "old": 0}
    for k, r in results.items():
        if not r.get("ok"):
            continue
        kept = []
        for it in r["items"]:
            status, pub = verdict.get(id(it), (None, None))
            if status in (404, 410):
                stats["dead"] += 1
                continue
            if pub is None and it.get("published"):
                pub = _parse_time(it["published"])
            if k in news_keys and pub:
                if (now - pub).total_seconds() > MAX_NEWS_AGE_H * 3600:
                    stats["old"] += 1
                    continue
                it["meta"] = f"{age_label(pub, now)} · {it.get('meta', '')}".strip(" ·")
            kept.append(it)
        if k in news_keys:
            kept = kept[:NEWS_LIMIT.get(k, DEFAULT_NEWS_LIMIT)]
        r["items"] = kept
        if not kept:
            r["ok"] = False
            r["reason"] = ("no stories from the last 24 hours this cycle" if k in news_keys
                           else "all links were dead this cycle")
    return stats
