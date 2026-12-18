"""Offline WSGI burst exercise. Never connects to a server or a paid provider."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
import secrets
import time
from unittest.mock import patch

ORIGIN = "https://news.example.org"


def simulate(parts, rss):
    time.sleep(.1)
    return [], []


def main():
    os.environ.update(NEWSGUARD_PRODUCTION="1", NEWSGUARD_HOST="news.example.org",
                      NEWSGUARD_SECRET=secrets.token_hex(32), NEWSGUARD_DISK_CACHE="0")
    from wsgi import app

    def exercise(path):
        client = app.test_client()
        if path == "/":
            response = client.get(path, base_url=ORIGIN)
            assert "Set-Cookie" not in response.headers and "public" in response.cache_control
        else:
            response = client.post(path, data={"q":"demo", "ng_terms":"v1", "ng_search":"v1"}, base_url=ORIGIN, headers={"Origin":ORIGIN})
            assert "no-store" in response.cache_control
            if response.status_code == 429:
                assert response.headers["Retry-After"]
        response.close()
        return response.status_code

    with patch("app.get_top_headlines", return_value=[dict(title="Sample", source={}, url="")] * 10), \
            patch("services.discovery.discover", side_effect=simulate), ThreadPoolExecutor(64) as pool:
        for path in ("/", "/search"):
            started = time.monotonic()
            results = Counter(pool.map(exercise, [path] * 2000))
            print(path, dict(results), round(time.monotonic()-started, 2), "seconds")
            assert results[200] and not set(results) - {200, 429}
            assert (results[429] > 0) == (path == "/search")
        assert exercise("/search") == 200
        print("Recovery passed")


if __name__ == "__main__":
    main()
