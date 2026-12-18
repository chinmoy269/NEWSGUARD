"""Free-plan Tavily search for the local checker. No provider-generated answers."""
import ipaddress
import json
import os
import re
import time
from functools import lru_cache
from threading import Lock
from urllib.parse import urlsplit

import requests

BASE = "https://api.tavily.com/"
LOCK = Lock()
_budget = {}


def budget_snapshot():
    if os.getenv("NEWSGUARD_PRODUCTION") == "1":
        return {}
    if time.time() - _budget.get("checked", 0) < 600:
        return _budget.copy()
    return None
SOCIAL = ("facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com",
          "reddit.com", "pinterest.com", "threads.net", "youtube.com")


class Unavailable(Exception):
    """Messages must be safe to show to the user."""


def request(path, key, payload=None):
    try:
        with requests.request("GET" if payload is None else "POST", BASE + path,
                              headers={"Authorization": "Bearer " + key}, json=payload,
                              allow_redirects=False, stream=True, timeout=(4, 15)) as response:
            code = response.status_code
            if code in (401, 403):
                raise Unavailable("Tavily denied access. Check TAVILY_API_KEY and its permissions.")
            if code == 429:
                raise Unavailable(f"Tavily {path} rate limit (429). Wait a minute and retry.")
            if code in (402, 432, 433):
                raise Unavailable("Tavily reported a credit or account limit. Check the free allowance.")
            if code != 200:
                raise Unavailable(f"Tavily {path} returned HTTP {code}.")
            data = bytearray()
            for block in response.iter_content(65536):
                data.extend(block)
                if len(data) > 4_000_000:
                    raise Unavailable("Tavily returned too much data.")
            result = json.loads(data)
            if not isinstance(result, dict):
                raise ValueError()
            return result
    except requests.Timeout:
        raise Unavailable("Tavily timed out.") from None
    except (requests.RequestException, ValueError, RecursionError):
        raise Unavailable("Tavily was unreachable or returned unreadable data.") from None


def check_budget(usage):
    account = usage.get("account")
    if not isinstance(account, dict):
        raise Unavailable("Cannot verify Tavily free credits. Search paused.")
    plan = str(account.get("current_plan", "")).strip().lower()
    used, limit = account.get("plan_usage"), account.get("plan_limit")
    if (plan not in {"researcher", "free", "free tier"}
            or account.get("paygo_limit") not in (None, 0)
            or account.get("paygo_usage") not in (None, 0)):
        raise Unavailable("Use a Tavily free plan with pay-as-you-go disabled.")
    if type(used) is not int or used < 0 or type(limit) is not int or not 0 < limit <= 1000:
        raise Unavailable("Cannot verify Tavily free credits. Search paused.")
    _budget.update(used=used, limit=limit, checked=time.time())
    if used >= limit:
        raise Unavailable("Tavily monthly free credits exhausted.")
    key = usage.get("key")
    if isinstance(key, dict) and type(key.get("limit")) is int and key["limit"] > 0:
        if type(key.get("usage")) is not int or not 0 <= key["usage"] < key["limit"]:
            raise Unavailable("Tavily key allowance unavailable or exhausted.")


def normalize(row):
    if not isinstance(row, dict):
        return None
    url, title = row.get("url"), row.get("title")
    if not isinstance(url, str) or not isinstance(title, str) or not title.strip():
        return None
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").rstrip(".")
        if any(host == site or host.endswith("." + site) for site in SOCIAL):
            return None
        if (parsed.scheme not in ("https", "http") or parsed.username is not None
                or parsed.port not in (None, 80, 443) or "." not in host or len(url) > 4096
                or re.search(r"[\s\\\x00-\x1f]", url) or host.endswith((".local", ".localhost"))):
            return None
        if host.rsplit(".", 1)[-1].isdigit() and not ipaddress.ip_address(host).is_global:
            return None
    except ValueError:
        return None
    raw = row.get("raw_content")
    paragraphs = []
    if isinstance(raw, str):
        for line in raw[:60000].splitlines():
            line = " ".join(line.split())
            if (len(line.split()) >= 3 and line.casefold().strip(" .!।") != title.casefold().strip(" .!।")
                    and not line.startswith(("#", "|", "[", "http"))):
                paragraphs.append(line)
    date = row.get("published_date")
    # Never treat Tavily's 'content' snippet, score or answer as evidence.
    return dict(url=url.split("#")[0], title=title[:400], source={"name": host},
                published=date[:100] if isinstance(date, str) else "",
                extracted=list(dict.fromkeys(paragraphs))[:100], provider="Tavily")


@lru_cache(maxsize=0 if os.getenv("NEWSGUARD_PRODUCTION") == "1" else 48)
def cached(key, query, bucket):
    check_budget(request("usage", key))
    response = request("search", key, dict(
        query=query, topic="general", search_depth="basic", auto_parameters=False,
        exclude_domains=list(SOCIAL), max_results=8, include_raw_content="text", include_answer=False,
        include_published_date=True))
    rows = response.get("results")
    if not isinstance(rows, list):
        raise Unavailable("Tavily response did not contain a results list.")
    return [item for row in rows[:8] if (item := normalize(row))]


def search(queries):
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        return [], ["Tavily is off. Set TAVILY_API_KEY in .env and restart Flask."]
    rows, notices = [], []
    for query in list(dict.fromkeys(queries))[:2]:
        try:
            # Serialize budget checks and duplicate cache misses within the local process.
            if not LOCK.acquire(timeout=2):
                raise Unavailable("Search provider busy. Please retry later.")
            try:
                rows.extend(cached(key, query, int(time.time() // 600)))
            finally:
                LOCK.release()
        except Unavailable as exc:
            notices.append(str(exc))
            break
    if rows:
        notices.append("Tavily Search returned source links.")
    elif not notices:
        notices.append("Tavily returned no usable links.")
    return rows, notices
