import os
import unittest
from unittest.mock import patch

from app import app
from services.story_summary import summarize


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.grant = {"ng_terms":"v1", "ng_search":"v1"}

    def test_missing_or_stale_grants_never_dispatch(self):
        with patch("app.check_news") as check, patch("app.article_preview") as preview, \
                patch("services.stream.check_news") as stream, patch("services.discovery.discover") as discover:
            for path in ("/search", "/news", "/detect", "/detect/stream"):
                for flags in ({}, {"ng_terms":"v1"}, {"ng_search":"v1"}, {"ng_ai":"v1"},
                              {"ng_terms":"v1","ng_search":"old"},
                              {"ng_terms":"v1","ng_search":["v1","no"]}):
                    res = self.client.post(path, data={"q":"demo","query":"demo",**flags})
                    self.assertEqual(res.status_code, 403, path)
            self.assertEqual(self.client.post("/api/detect",json={"query":"demo"}).status_code,403)
            for fn in (check, preview, stream, discover):
                fn.assert_not_called()

    def test_api_ai_is_separate_and_does_not_carry_over(self):
        with patch("app.check_news", return_value={}) as check:
            for ai in ("", "v1", "no", ""):
                h = {"X-NewsGuard-Terms":"v1", "X-NewsGuard-Search":"v1"}
                if ai:
                    h["X-NewsGuard-AI"] = ai
                r = self.client.post("/api/detect",json={"query":"demo"},headers=h)
                self.assertEqual(r.status_code,200)
                check.assert_called_with("demo",allow_ai=ai=="v1")

    def test_stream_preserves_choice(self):
        with patch("services.stream.check_news",side_effect=ValueError("done")) as check:
            for ai in ("v1", ""):
                res = self.client.post("/detect/stream",data={**self.grant,"query":"demo","ng_ai":ai})
                self.assertIn(b"done",res.data)
                self.assertEqual(check.call_args.kwargs["allow_ai"], ai=="v1")

    def test_ai_off_skips_provider_even_with_key(self):
        with patch.dict(os.environ, NEWSGUARD_GEMINI_KEY="test-only"), patch("services.story_summary.generate") as generate:
            summarize("When does Cedar open?", False,
                      [{"title":"Cedar opens", "reason":"Article text checked", "date":""}],
                      [["Cedar opens on Monday after the renovation work was completed."]], allow_ai=False)
            generate.assert_not_called()

    def test_public_and_withdrawn(self):
        with patch("app.get_top_headlines",return_value=[dict(title="Demo",source={},image="https://example.org/img")]):
            page = self.client.get("/").data
            self.assertIn(b'referrerpolicy="no-referrer" src="https://example.org/img"',page)
            self.assertNotIn(b"allow-images", page)
            self.assertNotIn(b"data-photo",page)
            preview = self.client.post("/news", data={**self.grant, "image":"https://example.org/img"})
            self.assertIn(b'referrerpolicy="no-referrer" src="https://example.org/img"', preview.data)
        with patch("services.discovery.discover",return_value=([],[])) as discover:
            self.assertEqual(self.client.post("/search",data={**self.grant,"q":"demo"}).status_code,200)
            self.assertEqual(self.client.post("/search",data={"q":"demo"}).status_code,403)
            self.assertEqual(self.client.get("/search?q=demo").status_code,405)
            discover.assert_called_once()
        for path in ("/privacy","/terms","/detect"):
            self.assertEqual(self.client.get(path).status_code,200)
