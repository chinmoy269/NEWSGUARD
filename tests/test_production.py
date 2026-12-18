"""Run an isolated production configuration with synthetic keys and no provider calls."""
import os
import runpy
import secrets
import unittest
from unittest.mock import patch


class Production(unittest.TestCase):
    origin = "https://news.example.org"

    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, NEWSGUARD_PRODUCTION="1", NEWSGUARD_HOST="news.example.org",
                        NEWSGUARD_SECRET=secrets.token_hex(32), NEWSGUARD_DISK_CACHE="0"):
            cls.app = runpy.run_path("app.py", run_name="app")["app"]

    def setUp(self):
        self.c = self.app.test_client()
        self.headers = {"Origin": self.origin, "X-NewsGuard-Terms":"v1", "X-NewsGuard-Search":"v1"}

    def test_startup(self):
        with patch.dict(os.environ, NEWSGUARD_PRODUCTION="1", NEWSGUARD_HOST="news.example.org",
                        NEWSGUARD_SECRET=""):
            with self.assertRaises(RuntimeError):
                runpy.run_path("app.py", run_name="app")

    def test_headers_and_files(self):
        for path in ["/app.py", "/.env", "/.git/config", "/templates/base.html",
                     "/ml/fake_news_model.pkl", "/static/config.json", "/static/js/check.js.map"]:
            self.assertEqual(self.c.get(path, base_url=self.origin).status_code, 404)
        self.assertEqual(self.c.get("/detect", base_url="http://news.example.org").status_code, 400)
        self.assertEqual(self.c.get("/detect", base_url="https://wrong.example.org").status_code, 400)
        r = self.c.get("/detect", base_url=self.origin)
        self.assertEqual(r.status_code, 200)
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
        self.assertIn("no-store", r.headers["Cache-Control"])
        self.assertNotIn("Access-Control-Allow-Origin", r.headers)
        self.assertIn("max-age=", r.headers["Strict-Transport-Security"])
        for attribute in ("__Host-ng=", "Secure", "HttpOnly", "SameSite=Strict", "Expires="):
            self.assertIn(attribute, r.headers["Set-Cookie"])

    def test_csrf_and_isolation(self):
        r = self.c.get("/detect", base_url=self.origin)
        token = r.data.split(b'name="csrf" value="')[1].split(b'"')[0].decode()
        for client, headers in [(self.c, {}), (self.c, self.headers),
                                (self.app.test_client(), {**self.headers, "X-CSRF-Token": token})]:
            res = client.post("/api/detect", json={}, headers=headers, base_url=self.origin)
            self.assertEqual(res.status_code, 403)
        with patch.dict(self.app.view_functions["api_detect"].__globals__, check_news=lambda q, allow_ai: {"claim":q}):
            res = self.c.post("/api/detect", json={"query":"private text"}, base_url=self.origin,
                              headers={**self.headers, "X-CSRF-Token":token})
            self.assertEqual(res.json["claim"], "private text")
            self.assertNotIn("Set-Cookie", res.headers)
            self.assertIn("no-store", res.headers["Cache-Control"])
        with patch("services.stream.check_news", side_effect=ValueError("invalid")):
            r = self.c.post("/detect/stream", data={"csrf":token, "query":"demo"},
                            headers=self.headers, base_url=self.origin)
            self.assertIn(b"invalid", r.data)

    def test_search_and_validation(self):
        self.assertEqual(self.c.get("/search?q=demo", base_url=self.origin).status_code, 405)
        for path in ["/search", "/news", "/detect/stream"]:
            res = self.c.post(path, base_url=self.origin, headers={"Origin":"https://other.example.org"})
            self.assertEqual(res.status_code, 403)
        with patch("services.discovery.discover", return_value=([], [])):
            r = self.c.post("/search", data={"q":"<private>"}, headers=self.headers, base_url=self.origin)
            self.assertIn(b"&lt;private&gt;", r.data)
            self.assertIn("no-store", r.headers["Cache-Control"])
        r = self.c.post("/search", data={"q":"a"*513000}, headers=self.headers, base_url=self.origin)
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.c.get("/?category=bad", base_url=self.origin).status_code, 400)

    def test_error_privacy_and_client_files(self):
        with patch("services.discovery.discover", side_effect=OSError("sensitive detail")):
            r = self.c.post("/search", data={"q":"demo"}, headers=self.headers, base_url=self.origin)
            self.assertNotIn(b"sensitive detail", r.data)
        from io import BytesIO
        r = self.c.post("/search", data={"q":"demo","file":(BytesIO(b"demo"),"demo.txt")},
                        headers=self.headers, base_url=self.origin)
        self.assertEqual(r.status_code, 400)
        with self.c.get("/static/js/check.js", base_url=self.origin) as asset:
            self.assertEqual(asset.status_code, 200)

    def test_full_slots_recover(self):
        from threading import Event
        from concurrent.futures import ThreadPoolExecutor
        entered = [Event() for _ in range(3)]
        release = Event()

        def wait(parts, rss):
            entered[int(parts[0])].set()
            release.wait(5)
            return [], []

        def submit(n):
            return self.app.test_client().post("/search", data={"q":str(n)},
                headers=self.headers, base_url=self.origin)

        with patch("services.discovery.discover", side_effect=wait), ThreadPoolExecutor(3) as pool:
            jobs = [pool.submit(submit, i) for i in range(3)]
            try:
                self.assertTrue(all(e.wait(2) for e in entered))
                r = submit(0)
                self.assertEqual(r.status_code, 429)
                self.assertIn("Retry-After", r.headers)
                self.assertEqual(self.c.get("/healthz", base_url=self.origin).status_code, 200)
            finally:
                release.set()
            self.assertTrue(all(job.result().status_code == 200 for job in jobs))
            self.assertEqual(submit(0).status_code, 200)

    def test_public_pages_do_not_replay_checker_data(self):
        self.c.get("/detect", base_url=self.origin)
        with patch.dict(self.app.view_functions["home"].__globals__, get_top_headlines=lambda category: []):
            r = self.c.get("/", base_url=self.origin)
            self.assertIn("public", r.headers["Cache-Control"])
            self.assertNotIn("Set-Cookie", r.headers)
            self.assertNotIn(b'name="csrf"', r.data)
        with patch.dict(os.environ, NEWSGUARD_PRODUCTION="1"):
            from services.tavily_search import budget_snapshot
            self.assertEqual(budget_snapshot(), {})
