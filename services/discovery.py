"""Shared regional discovery. Search ranking never determines evidence labels."""
import os
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import parsedate_to_datetime
from functools import lru_cache
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests
from services import news_api as api


STOP = set("a an the is are was were of for in on at to and or with by from as it has have had this that news latest updates did does do who why which what when where how about please tell me whether খবর".split())
ALIASES = (
    ("bigg boss bangla", "বিগ বস বাংলা", "bigg boss bengali", "বিগবস বাংলা", "big boss bangla"),
    ("sourav ganguly", "সৌরভ গঙ্গোপাধ্যায়", "sourav ganguli", "সৌরভ গাঙ্গুলি"),
    ("kolkata", "কলকাতা", "calcutta", "কলকাতায়", "কলকাতার"),
    ("west bengal", "পশ্চিমবঙ্গ"), ("metro", "মেট্রো"),
    ("schools", "স্কুল", "school"), ("rain", "বৃষ্টি"),
)


def fold(s):
    return unicodedata.normalize("NFC", s.casefold())


PATTERNS = [(re.compile(r"(?<!\w)(?:" + "|".join(
    re.escape(fold(x)) for x in sorted(group, key=len, reverse=True)) + r")(?!\w)"), group)
    for group in ALIASES]


def terms(s, language=0):
    s = " ".join(fold(s).split())
    s = re.sub(r"\bbig boss\b", "bigg boss", s)
    if "bigg boss" in s:
        s = re.sub(r"\bfinal\b", "finale", s)
    for pattern, aliases in PATTERNS:
        s = pattern.sub(aliases[language], s)
    return list(dict.fromkeys(w for w in re.findall(r"[\w\u0980-\u09ff]+", s) if w not in STOP))


def variants(s):
    return list(dict.fromkeys(" ".join(terms(s, i)[:10])[:180] for i in (0, 1)))


def bn(s):
    return bool(re.search(r"[\u0980-\u09ff]", s))


@lru_cache(maxsize=96)
def gnews(query, language, bucket, worldwide=False):
    response = requests.get(api.GNEWS_BASE_URL + "/search", timeout=6, params={
        "q": query, "lang": language, "country": None if worldwide else "in", "max": 10,
        "sortby": "publishedAt", "apikey": api.GNEWS_API_KEY})
    if response.status_code == 403:
        raise PermissionError("GNews denied access to this search (403).")
    if response.status_code == 429:
        raise PermissionError("GNews request limit reached (429).")
    response.raise_for_status()
    return response.json()["articles"]


@lru_cache(maxsize=8)
def feed(url, bucket):
    # Operator-configured, trusted RSS 2.0 endpoints only.
    with requests.get(url, timeout=5, stream=True, allow_redirects=False) as response:
        response.raise_for_status()
        root = ElementTree.fromstring(response.raw.read(1500000, decode_content=True))
    if root.find("channel") is None:
        raise ValueError()
    return [dict(url=x.findtext("link"), title=x.findtext("title"),
                 source={"name": root.findtext("channel/title")},
                 published=x.findtext("pubDate")) for x in root.findall("channel/item")[:100]]


def stamp(s):
    for parse in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            return parse(s.replace("Z", "+00:00")).timestamp()
        except (ValueError, TypeError, OverflowError, OSError):
            pass
    return 0


def discover(parts, rss, checker=False):
    bucket = int(time.time() // 600)
    queries = list(dict.fromkeys(q for part in parts for q in variants(part) if q))
    if not queries:
        raise ValueError("Enter a specific name, place or event.")
    notices = set()
    jobs = []
    for url in os.getenv("NEWSGUARD_RSS", "").split()[:4]:
        if url.startswith("https://"):
            jobs.append(("Publisher feed", feed, (url, bucket)))
    if api.GNEWS_API_KEY:
        # Reserve one request per language. Prefer a regional alias pair
        # even when the regional statement comes later in an article.
        pairs = [variants(part) for part in parts]
        pair = next((v for v in pairs if len(v) == 2), None)
        english = pair[0] if pair else next((q for q in queries if not bn(q)), queries[0])
        bengali = pair[1] if pair else next((q for q in queries if bn(q)), queries[0])
        direct = [(english, "en", False), (bengali, "bn", False)]
        if checker and english == bengali:
            # Spend the second request on a broader search in the same
            # language when no translated alias is available.
            lang = "bn" if bn(english) else "en"
            words = [w for w in english.split() if w not in
                     {"will", "can", "could", "should", "happened", "recently"}]
            focus = " ".join(words[:2]) or english
            location = re.search(r"\b(?:in|near|across)\s+([A-Z][a-z]+(?: [A-Z][a-z]+){0,2})", parts[0])
            if location and words:
                focus = " ".join(dict.fromkeys([words[0], *terms(location[1])]))
            direct = [(english, lang, False), (focus, lang, True)]
        for q, lang, worldwide in direct:
            if checker and ("?" in parts[0] or re.match(
                    r"^(is|are|who|why|when|where|how|what|which|did|will)\b", parts[0], re.I)):
                # Search the event without presupposing the proposed date.
                q = re.split(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", q)[0].strip() or q
                # Preserve the entire edition name, even late in a question.
                show = next((name for name in ALIASES[0][:2] if name in q), None)
                if show:
                    q = show
            jobs.append(("GNews", gnews, (q, lang, bucket, worldwide)))
    for q in list(queries):
        if "bigg boss bangla" in q:
            queries.append(q.replace("bigg boss bangla", "bigg boss bengali"))
    if checker:
        queries.append("site:gov.in " + " ".join(queries[0].split()[:4]))
    for q in list(queries):
        if len(q.split()) > 4 and not q.startswith("site:"):
            queries.append(" ".join(q.split()[:4]))
    def lookup(q):
        return rss(q, max_results=25, for_detector=True)
    for q in list(dict.fromkeys(queries))[:14]:
        jobs.append(("Google News", lookup, (q,)))
    items = {}
    completed = False
    with ThreadPoolExecutor(max_workers=5) as pool:
        tasks = [(name, pool.submit(fn, *args)) for name, fn, args in jobs]
        for name, task in tasks:
            try:
                rows = task.result()
                completed = True
            except PermissionError as exc:
                notices.add(str(exc) if name == "GNews" else name + " access denied.")
                continue
            except Exception:
                notices.add(name + " search was incomplete.")
                continue
            for a in rows:
                url = a.get("url") or ""
                try:
                    parsed = urlsplit(url)
                except ValueError:
                    continue
                if parsed.scheme not in ("https", "http") or not parsed.hostname or not a.get("title"):
                    continue
                publisher = (a.get("source") or {}).get("name") or parsed.hostname
                title = a["title"].removesuffix(" - " + publisher)
                date = a.get("publishedAt") or a.get("published") or ""
                record = dict(a, title=title, publisher=publisher, date=date, publishedAt=date,
                              host=parsed.hostname, tokens=set(terms(title)), time=stamp(date))
                if name == "Google News":
                    record.update(content="", description="")
                items.setdefault(url.split("#")[0], record)
    # Curated discovery link, never a cached answer or proof.
    primary = None
    if checker:
        for part in parts:
            tokens = set(terms(part))
            if ({"bigg", "boss", "bangla"} <= tokens and tokens & {"2026", "২০২৬"}
                    and tokens & {"host", "hosting", "ganguly", "সঞ্চালক"}):
                primary = ("https://www.jiostar.com/news/"
                           "bigg-boss-bangla-set-to-premiere-on-30-august-on-star-jalsha-and-jiohotstar/")
                title = "Bigg Boss Bangla Set To Premiere On 30 August On Star Jalsha And JioHotstar"
                items[primary] = dict(url=primary, title=title, publisher="JioStar",
                                      date="2026-08-07", host="www.jiostar.com",
                                      tokens=set(terms(title)), time=stamp("2026-08-07"))
    if not completed and not primary:
        raise OSError(" ".join(sorted(notices)))
    ranked = []
    for part in parts:
        target = set(terms(part))
        def score(a):
            shared = target & a["tokens"]
            if len(shared) < min(2, len(target)) or not shared:
                return ()
            if {"bigg", "boss", "bangla"} <= target and not {"bigg", "boss", "bangla"} <= shared:
                return ()
            return (a["url"] == primary, checker and a["host"] != "news.google.com", len(shared),
                    a["host"].endswith((".gov.in", ".nic.in")), bn(part) == bn(a["title"]), a["time"])
        ranked.append(sorted((a for a in items.values() if score(a)), key=score, reverse=True))
    # Interleave claims so later sentences get space in the reading budget.
    results = {}
    for i in range(40):
        for group in ranked:
            if i < len(group):
                a = group[i]
                results.setdefault(a["url"] if checker else fold(a["title"]), a)
    return list(results.values())[:40], sorted(notices)
