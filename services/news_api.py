import os
from threading import Lock
from functools import lru_cache
import re
import time
import html
import requests

from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed,
)

from urllib.parse import (
    urlparse,
    parse_qs,
    unquote,
    quote_plus,
)

from xml.etree import ElementTree as ET

from dotenv import load_dotenv


# ============================================================
# LOAD ENVIRONMENT VARIABLES
# ============================================================

if os.getenv("NEWSGUARD_PRODUCTION") != "1":
    load_dotenv()

GNEWS_API_KEY = os.getenv("GNEWS_API_KEY")

GNEWS_BASE_URL = "https://gnews.io/api/v4"

REQUEST_TIMEOUT = 15

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/139.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,image/avif,"
        "image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


# ============================================================
# SIMPLE IN-MEMORY GNEWS CACHE
# ============================================================
#
# GNews's free tier has a small daily request limit.
# During development, the homepage and search are often
# reloaded many times in a row for the same category/query,
# which burns through that limit very quickly.
#
# This cache stores recent GNews results in memory for a
# short time (GNEWS_CACHE_TTL_SECONDS) so repeated requests
# for the same category/query reuse the last good result
# instead of calling GNews again.
#
# This is intentionally simple (no database, no file storage).
# It resets whenever the Flask app restarts.

GNEWS_CACHE_TTL_SECONDS = 600  # 10 minutes

_gnews_cache = {}
_feed_locks = {name: Lock() for name in
               "general world business technology sports entertainment science health".split()}
_other_lock = Lock()


def _cache_get(cache_key):
    """
    Return cached articles if still fresh, otherwise None.
    """

    entry = _gnews_cache.get(cache_key)

    if not entry:
        return None

    cached_time, cached_articles = entry

    if (time.time() - cached_time) > GNEWS_CACHE_TTL_SECONDS:
        return None

    return cached_articles


def _cache_set(cache_key, articles):
    """
    Store articles in the cache with the current timestamp.
    """

    _gnews_cache[cache_key] = (
        time.time(),
        articles
    )


# ============================================================
# BASIC TEXT CLEANING
# ============================================================

def clean_text(text):
    """
    Clean normal text.
    """

    if not text:
        return ""

    text = html.unescape(str(text))

    text = re.sub(r"\s+", " ", text)

    return text.strip()


def normalize_text(text):
    """
    Normalize text for duplicate detection.
    """

    if not text:
        return ""

    text = clean_text(text).lower()

    text = re.sub(
        r"[^a-z0-9\s]",
        " ",
        text
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text.strip()


# ============================================================
# URL HELPERS
# ============================================================

def get_domain(url):
    """
    Extract domain from URL.

    Example:
        https://www.example.com/news
        -> example.com
    """

    if not url:
        return ""

    try:

        parsed = urlparse(url)

        domain = parsed.netloc.lower()

        if domain.startswith("www."):
            domain = domain[4:]

        return domain

    except Exception:

        return ""


def same_domain(url1, url2):
    """
    Check whether two URLs belong to the same domain.
    """

    domain1 = get_domain(url1)
    domain2 = get_domain(url2)

    if not domain1 or not domain2:
        return False

    return domain1 == domain2


def is_search_engine_url(url):
    """
    Check if URL is still a search-engine URL.
    """

    if not url:
        return True

    domain = get_domain(url)

    blocked_domains = {
        "bing.com",
        "www.bing.com",
        "duckduckgo.com",
        "google.com",
        "news.google.com",
        "yahoo.com",
        "search.yahoo.com",
    }

    return domain in blocked_domains


def get_source_name_from_domain(url):
    """
    Generate a readable source name from a real publisher URL.
    """

    domain = get_domain(url)

    if not domain:
        return "Unknown Source"

    parts = domain.split(".")

    if len(parts) >= 2:

        name = parts[-2]

    else:

        name = parts[0]

    return name.replace(
        "-",
        " "
    ).title()


# ============================================================
# CLEAN GNEWS QUERY
# ============================================================

def clean_gnews_query(query):
    """
    GNews supports its own query syntax.

    Characters such as:
        -
        :
        (
        )
        curly quotes

    can sometimes produce a GNews 400 syntax error.

    This function converts the query into a simple safe
    keyword query.
    """

    if not query:
        return ""

    query = clean_text(query)

    # Replace curly quotes
    query = query.replace("‘", "")
    query = query.replace("’", "")
    query = query.replace("“", "")
    query = query.replace("”", "")
    query = query.replace('"', "")

    # Remove GNews special syntax characters
    query = re.sub(
        r"[-+():{}\[\]^~*]",
        " ",
        query
    )

    # Remove other unusual punctuation
    query = re.sub(
        r"[^A-Za-z0-9\s]",
        " ",
        query
    )

    query = re.sub(
        r"\s+",
        " ",
        query
    )

    return query.strip()


# ============================================================
# DUCKDUCKGO REDIRECT DECODER
# ============================================================

def unwrap_duckduckgo_url(url):
    """
    Decode DuckDuckGo redirect URL.

    Example:
        https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com

    becomes:
        https://example.com
    """

    if not url:
        return ""

    try:

        parsed = urlparse(url)

        query = parse_qs(
            parsed.query
        )

        if "uddg" in query:

            return unquote(
                query["uddg"][0]
            )

    except Exception:
        pass

    return url


# ============================================================
# BING REDIRECT DECODER
# ============================================================

def unwrap_bing_url(url):
    """
    Decode Bing redirect URLs.

    Bing commonly returns URLs like:

        https://www.bing.com/ck/a?...&u=a1aHR0...

    The actual destination is stored inside the 'u'
    parameter in encoded form.
    """

    if not url:
        return ""

    try:

        parsed = urlparse(url)

        # If this is not a Bing redirect, return unchanged.
        if "bing.com" not in parsed.netloc.lower():

            return url

        query = parse_qs(
            parsed.query
        )

        if "u" not in query:

            return url

        encoded_url = query["u"][0]

        # Bing often uses:
        # a1 + base64 encoded URL
        if encoded_url.startswith("a1"):

            encoded_url = encoded_url[2:]

        # Base64 decode
        import base64

        # Add missing padding
        padding = (
            4 - len(encoded_url) % 4
        ) % 4

        encoded_url += "=" * padding

        try:

            decoded = base64.urlsafe_b64decode(
                encoded_url
            ).decode(
                "utf-8",
                errors="ignore"
            )

            if decoded.startswith("http"):

                return decoded

        except Exception:

            pass

    except Exception:

        pass

    return url


# ============================================================
# GENERAL URL CLEANER
# ============================================================

def clean_result_url(url):
    """
    Convert search-engine redirect URLs into real URLs.
    """

    if not url:
        return ""

    url = html.unescape(
        url.strip()
    )

    # DuckDuckGo
    url = unwrap_duckduckgo_url(
        url
    )

    # Bing
    url = unwrap_bing_url(
        url
    )

    return url


# ============================================================
# GOOGLE NEWS URL RESOLVER
# ============================================================

def resolve_google_news_url(url):
    """
    Resolve a Google News RSS article URL into the real
    publisher URL.

    Google News RSS often gives URLs like:

        https://news.google.com/rss/articles/CBMi...

    We first try to resolve it with a HEAD/GET request.

    If Google returns a redirect, requests follows it.

    If it cannot be resolved, the original Google URL
    is retained as a last resort.
    """

    if not url:
        return ""

    url = clean_result_url(
        url
    )

    if "news.google.com" not in url:

        return url

    try:

        response = requests.get(
            url,
            headers=HEADERS,
            timeout=10,
            allow_redirects=True,
            stream=True
        )

        final_url = response.url

        response.close()

        if final_url:

            final_url = clean_result_url(
                final_url
            )

            # Make sure we actually left Google News
            if "news.google.com" not in final_url:

                return final_url

    except Exception as e:

        print(
            "Google News URL resolution failed:",
            e
        )

    return url


# ============================================================
# GET SOURCE NAME
# ============================================================

def get_article_source_name(
    article,
    url=""
):
    """
    Determine the real publisher name.

    Priority:
        1. Existing source.name
        2. Real URL domain
    """

    source = article.get(
        "source",
        {}
    )

    if isinstance(source, dict):

        source_name = clean_text(
            source.get(
                "name",
                ""
            )
        )

    else:

        source_name = clean_text(
            str(source)
        )

    # Never return search-engine names as publishers
    blocked_names = {
        "bing",
        "google",
        "google news",
        "duckduckgo",
        "yahoo",
    }

    if source_name.lower() in blocked_names:

        source_name = ""

    if source_name:

        return source_name

    return get_source_name_from_domain(
        url
    )


# ============================================================
# TOP HEADLINES
# ============================================================

def normalize_article(row):
    """Keep usable stories even when a provider returns malformed metadata."""
    if not isinstance(row, dict) or not isinstance(row.get("title"), str) or not row["title"].strip():
        return None
    article = dict(row)
    for field in ("url", "image", "description", "content", "publishedAt", "published"):
        if field in article and not isinstance(article[field], str):
            article[field] = ""
    source = article.get("source")
    if isinstance(source, str):
        source = {"name": source}
    if isinstance(source, dict):
        article["source"] = {k: v for k, v in source.items() if isinstance(v, str)}
    elif "source" in article:
        article["source"] = {}
    return article


def get_top_headlines(category="general", *, reserve=None):
    # Coalesce concurrent refreshes for each public category.
    with _feed_locks.get(category, _other_lock):
        return _fetch_headlines(category, reserve=reserve)


def _fetch_headlines(category="general", *, reserve=None):
    """
    Get top headlines from GNews.

    Used by the NewsGurad homepage.

    Results are cached in memory for GNEWS_CACHE_TTL_SECONDS
    so repeated homepage loads for the same category don't
    each cost a fresh GNews request.
    """

    cache_key = f"headlines:{category}"

    cached_articles = _cache_get(cache_key)

    if cached_articles is not None:

        print(
            "Using cached GNews top headlines for category:",
            category
        )

        return cached_articles

    if not GNEWS_API_KEY:

        print(
            "ERROR: GNEWS_API_KEY not found."
        )

        return []

    url = (
        f"{GNEWS_BASE_URL}/top-headlines"
    )

    params = {
        "category": category,
        "lang": "en",
        "country": "in",
        "max": 10,
        "apikey": GNEWS_API_KEY,
    }

    articles = []
    seen = set()
    # Keep earlier pages if the provider runs out of results or quota.
    for page in range(1, 4):
        if reserve is not None and not reserve():
            break
        try:
            response = requests.get(
                url, params={**params, "page": page},
                headers=HEADERS, timeout=4, allow_redirects=False
            )
            if response.status_code != 200:
                break
            data = response.json()
        except (requests.RequestException, ValueError):
            break
        batch = data.get("articles") if isinstance(data, dict) else None
        if not isinstance(batch, list) or not batch:
            break
        previous_count = len(articles)
        for row in batch[:10]:
            item = normalize_article(row)
            if item is None:
                continue
            identity = item.get("url") or item["title"].casefold()
            if identity not in seen:
                seen.add(identity)
                articles.append(item)
        if len(articles) == previous_count or len(batch) < 10:
            break

    if articles:
        _cache_set(cache_key, articles)
    return articles


# ============================================================
# GNEWS SEARCH
# ============================================================

def search_news(query):
    """
    Search GNews.

    Used by the normal NewsGurad search system.
    """

    if not GNEWS_API_KEY:

        print(
            "ERROR: GNEWS_API_KEY not found."
        )

        return []

    if not query:

        return []

    safe_query = clean_gnews_query(
        query
    )

    if not safe_query:

        return []

    cache_key = f"search:{safe_query.lower()}"

    cached_articles = _cache_get(cache_key)

    if cached_articles is not None:

        print(
            "Using cached GNews search results for query:",
            safe_query
        )

        return cached_articles

    url = (
        f"{GNEWS_BASE_URL}/search"
    )

    params = {
        "q": safe_query,
        "lang": "en",
        "country": "in",
        "max": 10,
        # "relevance" sorting can surface articles older than
        # 30 days, which GNews's free plan then silently strips
        # from the response (see "articlesRemovedFromResponse").
        # Sorting by recency instead keeps results within the
        # free plan's 30-day window so they actually come back.
        "sortby": "publishedAt",
        "apikey": GNEWS_API_KEY,
    }

    try:

        response = requests.get(
            url,
            params=params,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        print(
            "GNews search response:",
            response.status_code
        )

        if response.status_code == 429:

            print(
                "GNews rate limit reached."
            )

            return []

        if response.status_code != 200:

            print(
                "GNews search error:",
                response.text[:500]
            )

            return []

        data = response.json()

        articles = data.get(
            "articles",
            []
        )

        if not articles:

            # 200 OK but zero articles - log the raw body so we
            # can see exactly what GNews sent back, instead of
            # guessing why it's empty.
            print(
                "GNews search returned 0 articles. Raw response:",
                response.text[:800]
            )

        if articles:
            _cache_set(cache_key, articles)

        return articles

    except requests.RequestException as e:

        print(
            "GNews search request failed:",
            e
        )

        return []

    except Exception as e:

        print(
            "GNews search error:",
            e
        )

        return []


# ============================================================
# CREATE VERIFICATION QUERIES
# ============================================================

def create_verification_queries(
    title,
    article_text=""
):
    """
    Create strong verification queries.

    We keep the number limited to reduce API usage and
    improve search quality.
    """

    title = clean_text(
        title
    )

    article_text = clean_text(
        article_text
    )

    queries = []

    # --------------------------------------------------------
    # QUERY 1 - FULL HEADLINE
    # --------------------------------------------------------

    if title:

        queries.append(
            title
        )

    # --------------------------------------------------------
    # QUERY 2 - SHORT HEADLINE
    # --------------------------------------------------------

    words = title.split()

    if len(words) > 10:

        short_title = " ".join(
            words[:10]
        )

    else:

        short_title = title

    if short_title:

        queries.append(
            short_title
        )

    # --------------------------------------------------------
    # QUERY 3 - IMPORTANT KEYWORDS
    # --------------------------------------------------------

    stop_words = {
        "the",
        "a",
        "an",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "for",
        "with",
        "at",
        "from",
        "by",
        "is",
        "are",
        "was",
        "were",
        "this",
        "that",
        "these",
        "those",
        "some",
        "after",
        "before",
        "into",
        "over",
        "under",
        "says",
        "say",
        "said",
    }

    keywords = []

    for word in re.findall(
        r"[A-Za-z0-9']+",
        title.lower()
    ):

        if (
            len(word) >= 4
            and word not in stop_words
        ):

            if word not in keywords:

                keywords.append(
                    word
                )

    if keywords:

        keyword_query = " ".join(
            keywords[:8]
        )

        queries.append(
            keyword_query
        )

    # --------------------------------------------------------
    # QUERY 4 - ARTICLE CLAIM
    # --------------------------------------------------------

    if article_text:

        sentences = re.split(
            r"(?<=[.!?])\s+",
            article_text
        )

        for sentence in sentences:

            sentence = clean_text(
                sentence
            )

            if len(sentence) >= 80:

                article_query = " ".join(
                    sentence.split()[:18]
                )

                queries.append(
                    article_query
                )

                break

    # --------------------------------------------------------
    # QUERY 5 - KEYWORD COMBINATION
    # --------------------------------------------------------

    if len(keywords) >= 4:

        queries.append(
            " ".join(
                keywords[:5]
            )
        )

    # --------------------------------------------------------
    # QUERY 6 - IMPORTANT TITLE WORDS + LOCATION
    # --------------------------------------------------------

    if len(keywords) >= 2:

        queries.append(
            " ".join(
                keywords[:4]
            )
        )

    # --------------------------------------------------------
    # REMOVE DUPLICATES
    # --------------------------------------------------------

    final_queries = []

    seen = set()

    for query in queries:

        query = clean_text(
            query
        )

        normalized = normalize_text(
            query
        )

        if not normalized:
            continue

        if normalized in seen:
            continue

        seen.add(
            normalized
        )

        final_queries.append(
            query
        )

    return final_queries[:6]


# ============================================================
# DUCKDUCKGO LITE SEARCH
# ============================================================

def search_duckduckgo_lite(
    query,
    max_results=8
):
    """
    Search DuckDuckGo Lite.

    No API key required.
    """

    print()
    print("----------------------------------------")
    print("DUCKDUCKGO LITE SEARCH")
    print("----------------------------------------")
    print("Query:", query)

    url = (
        "https://lite.duckduckgo.com/l/"
    )

    params = {
        "q": query
    }

    try:

        response = requests.get(
            url,
            params=params,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        print(
            "DuckDuckGo Lite response:",
            response.status_code
        )

        if response.status_code != 200:

            print(
                "DuckDuckGo Lite search failed."
            )

            return []

        html_text = response.text

        results = []

        # DuckDuckGo Lite result links
        links = re.findall(
            r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            html_text,
            flags=re.IGNORECASE | re.DOTALL
        )

        for href, title_html in links:

            title = re.sub(
                r"<.*?>",
                " ",
                title_html
            )

            title = clean_text(
                title
            )

            if not title:
                continue

            href = html.unescape(
                href
            )

            href = unwrap_duckduckgo_url(
                href
            )

            href = clean_result_url(
                href
            )

            if not href.startswith(
                "http"
            ):

                continue

            if is_search_engine_url(
                href
            ):

                continue

            domain = get_domain(
                href
            )

            if not domain:
                continue

            results.append(
                {
                    "title": title,
                    "description": "",
                    "url": href,
                    "source": {
                        "name":
                            get_source_name_from_domain(
                                href
                            )
                    },
                    "content": "",
                    "search_engine":
                        "DuckDuckGo"
                }
            )

            if len(results) >= max_results:

                break

        print(
            "DuckDuckGo Lite results:",
            len(results)
        )

        return results

    except requests.RequestException as e:

        print(
            "DuckDuckGo Lite request failed:",
            e
        )

        return []

    except Exception as e:

        print(
            "DuckDuckGo Lite parsing failed:",
            e
        )

        return []


# ============================================================
# BING SEARCH
# ============================================================

def search_bing(
    query,
    max_results=8
):
    """
    Search Bing HTML.

    Bing does not require an API key here.
    """

    print()
    print("----------------------------------------")
    print("BING WEB SEARCH")
    print("----------------------------------------")
    print("Query:", query)

    url = (
        "https://www.bing.com/search"
    )

    params = {
        "q": query,
        "count": max_results,
        "setlang": "en-US",
    }

    try:

        response = requests.get(
            url,
            params=params,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        print(
            "Bing response:",
            response.status_code
        )

        if response.status_code != 200:

            print(
                "Bing search failed."
            )

            return []

        html_text = response.text

        results = []

        blocks = re.findall(
            r'<li[^>]+class=["\'][^"\']*b_algo[^"\']*["\'][^>]*>(.*?)</li>',
            html_text,
            flags=re.IGNORECASE | re.DOTALL
        )

        for block in blocks:

            link_match = re.search(
                r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                block,
                flags=re.IGNORECASE | re.DOTALL
            )

            if not link_match:
                continue

            href = html.unescape(
                link_match.group(1)
            )

            href = clean_result_url(
                href
            )

            title = re.sub(
                r"<.*?>",
                " ",
                link_match.group(2)
            )

            title = clean_text(
                title
            )

            if not href.startswith(
                "http"
            ):

                continue

            if is_search_engine_url(
                href
            ):

                continue

            if not title:
                continue

            description = ""

            paragraph_match = re.search(
                r"<p[^>]*>(.*?)</p>",
                block,
                flags=re.IGNORECASE | re.DOTALL
            )

            if paragraph_match:

                description = re.sub(
                    r"<.*?>",
                    " ",
                    paragraph_match.group(1)
                )

                description = clean_text(
                    description
                )

            results.append(
                {
                    "title": title,
                    "description": description,
                    "url": href,
                    "source": {
                        "name":
                            get_source_name_from_domain(
                                href
                            )
                    },
                    "content": description,
                    "search_engine": "Bing"
                }
            )

            if len(results) >= max_results:

                break

        print(
            "Bing results:",
            len(results)
        )

        return results

    except requests.RequestException as e:

        print(
            "Bing request failed:",
            e
        )

        return []

    except Exception as e:

        print(
            "Bing parsing failed:",
            e
        )

        return []


# ============================================================
# GOOGLE NEWS RSS SEARCH
# ============================================================

def search_google_news_rss(query, max_results=8, *, for_detector=False):
    return _rss(query, int(time.time() // 600), max_results, for_detector=for_detector)


@lru_cache(maxsize=0 if os.getenv("NEWSGUARD_PRODUCTION") == "1" else 128)
def _rss(
    query, bucket,
    max_results=8,
    *,
    for_detector=False
):
    """
    Search Google News using its free RSS feed.

    No API key required.
    """

    print()
    print("----------------------------------------")
    print("GOOGLE NEWS RSS SEARCH")
    print("----------------------------------------")
    if not for_detector:
        print("Query:", query)

    encoded_query = quote_plus(
        query
    )

    language = "bn" if re.search(r"[\u0980-\u09ff]", query) else "en"
    url = (
        "https://news.google.com/rss/search"
        f"?q={encoded_query}"
        f"&hl={language}-IN"
        "&gl=IN"
        f"&ceid=IN:{language}"
    )

    try:

        response = requests.get(
            url,
            headers=HEADERS,
            timeout=6, allow_redirects=False
        )

        print(
            "Google News RSS response:",
            response.status_code
        )

        if for_detector:
            response.raise_for_status()

        if response.status_code != 200:

            print(
                "Google News RSS search failed."
            )

            return []

        root = ET.fromstring(
            response.content
        )

        if for_detector and root.find('channel') is None:
            raise ValueError('Unexpected news feed format')

        results = []

        for item in root.findall(
            ".//item"
        ):

            title_element = item.find(
                "title"
            )

            link_element = item.find(
                "link"
            )

            description_element = item.find(
                "description"
            )

            source_element = item.find(
                "source"
            )

            title = ""

            if title_element is not None:

                title = clean_text(
                    title_element.text
                )

            article_url = ""

            if link_element is not None:

                article_url = clean_text(
                    link_element.text
                )

            description = ""

            if description_element is not None:

                description = clean_text(
                    description_element.text
                )

            source_name = ""

            if source_element is not None:

                source_name = clean_text(
                    source_element.text
                )

            if not title:
                continue

            if not article_url:
                continue

            # ------------------------------------------------
            # Resolve Google News redirect
            # ------------------------------------------------

            resolved_url = article_url if for_detector else resolve_google_news_url(article_url)

            # ------------------------------------------------
            # If resolution failed, do NOT pretend Google
            # News is the publisher.
            # ------------------------------------------------

            if (
                not resolved_url
                or
                "news.google.com"
                in resolved_url
            ):

                # We can still keep the source name from
                # the RSS <source> element, but use the
                # Google URL only as a fallback.
                resolved_url = article_url

            if not source_name:

                source_name = (
                    get_source_name_from_domain(
                        resolved_url
                    )
                )

            results.append(
                {
                    "title": title,
                    "description": description,
                    "published": item.findtext("pubDate", ""),
                    "url": resolved_url,
                    "source": {
                        "name": source_name
                    },
                    "content": description,
                    "search_engine":
                        "Google News RSS"
                }
            )

            if len(results) >= max_results:

                break

        print(
            "Google News RSS results:",
            len(results)
        )

        return results

    except ET.ParseError as e:
        if for_detector:
            raise

        print(
            "Google News RSS XML parsing failed:",
            e
        )

        return []

    except requests.RequestException as e:
        if for_detector:
            raise

        print(
            "Google News RSS request failed:",
            e
        )

        return []

    except Exception as e:
        if for_detector:
            raise

        print(
            "Google News RSS error:",
            e
        )

        return []


# ============================================================
# FILTER ORIGINAL PUBLISHER
# ============================================================

def filter_original_publisher(
    articles,
    original_article_url
):
    """
    Remove articles belonging to the original publisher.

    Example:

        Original:
        indianexpress.com

    Any other result from:
        indianexpress.com

    will be removed.
    """

    if not original_article_url:

        return articles

    original_url = clean_result_url(
        original_article_url
    )

    original_domain = get_domain(
        original_url
    )

    if not original_domain:

        return articles

    filtered = []

    for article in articles:

        article_url = clean_result_url(
            article.get(
                "url",
                ""
            )
        )

        article["url"] = article_url

        article_domain = get_domain(
            article_url
        )

        if (
            article_domain
            and
            article_domain == original_domain
        ):

            print(
                "Ignoring original/same domain:",
                article_domain
            )

            continue

        # ----------------------------------------------------
        # Also remove search engine URLs
        # ----------------------------------------------------

        if is_search_engine_url(
            article_url
        ):

            print(
                "Ignoring search-engine URL:",
                article_url
            )

            continue

        filtered.append(
            article
        )

    return filtered


# ============================================================
# REMOVE DUPLICATES
# ============================================================

def remove_duplicate_articles(
    articles
):
    """
    Remove duplicate URLs and duplicate titles.
    """

    unique = []

    seen_urls = set()

    seen_titles = set()

    for article in articles:

        url = clean_result_url(
            article.get(
                "url",
                ""
            )
        )

        title = clean_text(
            article.get(
                "title",
                ""
            )
        )

        normalized_url = (
            url.lower().rstrip("/")
        )

        normalized_title = normalize_text(
            title
        )

        # URL duplicate
        if normalized_url:

            if normalized_url in seen_urls:

                continue

            seen_urls.add(
                normalized_url
            )

        # Title duplicate
        if normalized_title:

            if normalized_title in seen_titles:

                continue

            seen_titles.add(
                normalized_title
            )

        article["url"] = url

        unique.append(
            article
        )

    return unique


# ============================================================
# REMOVE SEARCH ENGINE PUBLISHERS
# ============================================================

def filter_fake_publishers(
    articles
):
    """
    Remove results where the publisher is actually a
    search engine rather than a real website.
    """

    filtered = []

    blocked_names = {
        "bing",
        "google",
        "google news",
        "duckduckgo",
        "yahoo",
        "search",
    }

    for article in articles:

        url = article.get(
            "url",
            ""
        )

        source_name = get_article_source_name(
            article,
            url
        )

        if (
            source_name
            and
            source_name.lower().strip()
            in blocked_names
        ):

            print(
                "Ignoring search engine source:",
                source_name
            )

            continue

        if is_search_engine_url(
            url
        ):

            print(
                "Ignoring search engine URL:",
                url
            )

            continue

        article["source"] = {
            "name": source_name
        }

        filtered.append(
            article
        )

    return filtered


# ============================================================
# MAIN RELATED NEWS SEARCH
# ============================================================

def search_related_news(
    title,
    article_text="",
    original_article_url=""
):
    """
    Search multiple free sources for evidence.

    Sources:

        1. GNews
        2. Google News RSS

    (DuckDuckGo and Bing were removed - DuckDuckGo Lite was
    hitting the wrong endpoint and returning nothing, and Bing
    added mostly irrelevant generic results without any
    news-specific filtering.)

    The returned format is compatible with the current
    NewsGurad app.py.
    """

    print()
    print("========================================")
    print("SEARCHING RELATED SOURCES")
    print("========================================")

    print(
        "Searching for:"
    )

    print(title)

    # ========================================================
    # CREATE QUERIES
    # ========================================================

    print()
    print("========================================")
    print("CREATING VERIFICATION QUERIES")
    print("========================================")

    queries = create_verification_queries(
        title,
        article_text
    )

    for index, query in enumerate(
        queries,
        start=1
    ):

        print(
            f"Query {index}: {query}"
        )

    all_articles = []

    # ========================================================
    # SEARCH WORKER FUNCTIONS
    # ========================================================
    #
    # Each worker runs the same logic as before (same queries,
    # same per-source result limits, same time.sleep() delays
    # to avoid rate limits) but as a standalone function so it
    # can run in its own thread, concurrently with the other
    # three sources instead of waiting for them to finish first.

    def _gnews_worker():

        collected = []

        print()
        print("========================================")
        print("SEARCHING GNEWS")
        print("========================================")

        if GNEWS_API_KEY:

            # Only first 3 queries to avoid rate limiting
            gnews_queries = queries[:3]

            for query in gnews_queries:

                print()
                print(
                    "Searching GNews for:"
                )

                print(query)

                results = search_news(
                    query
                )

                print(
                    "GNews articles returned:",
                    len(results)
                )

                collected.extend(
                    results
                )

                # Prevent 429
                time.sleep(
                    1.2
                )

                if len(collected) >= 10:

                    break

        else:

            print(
                "GNews API key not available."
            )

        return collected

    def _google_news_rss_worker():

        collected = []

        print()
        print("========================================")
        print("SEARCHING GOOGLE NEWS RSS")
        print("========================================")

        for query in queries[:3]:

            results = search_google_news_rss(
                query,
                max_results=6
            )

            collected.extend(
                results
            )

            time.sleep(
                0.5
            )

            if len(collected) >= 30:

                break

        return collected

    # ========================================================
    # RUN ALL FOUR SOURCES IN PARALLEL
    # ========================================================

    print()
    print("========================================")
    print("SEARCHING ALL SOURCES IN PARALLEL")
    print("========================================")

    workers = {
        "GNews": _gnews_worker,
        "Google News RSS": _google_news_rss_worker,
    }

    with ThreadPoolExecutor(max_workers=4) as executor:

        future_to_name = {
            executor.submit(worker_fn): name
            for name, worker_fn in workers.items()
        }

        for future in as_completed(future_to_name):

            source_name = future_to_name[future]

            try:

                results = future.result()

                print(
                    f"{source_name} finished with",
                    len(results),
                    "articles."
                )

                all_articles.extend(
                    results
                )

            except Exception as e:

                print(
                    f"{source_name} search failed:",
                    e
                )

    # ========================================================
    # NORMALIZE URLs
    # ========================================================

    for article in all_articles:

        article["url"] = clean_result_url(
            article.get(
                "url",
                ""
            )
        )

    # ========================================================
    # FILTER ORIGINAL PUBLISHER
    # ========================================================

    print()
    print("========================================")
    print("FILTERING ORIGINAL PUBLISHER")
    print("========================================")

    all_articles = filter_original_publisher(
        all_articles,
        original_article_url
    )

    # ========================================================
    # FILTER SEARCH ENGINES
    # ========================================================

    print()
    print("========================================")
    print("FILTERING SEARCH ENGINE RESULTS")
    print("========================================")

    all_articles = filter_fake_publishers(
        all_articles
    )

    # ========================================================
    # REMOVE DUPLICATES
    # ========================================================

    print()
    print("========================================")
    print("REMOVING DUPLICATES")
    print("========================================")

    unique_articles = remove_duplicate_articles(
        all_articles
    )

    # ========================================================
    # LIMIT RESULTS
    # ========================================================

    unique_articles = unique_articles[:20]

    # ========================================================
    # COUNT REAL INDEPENDENT DOMAINS
    # ========================================================

    independent_domains = set()

    for article in unique_articles:

        url = article.get(
            "url",
            ""
        )

        domain = get_domain(
            url
        )

        if (
            domain
            and
            not is_search_engine_url(
                url
            )
        ):

            independent_domains.add(
                domain
            )

    # ========================================================
    # SEARCH COMPLETE
    # ========================================================

    print()
    print("========================================")
    print("WEB VERIFICATION SEARCH COMPLETE")
    print("========================================")

    print(
        "Total results collected:",
        len(all_articles)
    )

    print(
        "Unique results:",
        len(unique_articles)
    )

    print(
        "Independent domains:",
        len(independent_domains)
    )

    # ========================================================
    # PRINT SOURCES
    # ========================================================

    print()
    print("========================================")
    print("INDEPENDENT EVIDENCE SOURCES")
    print("========================================")

    for index, article in enumerate(
        unique_articles,
        start=1
    ):

        source = article.get(
            "source",
            {}
        )

        if isinstance(
            source,
            dict
        ):

            publisher = source.get(
                "name",
                "Unknown"
            )

        else:

            publisher = str(
                source
            )

        print()
        print(
            f"Source {index}:"
        )

        print(
            "Publisher:",
            publisher
        )

        print(
            "Search Engine:",
            article.get(
                "search_engine",
                "Unknown"
            )
        )

        print(
            "Title:",
            article.get(
                "title",
                ""
            )
        )

        print(
            "Domain:",
            get_domain(
                article.get(
                    "url",
                    ""
                )
            )
        )

        print(
            "URL:",
            article.get(
                "url",
                ""
            )
        )

    # ========================================================
    # RETURN RESULT
    # ========================================================

    return {
        "articles": unique_articles
    }


# ============================================================
# DIRECT TEST
# ============================================================

if __name__ == "__main__":

    print()
    print("========================================")
    print("TESTING NEWS API")
    print("========================================")

    test_title = (
        "Police say cameras caught murder "
        "rape accused at CJP protest "
        "some were actually in jail"
    )

    results = search_related_news(
        test_title
    )

    print()
    print("========================================")
    print("TEST COMPLETE")
    print("========================================")

    print(
        "Articles found:",
        len(
            results.get(
                "articles",
                []
            )
        )
    )
