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
from services.evidence import canonical_url, source_type, rewrite, FACT_CHECKERS, status_fact
from services import news_api as api, tavily_search


STOP = set("a an the is are was were of for in on at to and or with by from as it has have had this that news latest updates did does do who why which what when where how about please tell me whether খবর".split())
ALIASES = (
    ("bigg boss", "বিগ বস", "big boss", "বিগবস"), ("bangla", "বাংলা", "bengali"),
    ("kolkata", "কলকাতা", "calcutta", "কলকাতায়", "কলকাতার"),
    ("west bengal", "পশ্চিমবঙ্গ"), ("metro", "মেট্রো"),
    ("schools", "স্কুল", "school"), ("rain", "বৃষ্টি"),
)
LANGUAGE_VARIANTS = (("bangla", "bengali"), ("hindi", "हिन्दी"))

# Synonyms are used to retrieve passages, never to assert that a claim is true.
SYNONYMS = (
    ("forest fire", "wildfire", "wildland fire"), ("truck", "lorry"),
    ("accident", "crash", "collision"), ("protest", "demonstration"),
    ("increase", "rise", "growth"), ("decrease", "decline", "fall"),
    ("acquisition", "purchase"), ("ban", "prohibition"), ("delay", "postponement"),
)


def fold(s):
    return unicodedata.normalize("NFC", s.casefold())


PATTERNS = [(re.compile(r"(?<!\w)(?:" + "|".join(
    re.escape(fold(x)) for x in sorted(group, key=len, reverse=True)) + r")(?!\w)"), group)
    for group in ALIASES]
EQUIVALENTS = [(re.compile(r"\b(?:" + "|".join(map(re.escape, forms)) + r")s?\b", re.I), forms)
               for forms in SYNONYMS]


def concepts(text):
    for pattern, forms in EQUIVALENTS:
        text = pattern.sub(forms[0], text)
    return terms(text)


def topic_focus(query):
    """Short keyword requests like 'water quality in London in 2025'."""
    if len(query) > 160 or re.match(r"^(?:how|why|who|what|when|where|which|is|are|did|do|was|were|can|has|will)\b", query, re.I):
        return None
    match = re.fullmatch(r"([\w-]+(?: [\w-]+){0,3}) in ([\w-]+(?: [\w-]+){0,2}?) (?:in )?((?:19|20)\d{2})[.]?", query, re.I)
    if match and concepts(match[1]) and terms(match[2]):
        return match.groups()


def focus_matches(focus, text):
    subject, place, _ = focus
    requested = concepts(subject + " " + place)
    return len(overlap(requested, concepts(text))) == len(requested)


def alternate_query(query):
    """Search the same question using shorter, neutral wording."""
    if len(query) > 500:
        return None
    words = terms(query)
    years = [w for w in words if re.fullmatch(r"(?:19|20)\d\d", w)]
    if len(years) == 1 and len(words) >= 5:
        # Preserve the original search too. In the alternative, look up the
        # subject in its historical context without assuming a proposed actor.
        neutral = re.sub(r"^(?:did|has|does)\s+\S+\s+\S+\s+", "", query, flags=re.I)
        rest = [w for w in terms(neutral) if w not in years]
        if len(rest) >= 2:
            end = int(years[0]) + 1
            return " ".join([years[0], *rest[:10], f"before:{end}-01-01"])
    if len(words) > 8 and re.search(r"\b(?:over|regarding|following|after|concerning)\b", query, re.I):
        keywords = [w for w in words if w not in {"there", "any", "over", "regarding", "following", "after", "concerning"}]
        return " ".join(keywords[:8])
    for pattern, forms in EQUIVALENTS:
        match = pattern.search(query)
        if match:
            synonym = forms[1] if match[0].lower().startswith(forms[0]) else forms[0]
            plural = match[0].endswith("s") or (topic_focus(query) and " " in match[0])
            return pattern.sub(synonym + ("s" if plural else ""), query, count=1)
    return None


def terms(s, language=0):
    s = " ".join(fold(s).split())
    for pattern, aliases in PATTERNS:
        s = pattern.sub(aliases[language], s)
    return list(dict.fromkeys(w for w in re.findall(r"[\w\u0900-\u0963\u0966-\u09ff]+", s) if w not in STOP))


def stem(word):
    if word.isascii() and len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def overlap(query_words, tokens):
    """Loose matching for retrieval only. Never alter quoted or scored text."""
    normalized = {stem(w) for w in tokens}
    hits = {w for w in query_words if stem(w) in normalized}
    for a, b in zip(query_words, query_words[1:]):
        if min(len(a), len(b)) >= 2 and stem(a+b) in normalized:
            hits.update((a,b))
    return hits


def variants(s):
    return list(dict.fromkeys(" ".join(terms(s, i)[:10])[:180] for i in (0, 1)))


def bn(s):
    return bool(re.search(r"[\u0980-\u09ff]", s))


@lru_cache(maxsize=0 if os.getenv("NEWSGUARD_PRODUCTION") == "1" else 96)
def gnews(query, language, bucket, worldwide=False):
    response = requests.get(api.GNEWS_BASE_URL + "/search", timeout=6, allow_redirects=False, params={
        "q": query, "lang": language, "country": None if worldwide else "in", "max": 10,
        "sortby": "publishedAt", "apikey": api.GNEWS_API_KEY})
    if response.status_code == 403:
        raise PermissionError("GNews denied access to this search (403).")
    if response.status_code == 429:
        raise PermissionError("GNews request limit reached (429).")
    response.raise_for_status()
    return response.json()["articles"]


@lru_cache(maxsize=0 if os.getenv("NEWSGUARD_PRODUCTION") == "1" else 8)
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


# Public news indexes provide direct URLs while the web search index catches up.
# Requests carry no search text. Only same-publisher article URLs are accepted.
NEWS_INDEXES = {
    "The Indian Express": "https://indianexpress.com/news-sitemap.xml",
    "The New Indian Express": "https://www.newindianexpress.com/news_sitemap.xml",
    "The Statesman": "https://www.thestatesman.com/googlenews.xml",
    "The Hindu": "https://www.thehindu.com/sitemap/googlenews/all/all.xml",
}


@lru_cache(maxsize=8)
def news_index(publisher, bucket):
    url = NEWS_INDEXES[publisher]
    with requests.get(url, timeout=4, stream=True, allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError("News index unavailable")
        data = response.raw.read(1_500_001, decode_content=True)
    if len(data) > 1_500_000 or b"<!DOCTYPE" in data or b"\x00" in data:
        raise ValueError("Invalid news index")
    root = ElementTree.fromstring(data)
    rows = []
    for entry in root.findall("{*}url")[:1000]:
        link = entry.findtext("{*}loc", "").strip()
        title = entry.findtext(".//{*}title", "").strip()
        if not title or not link.startswith("https://" + urlsplit(url).hostname + "/"):
            continue
        rows.append(dict(url=link, title=title, source={"name": publisher},
                         published=entry.findtext(".//{*}publication_date", "")))
    return rows


def use_recent_index(query):
    return (len(query) <= 500 and not re.search(r"\b(?:19|20)\d{2}\b", query)
            and (len(terms(query)) >= 7 or re.search(r"\b(?:latest|today|yesterday|recent)\b", query, re.I)))


def recent_reports(publisher, bucket, query):
    words = concepts(query)
    return [r for r in news_index(publisher, bucket)
            if len(overlap(words, concepts(r["title"]))) >= min(3, len(words))]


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
    tavily = []
    if checker:
        if use_recent_index(parts[0]):
            jobs.extend((name, recent_reports, (name, bucket, parts[0])) for name in NEWS_INDEXES)
        # Prefer both scripts for one topic; cover distinct claims for a longer input.
        primary_queries, translations = [], []
        for part in parts:
            # Keep question words, date separators and negation for web search.
            primary_queries.append(" ".join(part.split())[:240])
            pair = variants(part)
            fact = status_fact(part)
            translated = (" ".join(fact) if fact else rewrite(part))
            if translated != fold(part).strip(" ।.!?") and re.search(r"[\u0900-\u09ff]", part):
                translations.append(translated[:240])
            if len(pair) > 1:
                translations.append(pair[0] if bn(part) else pair[-1])
        requests_to_make = list(dict.fromkeys(primary_queries + translations))
        if len(requests_to_make) == 1 and re.search(r"\b(release date|launch date|opening date|premiere date)\b|মুক্তির তারিখ", parts[0], re.I):
            requests_to_make.append("official announcement " + queries[0])
        if len(requests_to_make) == 1 and re.search(r"\b(viral|hoax|fake|forwarded|misleading|fact.check)\b|ভাইরাল|वायरल", parts[0], re.I):
            requests_to_make.append("fact check " + queries[0])
        if len(requests_to_make) == 1:
            variant = alternate_query(parts[0])
            if variant and variant != parts[0]:
                requests_to_make.append(variant[:240])
                queries.insert(1, variant[:180])
        tavily, messages = tavily_search.search(requests_to_make)
        notices.update(messages)
        if tavily and len(requests_to_make) > 2:
            notices.add("Tavily searched up to two queries. Other statements were compared against the returned pages.")
        if not tavily:
            notices.add("Using RSS fallback for source discovery.")
    elif api.GNEWS_API_KEY:
        pairs = [variants(part) for part in parts]
        pair = next((v for v in pairs if len(v) == 2), None)
        english = pair[0] if pair else next((q for q in queries if not bn(q)), queries[0])
        bengali = pair[1] if pair else next((q for q in queries if bn(q)), queries[0])
        for q, lang in ((english, "en"), (bengali, "bn")):
            jobs.append(("GNews", gnews, (q, lang, bucket)))
    for q in list(queries):
        for canonical, alias in LANGUAGE_VARIANTS:
            if canonical in q:
                queries.append(q.replace(canonical, alias))
    if checker:
        if re.search(r"\b(viral|hoax|fake|forwarded|misleading|fact.check)\b|ভাইরাল|वायरल", parts[0], re.I):
            queries.insert(1, "fact check " + queries[0])
        if any(q.startswith("fact check ") for q in queries):
            queries.insert(2, "(" + " OR ".join("site:"+site for site in FACT_CHECKERS[:3]) + ") " + queries[0])
        queries.append("site:gov.in " + " ".join(queries[0].split()[:4]))
    for q in list(queries):
        if len(q.split()) > 4 and not q.startswith("site:"):
            queries.append(" ".join(q.split()[:4]))
    def lookup(q):
        return rss(q, max_results=25, for_detector=True)
    if tavily and any(q.startswith("fact check ") for q in queries):
        for q in queries[1:3]:
            jobs.append(("Google News", lookup, (q,)))
    if tavily:
        jobs.insert(0, ("Tavily", lambda: tavily, ()))
    else:
        for q in list(dict.fromkeys(queries))[:14]:
            jobs.append(("Google News", lookup, (q,)))
    items = {}
    completed = False
    with ThreadPoolExecutor(max_workers=5) as pool:
        tasks = [(name, pool.submit(fn, *args)) for name, fn, args in jobs]
        for name, task in tasks:
            try:
                rows = task.result()
                if not isinstance(rows, list):
                    raise ValueError("Invalid news response")
                completed = True
            except PermissionError as exc:
                notices.add(str(exc) if name == "GNews" else name + " access denied.")
                continue
            except Exception:
                if name in NEWS_INDEXES:
                    continue
                notices.add(name + " search was incomplete.")
                continue
            for row in rows:
                a = api.normalize_article(row)
                if a is None:
                    continue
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
                if checker:
                    record["tokens"].update(terms(rewrite(title)))
                if name == "Tavily":
                    record["body_tokens"] = set(terms(" ".join(a["extracted"])[:8000]))
                if name == "Google News":
                    record.update(content="", description="")
                items.setdefault(canonical_url(url) if checker else url.split("#")[0], record)
    if not completed:
        raise OSError(" ".join(sorted(notices)))
    ranked = []
    for part in parts:
        ordered = terms(part)
        if checker:
            ordered = list(dict.fromkeys(ordered + terms(rewrite(part))))
        target = set(ordered)
        focus = topic_focus(part) if checker else None
        requested_years = {w for w in target if re.fullmatch(r"(?:19|20)\d{2}", w)} if checker else set()
        def score(a):
            if focus and not focus_matches(focus, a["title"] + " " + " ".join(a.get("extracted", []))[:8000]):
                    return ()
            headline = target & a["tokens"]
            shared = headline
            if checker:
                headline = overlap(ordered, a["tokens"])
                shared = headline | overlap(ordered, a.get("body_tokens", set()))
            if len(shared) < min(2, len(target)) or not shared:
                return ()
            if not checker and len(target) <= 3 and len(shared) < len(target):
                return ()
            # Prefer the requested edition before allocating publisher reads.
            # Keep undated and conflicting reports available for comparison.
            year_rank = 0
            if requested_years:
                if requested_years & headline:
                    year_rank = 2
                elif requested_years & shared:
                    year_rank = 1
                elif re.search(r"\b(?:19|20)\d{2}\b", a["title"]):
                    year_rank = -1
            return (checker and a["host"] != "news.google.com", year_rank,
                    len(shared), len(headline),
                    source_type(a["host"]) in ("Government domain", "Fact-check publisher"), bn(part) == bn(a["title"]), a["time"])
        scored = [(score(a), a) for a in items.values()]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        ranked.append([a for rank, a in scored if rank])
    # Interleave claims so later sentences get space in the reading budget.
    results = {}
    for i in range(40):
        for group in ranked:
            if i < len(group):
                a = group[i]
                results.setdefault(a["url"] if checker else fold(a["title"]), a)
    rows = list(results.values())
    if checker:
        # Collapse repeated publisher headlines with the same date, preferring more text.
        unique = {}
        for row in rows:
            content = row.get("extracted")
            key = (row["host"].removeprefix("www."), fold(row["title"]), row["date"][:10]) if content else row["url"]
            if key not in unique or len(content or []) > len(unique[key].get("extracted") or []):
                unique[key] = row
        rows = list(unique.values())
    return rows[:40], sorted(notices)
