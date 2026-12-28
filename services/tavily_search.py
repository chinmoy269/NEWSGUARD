"""Free-plan Tavily search for the local checker. No provider-generated answers."""
import ipaddress
import json
import os
import re
import time
from dataclasses import dataclass, field, replace
from email.utils import parsedate_to_datetime
from functools import lru_cache
from threading import Lock
from urllib.parse import urlsplit

import requests

BASE = "https://api.tavily.com/"
LOCK = Lock()
BUDGET_TTL = 600


@dataclass(frozen=True)
class Budget:
    key: str = field(repr=False)
    checked: float
    expires: float
    used: int
    limit: int
    key_remaining: int | None


_budget = None
_retry_at = 0.0


def budget_snapshot():
    if os.getenv("NEWSGUARD_PRODUCTION") == "1":
        return {}
    state = _budget
    if (state and state.key == os.getenv("TAVILY_API_KEY", "").strip()
            and time.monotonic() < state.expires):
        return dict(used=state.used, limit=state.limit, checked=state.checked)
    return None


SOCIAL = ("facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com",
          "reddit.com", "pinterest.com", "threads.net", "youtube.com")


class Unavailable(Exception):
    """Messages must be safe to show to the user."""


class RateLimited(Unavailable):
    def __init__(self, path, header):
        self.delay = BUDGET_TTL if path == "usage" else 60
        if isinstance(header, str):
            try:
                seconds = int(header) if header.isdigit() else parsedate_to_datetime(header).timestamp() - time.time()
                if 0 < seconds <= 86400:
                    self.delay = int(seconds) + (seconds % 1 > 0)
            except (ValueError, TypeError, OverflowError, OSError):
                pass
        super().__init__(f"Tavily {path} rate limit (429). Retry in {self.delay} seconds.")


class AccessDenied(Unavailable):
    """A billing or access denial invalidates the previously checked allowance."""


def request(path, key, payload=None):
    try:
        with requests.request("GET" if payload is None else "POST", BASE + path,
                              headers={"Authorization": "Bearer " + key}, json=payload,
                              allow_redirects=False, stream=True, timeout=(4, 15)) as response:
            code = response.status_code
            if code in (401, 403):
                raise AccessDenied("Tavily denied access. Check TAVILY_API_KEY and its permissions.")
            if code == 429:
                raise RateLimited(path, response.headers.get("Retry-After"))
            if code in (402, 432, 433):
                raise AccessDenied("Tavily reported a credit or account limit. Check the free allowance.")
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
    if used >= limit:
        raise Unavailable("Tavily monthly free credits exhausted.")
    key = usage.get("key", {})
    if not isinstance(key, dict):
        raise Unavailable("Cannot verify Tavily key allowance.")
    cap = key.get("limit")
    if cap is not None and (type(cap) is not int or cap < 0):
        raise Unavailable("Cannot verify Tavily key allowance.")
    if cap:
        if type(key.get("usage")) is not int or not 0 <= key["usage"] < cap:
            raise Unavailable("Tavily key allowance unavailable or exhausted.")
        return used, limit, cap - key["usage"]
    return used, limit, None


def reserve_credit(key):
    """Called under LOCK on a result cache miss. Never spend an expired balance."""
    global _budget
    now = time.monotonic()
    if now < _retry_at:
        raise Unavailable(f"Tavily rate limit (429). Retry in {int(_retry_at - now) + 1} seconds.")
    if not _budget or _budget.key != key or now >= _budget.expires:
        _budget = None
        used, limit, remaining = check_budget(request("usage", key))
        _budget = Budget(key, time.time(), time.monotonic() + BUDGET_TTL, used, limit, remaining)
    if _budget.used >= _budget.limit:
        raise Unavailable("Tavily monthly free credits exhausted.")
    remaining = _budget.key_remaining
    if remaining == 0:
        raise Unavailable("Tavily key allowance exhausted.")
    # Basic search costs one credit. Even a timed-out request may have been billed.
    _budget = replace(_budget, used=_budget.used + 1,
                      key_remaining=None if remaining is None else remaining - 1)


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
    reserve_credit(key)
    response = request("search", key, dict(
        query=query, topic="general", search_depth="basic", auto_parameters=False,
        exclude_domains=list(SOCIAL), max_results=8, include_raw_content="text", include_answer=False,
        include_published_date=True))
    rows = response.get("results")
    if not isinstance(rows, list):
        raise Unavailable("Tavily response did not contain a results list.")
    return [item for row in rows[:8] if (item := normalize(row))]


def search(queries):
    global _budget, _retry_at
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
            except RateLimited as exc:
                _retry_at = time.monotonic() + exc.delay
                raise
            except AccessDenied:
                _budget = None
                raise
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
