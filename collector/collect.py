"""Run every source, write a fresh snapshot.

Usage: python collector/collect.py OUTPUT_PATH

Rules (from the spec):
  * A source that blocks or fails is OMITTED this cycle - never filled with
    stale or guessed data. Omissions are listed in the snapshot.
  * Every item links to the item itself (enforced in common.finalize).
  * The whole run is bounded; the workflow kills anything over 20 minutes.
"""
import json
import os
import re
import sys
import time
import datetime as dt
import traceback
from concurrent.futures import ThreadPoolExecutor, wait

sys.path.insert(0, os.path.dirname(__file__))
import sources as S  # noqa: E402
from common import Blocked, Empty  # noqa: E402
from verify import verify  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PER_SOURCE_BUDGET = 60   # seconds; a hung source is dropped, not waited on
RUN_BUDGET = 8 * 60      # seconds for the whole collection


def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


JOBS = {"drudge": ("Drudge Report", S.drudge)}
GN_SITES = {"ap": "apnews.com", "wtimes": "washingtontimes.com"}
for key, label, base, pat, feed in S.NEWS_OUTLETS:
    if key in GN_SITES:
        JOBS[key] = (label, S.make_outlet_gn(base, pat, GN_SITES[key]))
    else:
        JOBS[key] = (label, S.make_outlet(base, pat, feed))
for key, label, site in S.GN_ONLY:
    JOBS[key] = (label, S.make_gn_only(site))
JOBS.update({
    # trends & social
    "google_trends": ("Google Trends — trending now", S.google_trends),
    "x": ("X (Twitter) trends — US", S.x_trends),
    "bluesky": ("Bluesky trending", S.bluesky),
    "tiktok": ("TikTok trending sounds — US", S.tiktok_sounds),
    "polymarket": ("Prediction markets — most traded, 24h", S.polymarket),
    # watching
    "nielsen_streaming": ("Streaming Top 10 — all platforms (Nielsen)", S.nielsen_streaming),
    "streaming": ("Netflix Top 10 — US this week", S.streaming_top10),
    "nielsen_tv": ("TV Top 10 — broadcast & cable (Nielsen)", S.nielsen_linear),
    "box_office": ("Weekend box office", S.box_office_weekend),
    "rt": ("Most popular movies — Rotten Tomatoes", S.rotten_tomatoes),
    "itunes": ("Top movie purchases & rentals — iTunes", S.itunes_movies),
    "youtube": ("YouTube — most viewed today", S.youtube_trending),
    "twitch": ("Twitch — most watched streamers", S.twitch_metrics),
    # reading, listening, playing
    "books": ("Best-selling nonfiction — hardcover (Circana BookScan via PW)", S.books),
    "billboard": ("Billboard Hot 100", S.billboard_hot100),
    "music": ("Spotify US — daily top songs", S.music),
    "podcasts": ("Podcast charts — Spotify & Apple", S.podcasts),
    "games": ("Video games Top 10 — console & PC", S.nielsen_games),
    "wikipedia": ("Wikipedia — most read", S.wikipedia),
    # touchstones
    "t_movie": ("#1 movie", S.touch_movie),
    "t_book": ("#1 nonfiction book", S.touch_book),
    "t_streaming": ("#1 streaming show", S.touch_streaming),
    "t_tv": ("#1 on TV", S.touch_broadcast),
    "t_song": ("#1 song", S.touch_song_billboard),
    "t_game": ("#1 video game", S.touch_game_nielsen),
    "t_podcast": ("#1 podcast", S.touch_podcast),
})
# Reddit closed self-service API keys in Nov 2025; runs only if approved keys exist.
if os.environ.get("REDDIT_CLIENT_ID") and os.environ.get("REDDIT_CLIENT_SECRET"):
    JOBS["reddit"] = ("Reddit — top posts this hour", S.reddit)

NEWS_GROUPS = [
    ("NY Post, Drudge, tabloids & biggest audiences", ["nypost", "drudge", "dailymail", "yahoo", "mediaite", "people", "tmz"]),
    ("TV & radio networks", ["fox", "cnn", "nbc", "abc", "cbs", "newsnation", "npr", "cnbc", "foxbiz"]),
    ("Wires & national papers", ["ap", "reuters", "nyt", "wapo", "wsj", "bloomberg", "usatoday", "lat",
                                 "guardian", "bbc"]),
    ("Politics", ["politico", "axios", "semafor", "thehill", "huffpost", "wtimes", "redstate", "breitbart",
                  "dailywire", "newsmax"]),
]
NEWS_ORDER = [k for _, ks in NEWS_GROUPS for k in ks]
NEWS_GROUP_OF = {k: g for g, ks in NEWS_GROUPS for k in ks}
TREND_ORDER = ["google_trends", "x", "x_news", "bluesky", "reddit", "tiktok", "polymarket"]
WATCH_ORDER = ["nielsen_streaming", "streaming", "nielsen_tv", "box_office", "rt", "itunes",
               "youtube", "twitch"]
READ_ORDER = ["books", "billboard", "music", "podcasts", "games", "wikipedia"]
TOUCH_ORDER = ["t_movie", "t_book", "t_streaming", "t_tv", "t_song", "t_game", "t_podcast", "t_cable"]


def run_one(key):
    label, fn = JOBS[key]
    t0 = time.time()
    try:
        items = fn()
        return key, {"label": label, "items": items, "ok": True,
                     "secs": round(time.time() - t0, 1)}
    except Blocked as e:
        reason = f"blocked automated check ({e})"
    except Empty as e:
        reason = f"nothing usable on the page ({e})"
    except Exception as e:  # layout changed, network error, etc.
        if "Timeout" in type(e).__name__:
            reason = "did not respond in time (treated as blocked)"
            return key, {"label": label, "items": [], "ok": False, "reason": reason,
                         "secs": round(time.time() - t0, 1)}
        reason = f"error: {type(e).__name__}: {str(e)[:120]}"
        traceback.print_exc()
    return key, {"label": label, "items": [], "ok": False, "reason": reason,
                 "secs": round(time.time() - t0, 1)}


STOP = {"death", "dies", "dead", "died", "news", "today", "live", "game", "score", "scores",
        "vs", "update", "updates", "stats", "the", "and", "new", "latest", "net", "worth",
        "age", "wife", "husband", "time", "tonight", "top", "best", "more", "first", "last", "big",
        "day", "week", "year", "video", "videos", "photos", "breaking", "report", "reports", "says",
        "people", "man", "woman", "show", "game", "games", "free", "deal", "deals", "sale", "near",
        "how", "why", "what", "who", "when", "where", "today's", "rip", "goat", "trending", "viral",
        "january", "february", "march", "april", "may", "june", "july", "august", "september",
        "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday",
        "saturday", "sunday", "morning", "night", "weekend", "holiday", "holidays", "season"}


def _sig(term):
    return {w for w in re.findall(r"[a-z0-9']+", term.lower()) if len(w) > 2 and w not in STOP}


def _mentions(text, words):
    return bool(words) and all(re.search(rf"\b{re.escape(w)}\b", text) for w in words)


SUMMARY_PREF = ["ap", "reuters", "nyt", "bbc", "npr", "abc", "cbs", "nbc", "wsj", "bloomberg", "wapo",
                "usatoday", "cnn", "fox", "lat", "politico", "axios", "thehill", "semafor", "newsnation",
                "cnbc", "foxbiz", "yahoo", "nypost", "dailymail", "people", "tmz"]
NOT_SUMMARY = re.compile(r"^(why|how|what|who|when|where|watch|live|analysis|opinion|inside|here's|read)\b|"
                         r"\?$|live updates|full (opening )?statement", re.I)


UBIQ = {"trump", "biden", "senate", "house", "congress", "democrats", "republicans", "white house",
        "america", "american", "americans", "new york", "washington", "china", "gop", "fbi", "nfl", "us",
        "president", "supreme court", "california", "texas", "florida", "israel", "russia", "ukraine",
        "iran", "europe", "democrat", "republican", "dems", "news", "live", "watch", "video", "report",
        "christmas", "thanksgiving", "december", "november", "monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday", "sunday"}
LEAD_WORDS = {"the", "a", "an", "in", "on", "at", "for", "why", "how", "what", "who", "when", "where",
              "after", "as", "with", "from", "this", "these", "here", "inside", "new", "watch", "live",
              "breaking", "exclusive", "opinion", "analysis", "report", "and", "but", "his", "her",
              "their", "our", "my", "is", "are", "was", "will", "to", "of", "by", "former", "ex"}


def _cap_phrases(title):
    """Capitalized names in a sentence-case headline (Title Case and ALL CAPS
    headlines are skipped: every word is capitalized there)."""
    toks = re.findall(r"[A-Za-z][A-Za-z'’.\-]*", title)
    if len(toks) < 4:
        return set()
    caps = [w for w in toks if w[0].isupper()]
    if title.isupper() or len(caps) / len(toks) > 0.6:
        return set()
    out, run = set(), []
    for i, w in enumerate(toks + ["x"]):
        cap = w[0].isupper() and not (i == 0 and w.lower() in LEAD_WORDS) and w.lower() not in LEAD_WORDS
        if cap:
            run.append(re.sub(r"[’']s$", "", w).strip(".’'"))
        else:
            if run:
                for n in (3, 2, 1):
                    for j in range(len(run) - n + 1):
                        ph = " ".join(run[j:j + n])
                        if len(ph) >= 4:
                            out.add(ph)
            run = []
    return out


def best_headline(results, words, exclude_url=None):
    """The clearest straight-news headline about a topic: from a wire or major
    outlet, declarative (not a question or analysis), a sensible length."""
    for k in SUMMARY_PREF:
        for it in results.get(k, {}).get("items", []):
            tt = it["title"]
            if (it["url"] != exclude_url and 35 <= len(tt) <= 150 and not NOT_SUMMARY.search(tt)
                    and _mentions(tt.lower(), words)):
                return {"title": tt, "url": it["url"], "source": results[k]["label"]}
    return None


def everywhere(results, min_hits=3, single_min=4, multi_min=3, use_trends=True):
    """Stories trending on several independent sources right now, one card
    per story: names that point at the same articles (e.g. "Schumer" and
    "Van Hollen") are merged into a single card."""
    terms = {}
    for k in (("google_trends", "x", "bluesky") if use_trends else ()):
        for it in results.get(k, {}).get("items", [])[:15]:
            t = it["title"].lstrip("#")
            t = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t)  # #GivingTuesday -> Giving Tuesday
            if len(t) >= 4:
                terms.setdefault(t.lower(), (t, it))
    # second way to find top stories: names that several newsrooms put in
    # their headlines at once (e.g. "Jensen Huang", "Eisenkot")
    from urllib.parse import quote_plus
    phrase_outlets, display = {}, {}
    for k in NEWS_ORDER:
        for it in results.get(k, {}).get("items", []):
            for ph in _cap_phrases(it["title"]):
                phrase_outlets.setdefault(ph.lower(), set()).add(k)
                display.setdefault(ph.lower(), ph)
    for low, outs in phrase_outlets.items():
        single = " " not in low
        if low in UBIQ or len(outs) < (single_min if single else multi_min) or low in terms:
            continue
        ph = display[low]
        terms[low] = (ph, {"url": f"https://news.google.com/search?q={quote_plus(ph)}&hl=en-US&gl=US&ceid=US:en"})
    pool = [(k, it) for k, r in results.items() for it in r.get("items", [])]
    found = []
    for low, (term, origin) in terms.items():
        words = _sig(low)
        if not words:
            continue
        hits, all_urls, all_titles = {}, set(), []
        for k, it in pool:
            text = it["title"].lower()  # headlines only: chart labels like "Spotify US #1" don't count
            if _mentions(text, words):
                hits.setdefault("x" if k == "x_news" else k, it)
                all_urls.add(it["url"])
                all_titles.append(it["title"].lower())
        news_hits = sum(1 for k in hits if k in NEWS_GROUP_OF)
        if len(hits) >= min_hits and news_hits >= (1 if use_trends else 2):  # must have a real news story
            found.append({"term": term, "url": origin["url"], "words": words, "hits": hits, "also": [],
                          "urls": all_urls, "titles": all_titles})
    found.sort(key=lambda f: -len(f["hits"]))

    SEARCHY = re.compile(r"(trends\.google|x\.com/search|bsky\.app/search|news\.google\.com/search)")

    def article_urls(f):
        return {u for u in f["urls"] if not SEARCHY.search(u)}

    def key_words(f):
        # a story's name, or just its distinctive last word ("Buffett", "Huang")
        ws = sorted(f["words"], key=len)
        last = re.findall(r"[a-z0-9']+", f["term"].lower())
        last = [w for w in last if w in f["words"]]
        return [f["words"]] + ([{last[-1]}] if last and len(last[-1]) >= 5 else [])

    def mentions_story(title, f):
        return any(_mentions(title, kw) for kw in key_words(f))

    def same_story(a, b):
        if a["words"] & b["words"] and len(a["words"] & b["words"]) >= min(2, len(b["words"])):
            return True
        if article_urls(a) & article_urls(b):
            return True
        for x, y in ((a, b), (b, a)):
            titles = [tt for tt in y["titles"] if len(tt.split()) > 2]
            if titles and sum(mentions_story(tt, x) for tt in titles) / len(titles) >= 0.5:
                return True
        return False

    stories = []
    for f in found:
        home = next((s for s in stories if same_story(s, f)), None)
        if home is None:
            stories.append(f)
            continue
        ht, ft = home["term"].lower(), f["term"].lower()
        if ht in ft and len(f["words"]) > len(home["words"]) and len(f["words"]) <= 3:
            home["term"] = f["term"]          # prefer the fuller name: "Jensen Huang" over "Huang"
        elif ft not in ht and ht not in ft and not any(ft in a.lower() or a.lower() in ft for a in home["also"]):
            home["also"].append(f["term"])    # a genuinely different name for the same story
        for k, it in f["hits"].items():
            home["hits"].setdefault(k, it)
        home.setdefault("score_titles", list(home["titles"])).extend(f["titles"])  # naming only

    # title each card with the name the headlines actually use most
    for s in stories:
        names = [s["term"]] + s["also"]
        if len(names) > 1:
            pool_titles = set(s.get("score_titles", s["titles"])) | {it["title"].lower() for it in s["hits"].values()}

            def score(nm):
                w = _sig(nm)
                toks = [x for x in re.findall(r"[a-z0-9']+", nm.lower()) if x in w]
                keys = [w] + ([{toks[-1]}] if toks and len(toks[-1]) >= 5 else [])
                return (sum(any(_mentions(tt, k) for k in keys) for tt in pool_titles), len(w))
            best = max(names, key=score)
            if best != s["term"]:
                s["also"] = [n for n in names if n != best]
                s["term"], s["words"] = best, _sig(best)
    out = []
    for s in stories[:3]:
        out.append({"term": s["term"], "sources": len(s["hits"]), "url": s["url"],
                    "also": s["also"][:3],
                    "summary": best_headline(results, s["words"]) or next(
                        ({"title": it["title"], "url": it["url"], "source": results[k]["label"]}
                         for k, it in s["hits"].items() if k in NEWS_GROUP_OF and len(it["title"]) >= 30), None),
                    "hits": [{"source": results[k]["label"], "title": it["title"], "url": it["url"]}
                             for k, it in list(s["hits"].items())[:6]]})
    return out


def top_stories(results):
    cards = everywhere(results)
    if len(cards) < 3:
        extra = everywhere(results, min_hits=2, single_min=99, multi_min=2, use_trends=False)
        for e in extra:
            ew = _sig(e["term"])
            urls = {h["url"] for h in e["hits"]}
            if any(ew & _sig(c["term"]) or urls & {h["url"] for h in c["hits"]} or
                   any(ew & _sig(a) for a in c.get("also", [])) for c in cards):
                continue
            cards.append(e)
            if len(cards) >= 3:
                break
    return cards[:3]


def main(out_path):
    started = now_iso()
    t0 = time.time()
    results = {}
    with ThreadPoolExecutor(max_workers=16) as pool:
        futs = {pool.submit(run_one, k): k for k in JOBS}
        done, pending = wait(futs, timeout=RUN_BUDGET)
        for f in done:
            k, r = f.result()
            results[k] = r
        for f in pending:
            k = futs[f]
            results[k] = {"label": JOBS[k][0], "items": [], "ok": False,
                          "reason": "timed out this cycle"}
    # open every link: drop dead ones and news stories older than 24 hours
    vstats = verify(results, set(NEWS_ORDER))
    print(f"Link check: {vstats['checked']} links opened, {vstats['dead']} dead dropped, "
          f"{vstats['old']} old stories dropped")
    # give bare X trend names context: the clearest matching news headline
    okres = {k: r for k, r in results.items() if r.get("ok")}
    for it in results.get("x", {}).get("items", []):
        words = _sig(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", it["title"].lstrip("#")))
        h = best_headline(okres, words) if words else None
        if h:
            it["related"] = {"title": f"{h['title']} ({h['source']})", "url": h["url"]}
    # derived: news-related X items, labelled as coming from the general list
    if results.get("x", {}).get("ok"):
        xn = S.x_news_from(results["x"]["items"])
        results["x_news"] = {"label": "X — news-related (from the general US list)",
                             "items": xn, "ok": bool(xn),
                             **({} if xn else {"reason": "no news-related items in the list"})}
    # manual entries (e.g. #1 cable news show) maintained in data/manual.json
    manual = {}
    try:
        manual = json.load(open(os.path.join(ROOT, "data", "manual.json")))
    except Exception:
        pass
    cable = manual.get("cable_news_no1")
    if cable and cable.get("title") and cable.get("url"):
        results["t_cable"] = {"label": "#1 cable news show", "ok": True,
                              "items": [{"title": cable["title"], "url": cable["url"],
                                         "meta": cable.get("meta", "")}],
                              "manual": True, "as_of": cable.get("as_of")}
    notes = manual.get("notes", {})
    for k, note in notes.items():
        if k in results:
            results[k]["note"] = note

    def section(order):
        return [dict(key=k, **results[k]) for k in order if k in results]

    omitted = [{"source": r["label"], "reason": r.get("reason", "")}
               for k, r in results.items() if not r.get("ok")]
    snap = {
        "version": 1,
        "started_at": started,
        "finished_at": now_iso(),
        "duration_s": round(time.time() - t0, 1),
        "everywhere": top_stories({k: r for k, r in results.items() if r.get("ok")}),
        "news": [dict(b, group=NEWS_GROUP_OF.get(b["key"], "")) for b in section(NEWS_ORDER)],
        "trends": section(TREND_ORDER),
        "watching": section(WATCH_ORDER),
        "reading": section(READ_ORDER),
        "touchstones": section(TOUCH_ORDER),
        "omitted": omitted,
        "run": {"status": "ok", "links_checked": vstats["checked"], "dead_dropped": vstats["dead"],
                "old_dropped": vstats["old"]},
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    ok = sum(1 for r in results.values() if r.get("ok"))
    print(f"Snapshot written: {ok}/{len(results)} sources OK in {snap['duration_s']}s")
    for o in omitted:
        print(f"  OMITTED {o['source']}: {o['reason']}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "site", "snapshot.json"))
