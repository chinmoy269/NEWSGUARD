"""Search news coverage for the lead claim. A match describes coverage only."""

import re
import unicodedata
from services.article_reader import ArticleUnavailable, read_article_page


from services.news_api import search_google_news_rss


class SearchUnavailable(Exception):
    """Source lookup failed before a result could be established."""


MAX_INPUT = 20000
STOP = set("a an the is are was were of for in on at to and or with by from as it has have had this that news latest update updates did does do what when where how about please tell me whether".split())
REFUTATIONS = (
    r"(?:fact check[: -]+)?(?:false claim|false report)(?: that|:)\s+(.+)",
    r"(?:fact check[: -]+)?(?:the (?:claim|report) that )?(.+?)\s+is (?:false|a hoax|fabricated)[.!]?",
)
def article_headline(url):
    try:
        soup = read_article_page(url)
    except ArticleUnavailable as exc:
        raise SearchUnavailable(str(exc)) from exc
    meta = soup.select_one('meta[property="og:title"][content]')
    heading = soup.find("h1") or soup.title
    title = (meta.get("content", "").strip() if meta else "") or (heading.get_text(" ", strip=True) if heading else "")
    if title:
        return title
    raise ValueError("Paste the article headline to search.")


def words(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    # Keep vowel signs and other combining marks in Bengali and other scripts.
    return "".join(ch if ch.isalnum() or unicodedata.category(ch).startswith("M") else " "
                   for ch in normalized).split()


def check_news(value):
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_INPUT:
        raise ValueError("Enter a headline, keywords, article link or up to 20,000 characters of text.")
    value = value.strip()
    if re.match(r"^(?:https?://|www\.)\S+$", value, re.I):
        value = article_headline(value if not value.lower().startswith("www.") else "https://" + value)
    claim = re.split(r"[\r\n]+|(?<=[.!?।])\s+", value, maxsplit=1)[0].strip()
    tokens = list(dict.fromkeys(word for word in words(claim) if word not in STOP))[:18]
    if not tokens:
        raise ValueError("Enter the names, places or event you want to search for.")
    query = " ".join(tokens[:10])
    try:
        articles = search_google_news_rss(query, max_results=35, for_detector=True)
    except Exception as exc:
        raise SearchUnavailable("News search is unavailable. Please try again later.") from exc

    sources = []
    claim_words = words(claim)
    for item in articles:
        url = item["url"]
        if not url.lower().startswith(("https://", "http://")):
            continue
        publisher = item["source"]["name"]
        headline = item["title"].removesuffix(" - " + publisher)
        headline_terms = set(words(headline))
        overlap = [word for word in tokens if word in headline_terms]
        if len(overlap) * 3 < len(tokens) * 2 or len(overlap) < min(2, len(tokens)):
            continue
        if any(word.isdigit() and word not in headline_terms for word in tokens):
            continue
        reason = "Shared headline terms: " + ", ".join(overlap)
        label = "MATCH FOUND"
        for pattern in REFUTATIONS:
            explicit = re.fullmatch(pattern, headline, flags=re.I)
            if explicit and len(tokens) >= 2 and words(explicit.group(1)) == claim_words:
                label = "CONTRADICTED"
                reason = "This headline explicitly calls the submitted claim false."
                break
        sources.append({"title": item["title"], "publisher": publisher, "url": url,
                        "date": item["published"], "reason": reason, "label": label})
    status = "NO MATCH FOUND"
    if sources:
        status = "CONTRADICTED" if all(s["label"] == "CONTRADICTED" for s in sources) else "MATCH FOUND"
    return {"status": status, "claim": claim, "query": query, "sources": sources}
