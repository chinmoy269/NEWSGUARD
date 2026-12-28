"""Passage-based, rule-driven comparison. Discovery scores never count as evidence."""
import re
import json
import time
from concurrent.futures import ThreadPoolExecutor
import os
from functools import lru_cache
from urllib.parse import urlsplit

from services.evidence import annotate, compare, RISK, status_fact
from services.cache import pages
from services.tavily_search import budget_snapshot
from services.retrieval import retrieve
from services.story_summary import years
from services.article_reader import ArticleUnavailable, read_article_page
from services.story_summary import BREAK, QUESTION, summarize, excerpts, resolve_time
from services.answers import age_subject, age_answer, profile_birth, verification_request, verdict
from services.discovery import discover, fold, terms
from services.news_api import search_google_news_rss


class SearchUnavailable(Exception):
    pass


VERB = re.compile(r"\b(is|are|was|were|will|has|have|had|did|does|can|won|went|began|starts?|opens?|closes?|wins?|reports?|says?|announces?|launches|returns?|airs?|resumes?|bans?|[a-z]{3,}ed)\b|হবে|হয়েছে|হয়েছে|থাকবে|করেছে|করল|হলো|হল|আছে|নেই|হচ্ছে|জিতেছে|ফিরছে|চলবে|আসছে|বন্ধ|শুরু", re.I)
RELATIVE = re.compile(r"\b(today|tomorrow|yesterday|tonight|this|next|last|he|she|they|it)\b|আজ|আগামীকাল|গতকাল", re.I)
CAUTION = re.compile(r'\b(false|hoax|rumou?r|fake|debunked|unconfirmed|satire|alleged|misleading|fabricated)\b|মিথ্যা|ভুয়া|গুজব|[“”"?]', re.I)


def sentences(s):
    return [p.strip() for p in BREAK.split(s) if p.strip()]


def key(s):
    s = " ".join(fold(s).rstrip(".!।").split()).replace("’", "'")
    s = re.sub(r"\bwon't\b", "will not", s)
    s = re.sub(r"\b(is|are|was|were|has|have|had|did|does)n't\b", r"\1 not", s)
    s = s.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    s = re.sub(r"\b0([1-9])(?=\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b)", r"\1", s)
    return s


def statement(s):
    return (len(s.split()) >= 3 and not QUESTION.search(s)
            and not re.match(r"^(whether|please)\b", s, re.I)
            and (VERB.search(key(s)) or status_fact(s) or re.search(r"(?:है|हैं|था|थी|होगा|होंगे)[।.]?$", s)))


def article_prefix(text, limit=20000):
    """Prefer a nearby sentence boundary without dropping a long paragraph."""
    if len(text) <= limit or text[limit].isspace():
        return text[:limit].rstrip()
    prefix = text[:limit]
    start = max(0, limit - 500)
    for pattern in (r"(?<=[.!?])\s+|\n|।", r"\s+"):
        boundaries = list(re.compile(pattern).finditer(prefix, start))
        if boundaries:
            return prefix[:boundaries[-1].end()].rstrip()
    return prefix


def paragraphs(page):
    root = page.select_one('[itemprop="articleBody"]') or page.find("article") or page.find("main")
    if not root or not root.find("p"):
        for script in page.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.string or "")
            except (ValueError, RecursionError):
                continue
            nodes = data if isinstance(data, list) else [data]
            for node in nodes[:50]:
                if not isinstance(node, dict):
                    continue
                graph = node.get("@graph")
                for entry in [node] + (graph[:50] if isinstance(graph, list) else []):
                    if isinstance(entry, dict) and isinstance(entry.get("articleBody"), str):
                        return entry["articleBody"].splitlines()
        root = page.select_one(".entry-content, .post-content, .elementor-widget-theme-post-content, .article-body, .story-body, .article-content, .story-content, #articleBody, [data-component=article-body]")
        if not root:
            return []
    for el in root.select("nav,aside,footer,header,form,script,style,blockquote,figure,[hidden]"):
        el.decompose()
    return list(dict.fromkeys(p.get_text(" ", strip=True) for p in root.select("p") if p.get_text(strip=True)))


@lru_cache(maxsize=0 if os.getenv("NEWSGUARD_PRODUCTION") == "1" else 48)
def read(url, bucket):
    cached = pages(url, bucket)
    if cached:
        return cached
    page = read_article_page(url)
    body = profile_birth(page) + paragraphs(page)
    pages(url, bucket, body[:100])
    return body[:100]


def opposite(s):
    if re.search(r"\b(and|or|if|because|that|only|necessarily|always)\b|[,;:]", s):
        return None
    aux = list(re.finditer(r"\b(is|are|was|were|will|did|does|has|have|had) (not )?", s))
    if len(aux) == 1:
        a = aux[0]
        return s[:a.start()] + a[1] + (" " if a[2] else " not ") + s[a.end():]
    if re.search(r"(হবে|থাকবে|চলবে|করবে)( না)?$", s):
        return s[:-3] if s.endswith(" না") else s + " না"
    return None


def evidence(claim, title, body):
    target = key(claim)
    if RISK.search(target) or RELATIVE.search(target) or len(target) > 500:
        return {}
    inverse = opposite(target)
    found = {}
    body = [line for paragraph in body for line in sentences(paragraph)]
    for i, paragraph in enumerate(body):
        context = title + " " + " ".join(body[max(0, i-1):i+2])
        cautious = CAUTION.search(context) or re.search(
            r"\b(?:denied|incorrect|not true|a myth|fictional|retracted|disputed)\b", context, re.I)
        if key(paragraph) == target and i+1 < len(body) and re.fullmatch(
                r"(?:this|that|the claim|this claim|that claim) (?:is|was) (?:false|incorrect|not true|a myth)",
                key(body[i+1])):
            found["Contradicted"] = paragraph + " " + body[i+1]
            continue
        for line in sentences(paragraph):
            value = key(line)
            if value in (f"the claim that {target} is false", f"false claim: {target}",
                         f"the claim that {target} is misleading", f"misleading claim: {target}",
                         f"{target} এই দাবি মিথ্যা"):
                found["Contradicted"] = line
            elif not cautious and not RISK.search(line) and not re.search(r"\b(?:rumour|unverified|satire)\b|अफवाह|ভুয়ো", title, re.I):
                if value == target:
                    found["Supported"] = line
                elif value == inverse:
                    found["Contradicted"] = line
                elif label := compare(target, value):
                    found[label] = line
    return found


def check_news(value, progress=None, *, allow_ai=True):
    if not isinstance(value, str) or not value.strip() or len(value) > 20000:
        raise ValueError("Enter a headline, keywords, article link or up to 20,000 characters of text.")
    value = value.strip()
    requested = verification_request(value)
    if requested:
        value = requested
    person = age_subject(value)
    original = ""
    notes = []
    headline_check = None
    if re.fullmatch(r"(?:https?://|www\.)\S+", value, re.I):
        url = "https://" + value if value.lower().startswith("www.") else value
        original = (urlsplit(url).hostname or "").removeprefix("www.")
        try:
            page = read_article_page(url)
        except ArticleUnavailable as exc:
            raise SearchUnavailable(str(exc)) from exc
        meta = page.select_one('meta[property="og:title"][content]')
        title = (meta["content"].strip() if meta else "")
        for heading in (page.find("h1"), page.title):
            if heading and heading.get_text(strip=True):
                title = heading.get_text(" ", strip=True)
                break
        body = paragraphs(page)
        if body and title:
            overlaps = set(terms(title)) & set(terms(" ".join(body)[:30000]))
            match = evidence(title, "", body[:100]) if statement(title) else {}
            headline_check = ("Body contains opposing wording" if "Contradicted" in match else
                              "Body repeats the headline claim" if "Supported" in match else
                              "Limited shared wording. Review the headline against the article." if
                              len(overlaps) < len(set(terms(title))) * .4 else "Related wording in article body")
        value = "\n".join([title, *body])
        if not body:
            notes.append("Only the submitted headline was readable.")
        if len(value) > 20000:
            notes.append("This article exceeds 20,000 characters. Only the opening portion was checked.")
            value = article_prefix(value)
    topic = value
    if not original and len(topic) <= 500:
        topic = resolve_time(topic)
    parts = list(dict.fromkeys(p for p in sentences(value) if terms(p)))
    if not parts:
        raise ValueError("Enter a specific name, place or event.")
    # Only split conjunctions when each side is a complete, checkable statement.
    expanded = []
    for part in parts:
        clauses = re.split(r",?\s+(?:and|but)\s+", part, flags=re.I)
        expanded.extend(clauses if not QUESTION.search(part) and all(statement(c) for c in clauses) else [part])
    parts = expanded
    # Simple yes/no incident checks have a proposition that can be compared directly.
    yes_no = re.fullmatch(r"(Is|Are|Was|Were) (.+?) (open|closed|cancelled|postponed|approved|rejected)\??", value, re.I)
    if yes_no and value.endswith("?") and not original and not requested:
        parts = [f"{yes_no[2]} {yes_no[1].lower()} {yes_no[3]}"]
    statements = [p for p in parts if statement(p) or (requested and not original)]
    if (not original and not requested and len(parts) > 1 and QUESTION.search(parts[-1])
            and not any(QUESTION.search(p) for p in parts[:-1]) and len(topic) <= 500):
        # Keep the setup with the final question. Do not score the setup as a
        # claim or discard the question merely because it followed a sentence.
        parts, statements = [topic], []
    pool = statements or parts
    chosen = pool if len(pool) <= 6 else [pool[i*(len(pool)-1)//5] for i in range(6)]
    if len(pool) > 6:
        unit = "claims" if statements else "passages"
        notes.append(f"Selected {len(chosen)} of {len(pool)} {unit}. Submit smaller batches to check the rest.")
    if statements and len(statements) < len(parts):
        notes.append(f"Lines or sentences excluded from the claim count: {len(parts)-len(statements)}.")
    claims = [dict(text=p, refs=[], label="Unresolved") for p in chosen] if statements else []
    targets = [resolve_time(c["text"]) if not original else c["text"] for c in claims]
    try:
        searches = list(dict.fromkeys(chosen+[parts[0]]))
        if topic != value and len(parts) == 1:
            searches = [topic]
        if person:
            searches.append(person + " date of birth born biography")
        elif requested:
            searches.insert(1, "fact check " + topic[:200])
        items, warnings = discover(searches, search_google_news_rss, checker=True)
    except OSError as exc:
        raise SearchUnavailable("Search unavailable. Please try again later.") from exc
    if not items and any("incomplete" in w or "unavailable" in w for w in warnings):
        raise SearchUnavailable("Search unavailable. The providers could not complete this check.")
    if progress:
        progress("Found " + str(len(items)) + " related links. Reading publisher pages.", items)
    sources = []
    bodies = []
    groups = {}
    with ThreadPoolExecutor(max_workers=4) as workers:
        eligible = [a for a in items if a["host"] != "news.google.com"
                    and a["host"].removeprefix("www.") != original]
        extracted = {a["url"]: a["extracted"] for a in eligible if a.get("extracted")}
        # Check claims against publisher paragraphs. For questions the extracted
        # page text saves a second download when it contains useful passages.
        if not claims:
            eligible = [a for a in eligible if person or a["url"] not in extracted
                        or not excerpts(topic, [a], [extracted[a["url"]]])]
        # Give different publishers a chance before trying more from one site.
        first, rest, hosts = [], [], set()
        for a in eligible:
            (rest if a["host"] in hosts else first).append(a)
            hosts.add(a["host"])
        eligible = first + rest
        fetched = {}
        useful = 0
        for offset in (0, 8):
            if offset and useful >= 3:
                break
            jobs = [(a, workers.submit(read, a["url"], int(time.time()//600)))
                    for a in eligible[offset:offset+8]]
            for a, job in jobs:
                try:
                    body = job.result()
                except (ArticleUnavailable, ValueError, OSError):
                    body = []
                fetched[a["url"]] = body
                if body and len(eligible) > 8 and offset == 0 and useful < 3:
                    useful += bool(excerpts(topic, [a], [body]))
        for a in items:
            number = len(sources)+1
            body = fetched.get(a["url"], [])
            item = {k: a[k] for k in ("publisher", "date", "title", "url")}
            group = groups.setdefault(fold(a["title"]), number)
            item.update(timestamp=a.get("time", 0), group=group, passages=[], label="MATCH FOUND",
                        reason="Article text checked" if body else "Headline only")
            for i, (claim, target) in enumerate(zip(claims, targets), 1):
                requested = years(target)
                edition = years(a["title"])
                if requested and edition and requested.isdisjoint(edition):
                    continue
                for label, line in evidence(target, a["title"], body).items():
                    claim["refs"].append(dict(number=number, label=label))
                    item["passages"].append(dict(claim=i, label=label, text=line))
            sources.append(item)
            raw = extracted.get(a["url"])
            if person and body and raw:
                bodies.append(body + raw)
                continue
            if raw and (not body or (not item["passages"] and not excerpts(topic, [item], [body]))):
                item["reason"] = "Tavily page text · Summary only"
                bodies.append(raw)
                continue
            snippet = (a.get("description") or "").strip()
            if not body and a["url"] in fetched and snippet and fold(snippet) != fold(item["title"]):
                item["reason"] = "Feed description only · Excluded from claim scoring"
                bodies.append([snippet])
            else:
                bodies.append(body)
    if progress:
        progress("Compared claims. Preparing citations and summary.", [])
    timeline = annotate(sources, bodies)
    suggestions = retrieve(value, claims, sources, bodies, sentences, notes)
    for i, source in enumerate(sources):
        if source.get("duplicate_of"):
            bodies[i] = []
    for claim in claims:
        claim["refs"] = [r for r in claim["refs"] if not sources[r["number"]-1].get("duplicate_of")]
        labels = {ref["label"] for ref in claim["refs"]}
        label = "Mixed" if len(labels)>1 else next(iter(labels), "Unresolved")
        claim["label"] = label
    for suggestion in suggestions:
        sources[suggestion["number"]-1].setdefault("semantic", []).append(suggestion["text"])
    digest = (age_answer(person, sources, bodies) if person else
              summarize(topic, bool(claims), sources, bodies, allow_ai=allow_ai))
    search_type = ("Article verification" if original else "Claim verification" if claims else
                   "Factual question" if person or QUESTION.search(value) else "Topic research")
    assessment = verdict(claims, sources, digest)
    domains = {s["domain"].removeprefix("www.") for s in sources
               if s["reason"] == "Article text checked" and not s.get("duplicate_of")}
    coverage_domains = {sources[n-1]["domain"].removeprefix("www.")
                        for n in digest.get("coverage_sources", digest["summary_sources"])}
    counts = {label: sum(c["label"] == label for c in claims)
              for label in ("Supported", "Mixed", "Contradicted", "Unresolved")}
    return dict(status="MATCH FOUND" if sources else "NO MATCH FOUND", claim=value,
                query=" ".join(terms(searches[0])[:10]), claims=claims, sources=sources,
                search_type=search_type, coverage_domains=len(coverage_domains), **assessment,
                supported=sum(c["label"]=="Supported" for c in claims),
                input_notices=notes, notices=notes+warnings, timeline=timeline, suggestions=suggestions,
                budget=budget_snapshot(), headline_check=headline_check, counts=counts, distinct_domains=len(domains),
                coverage=round(100*counts["Supported"]/len(claims)) if claims else None, **digest)
