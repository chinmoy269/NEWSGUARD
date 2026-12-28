"""Public headlines only. No user text, search credentials or checker caches."""
import json
import logging
import os
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing, contextmanager
from datetime import timezone
from email.utils import parsedate_to_datetime
from itertools import zip_longest
from pathlib import Path
from threading import Lock
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import requests

from services import news_api


CATEGORIES = "general world business technology sports entertainment science health".split()
LIMITS = {"newsdata": (180, 25), "gnews": (72, 12)}
STATE = Path(os.getenv("STATE_DIRECTORY") or Path(__file__).resolve().parents[1] / "instance")
POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="home-feed")
LOGGER = logging.getLogger(__name__)
_lock = Lock()
_running = {}
_rss_cache = {}
TOI_TOPICS = {
    "world": "296589292", "business": "1898055", "technology": "66949542",
    "sports": "4719148", "entertainment": "1081479906", "science": "-2128672765",
}
PUBLISHERS = {"indianexpress.com": "The Indian Express", "www.thehindu.com": "The Hindu",
              "timesofindia.indiatimes.com": "The Times of India"}


@contextmanager
def _transaction():
    STATE.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(STATE / "home-feed.sqlite", timeout=2)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS usage (provider TEXT, stamp REAL)")
        db.execute("CREATE TABLE IF NOT EXISTS feeds "
                   "(name TEXT PRIMARY KEY, retry REAL, updated REAL, articles TEXT)")
        yield db


def _reserve(provider):
    """Spend before sending, even for failed requests. Shared by all local workers."""
    daily, burst = LIMITS[provider]
    with _transaction() as db:
        now = time.time()
        db.execute("DELETE FROM usage WHERE stamp <= ?", (now - 86400,))
        total, recent = db.execute(
            "SELECT count(*), count(CASE WHEN stamp > ? THEN 1 END) "
            "FROM usage WHERE provider=?", (now - 900, provider)).fetchone()
        if total >= daily or recent >= burst:
            return False
        db.execute("INSERT INTO usage VALUES (?,?)", (provider, now))
        return True


def _public_url(value):
    try:
        url = urlsplit(value) if isinstance(value, str) else None
        return bool(url and url.scheme in ("http", "https") and url.hostname and not url.username)
    except ValueError:
        return False


def _newsdata(category):
    key = os.getenv("NEWSDATA_API_KEY", "").strip()
    params = {"language": "en", "country": "in",
              "category": "top" if category == "general" else category}
    articles = []
    for _ in range(2 if category == "general" else 1):
        if not key or not _reserve("newsdata"):
            break
        try:
            response = requests.get("https://newsdata.io/api/2/news", params=dict(params),
                                    headers={"X-ACCESS-KEY": key}, timeout=4, allow_redirects=False)
            if response.status_code != 200:
                if response.status_code in (401, 403, 429):
                    with _transaction() as db:
                        db.execute("INSERT OR REPLACE INTO feeds VALUES (?,?,0,'[]')",
                                   ("newsdata:cooldown", time.time() + 3600))
                break
            data = response.json()
        except (requests.RequestException, ValueError):
            break
        if not isinstance(data, dict) or data.get("status") != "success" or not isinstance(data.get("results"), list):
            break
        for row in data["results"][:10]:
            if not isinstance(row, dict) or row.get("duplicate") is True:
                continue
            media = row.get("media")
            source = row.get("source") or {"name": row.get("source_name") or row.get("source_id"),
                                           "url": row.get("source_url")}
            article = news_api.normalize_article(dict(
                title=row.get("title"), url=row.get("url") or row.get("link"),
                description=row.get("meta_description") or row.get("description"),
                image=media.get("image_url") if isinstance(media, dict) else row.get("image_url"),
                source=source, publishedAt=row.get("published_at") or row.get("pubDate")))
            if article and _public_url(article["url"]):
                articles.append(article)
        token = data.get("next_page") or data.get("nextPage")
        if not isinstance(token, str) or not token or not data["results"]:
            break
        params["page"] = token
    return articles


def _metered(provider, category):
    if provider == "newsdata" and not os.getenv("NEWSDATA_API_KEY", "").strip():
        return []
    if provider == "gnews" and not news_api.GNEWS_API_KEY:
        return []
    name = provider + ":" + category
    now = time.time()
    with _transaction() as db:
        row = db.execute("SELECT retry,updated,articles FROM feeds WHERE name=?", (name,)).fetchone()
        previous = json.loads(row[2]) if row and row[1] > now - 86400 else []
        if row and row[0] > now:
            return previous
        if db.execute("SELECT 1 FROM feeds WHERE name=? AND retry>?",
                      (provider + ":cooldown", now)).fetchone():
            return previous
        # Claim the refresh before releasing the lock. Never hold SQLite over HTTP.
        db.execute("INSERT INTO feeds VALUES (?,?,0,'[]') ON CONFLICT(name) "
                   "DO UPDATE SET retry=excluded.retry", (name, now + 900))
    if provider == "newsdata":
        articles = _newsdata(category)
        ttl = 75 * 60
    else:
        articles = news_api.get_top_headlines(category, reserve=lambda: _reserve("gnews"))
        ttl = 8 * 3600
    if articles:
        with _transaction() as db:
            db.execute("UPDATE feeds SET retry=?,updated=?,articles=? WHERE name=?",
                       (now + ttl, now, json.dumps(articles), name))
    return articles or previous


def _photos(node, link):
    """Prefer a full photo and retain a different thumbnail from the same RSS item."""
    photos = []
    for tag in ("{http://search.yahoo.com/mrss/}content", "enclosure",
                "{http://search.yahoo.com/mrss/}thumbnail"):
        for element in node.iter(tag):
            raw = element.get("url", "").strip()
            mime = element.get("type", "").lower()
            if not raw or element.get("medium", "image") != "image":
                continue
            if mime and not mime.startswith("image/"):
                continue
            try:
                url = urljoin(link, raw)
                path = urlsplit(url).path.lower()
            except ValueError:
                continue
            if not mime and not tag.endswith("thumbnail") and not element.get("medium") and not path.endswith(
                    (".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif")):
                continue
            if _public_url(url) and url.startswith("https://") and url not in photos:
                photos.append(url)
    return dict(zip(("image", "thumbnail"), photos))


def _rss(url):
    now = time.time()
    retry, updated, previous = _rss_cache.get(url, (0, 0, []))
    if retry > now:
        return previous
    _rss_cache[url] = (now + 180, updated, previous if now - updated < 21600 else [])
    target = url
    for _ in range(2):
        with requests.get(target, timeout=4, stream=True, allow_redirects=False) as response:
            if response.is_redirect and target.startswith("https://news.google.com/rss/"):
                target = response.headers["Location"]
                if target.startswith("https://news.google.com/rss/topics/"):
                    continue
            if response.status_code != 200:
                return _rss_cache[url][2]
            raw = response.raw.read(2000001, decode_content=True)
            if len(raw) > 2000000 or b"<!DOCTYPE" in raw or b"\x00" in raw:
                return _rss_cache[url][2]
            root = ElementTree.fromstring(raw)
            break
    else:
        return _rss_cache[url][2]
    items = []
    for node in root.findall("channel/item")[:100]:
        link = node.findtext("link", "").strip()
        title = node.findtext("title", "").strip()
        if not title or not _public_url(link):
            continue
        publisher = (node.findtext("source") or PUBLISHERS.get(urlsplit(url).hostname)
                     or root.findtext("channel/title") or urlsplit(link).hostname)
        date = node.findtext("pubDate", "")
        try:
            stamp = parsedate_to_datetime(date).astimezone(timezone.utc)
            if stamp.timestamp() < now - 2 * 86400:
                continue
            date = stamp.isoformat()
        except (ValueError, TypeError, OverflowError):
            date = ""
        items.append(dict(title=title.removesuffix(" - " + publisher), url=link,
                          source={"name": publisher}, publishedAt=date, **_photos(node, link)))
    if items:
        _rss_cache[url] = (now + 600, now, items)
    return _rss_cache[url][2]


def _urls(category):
    base = "https://news.google.com/rss"
    locale = "hl=en-IN&gl=IN&ceid=IN:en"
    express = "https://indianexpress.com/"
    times = "https://timesofindia.indiatimes.com/"
    if category != "general":
        section = {"science": "technology/science", "health": "lifestyle/health"}.get(category, category)
        second = (times + "rssfeeds/" + TOI_TOPICS[category] + ".cms" if category in TOI_TOPICS
                  else "https://www.thehindu.com/sci-tech/health/feeder/default.rss")
        return [express + "section/" + section + "/feed/", second,
                base + "/headlines/section/topic/" + category.upper() + "?" + locale]
    configured = os.getenv("NEWSGUARD_HOME_RSS", "").split(",")
    extra = [u.strip() for u in configured if u.strip().startswith("https://")][:3]
    return [express + "feed/", times + "rssfeedstopstories.cms",
            "https://www.thehindu.com/news/national/feeder/default.rss",
            base + "?" + locale, base + "/headlines/section/topic/NATION?" + locale,
            base + "/headlines/section/topic/WORLD?" + locale,
            base + "/search?q=West+Bengal+when:1d&" + locale, *extra]


def _merge(groups):
    # Interleave sources so that a long RSS list cannot crowd out other publishers.
    titles, urls, result = {}, {}, []
    for batch in zip_longest(*groups):
        for article in batch:
            if not article:
                continue
            title = re.sub(r"[^\w]+", " ", article["title"].casefold()).strip()
            url = article.get("url", "").split("#")[0]
            url = re.split(r"[?&](?:utm_\w+|fbclid|gclid)=", url, maxsplit=1)[0]
            if not title:
                continue
            match = urls.get(url, titles.get(title))
            if match is not None:
                # Keep the photo, publisher and destination together when replacing a duplicate.
                if not result[match].get("image") and article.get("image"):
                    result[match] = article
                continue
            titles[title] = len(result)
            if url:
                urls[url] = len(result)
            result.append(article)
    # Fill the initial view with illustrated stories, then mix in text-only coverage.
    photos = [row for row in result if row.get("image")]
    headlines = [row for row in result if not row.get("image")]
    ordered = photos[:16]
    for i, headline in enumerate(headlines):
        ordered.append(headline)
        ordered.extend(photos[16 + 2*i:18 + 2*i])
        if len(ordered) >= 150:
            break
    ordered.extend(photos[16 + 2*len(headlines):])
    return ordered[:150]


def get_top_headlines(category="general"):
    if category not in CATEGORIES:
        return []
    # Free API feeds can be delayed. Lead with a current RSS headline when available.
    tasks = [(_rss, url) for url in _urls(category)]
    tasks[3:3] = [(_metered, provider, category) for provider in LIMITS]
    with _lock:
        for task in tasks:
            if task not in _running or _running[task].done():
                _running[task] = POOL.submit(*task)
        futures = [_running[task] for task in tasks]
    done, _ = wait(futures, timeout=5)
    groups = []
    for task, future in zip(tasks, futures):
        if future not in done:
            continue
        try:
            rows = future.result()
            if task[0] is _rss and "/search?q=West+Bengal" in task[1]:
                rows = rows[:20]
            groups.append(rows)
        except Exception as exc:
            # HTTP exceptions can include credentials. Never log request URLs.
            LOGGER.warning("Home feed unavailable (%s)", type(exc).__name__)
            if task[0] is _rss:
                groups.append(_rss_cache.get(task[1], (0, 0, []))[2])
    return _merge(groups)
