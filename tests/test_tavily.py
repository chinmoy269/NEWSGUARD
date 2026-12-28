from concurrent.futures import ThreadPoolExecutor
import json
import unittest
from unittest.mock import MagicMock, patch

import requests
from app import app
from permission_fixture import opted_in
from services import tavily_search as t


def usage(**changes):
    account = dict(current_plan="Researcher", plan_usage=0, plan_limit=1000, paygo_limit=0)
    account.update(changes)
    return {"account": account}


def result(text=None, title="River bridge repairs"):
    return dict(url="https://example.org/report", title=title, raw_content=text,
                content="THIS SNIPPET MUST NEVER BECOME EVIDENCE", score=1)


@patch.dict("os.environ", {"TAVILY_API_KEY": "fake-test-key", "NEWSGUARD_GEMINI_KEY": "",
                           "NEWSGUARD_RSS": ""})
class TavilyTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(t, "_budget", None))
        self.enterContext(patch.object(t, "_retry_at", 0.0))
        self.client = opted_in(app)
        t.cached.cache_clear()
        self.addCleanup(t.cached.cache_clear)
        for name in ("services.discovery.gnews", "services.detector_service.search_google_news_rss",
                     "services.detector_service.read"):
            mock = patch(name, return_value=[])
            setattr(self, name.split(".")[-1], mock.start())
            self.addCleanup(mock.stop)

    @patch("services.tavily_search.requests.request")
    def test_transport(self, http):
        def reply(data):
            r = MagicMock()
            r.__enter__.return_value = r
            r.status_code = 200
            r.iter_content.return_value = [json.dumps(data).encode()]
            return r
        http.side_effect = [reply(usage()), reply(dict(results=[result("Repairs continue on the bridge.")]))]
        rows, _ = t.search(["bridge"])
        self.assertTrue(rows[0]["extracted"])
        preflight, call = http.call_args_list
        self.assertEqual(preflight.args, ("GET", "https://api.tavily.com/usage"))
        self.assertEqual(call.args, ("POST", "https://api.tavily.com/search"))
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer fake-test-key")
        self.assertFalse(call.kwargs["allow_redirects"])
        payload = call.kwargs["json"]
        self.assertFalse(payload["auto_parameters"])
        self.assertFalse(payload["include_answer"])
        self.assertEqual(payload["search_depth"], "basic")
        self.assertEqual(payload["include_raw_content"], "text")

    @patch("services.tavily_search.time.time", return_value=1800000000)
    @patch("services.tavily_search.request")
    def test_both_routes_and_cache(self, request, clock):
        request.side_effect = [usage(), dict(results=[result("The River bridge closed for repairs.")])]
        data = dict(query="Why did the River bridge close?")
        self.enterContext(patch("services.story_summary.generate", return_value=[
            dict(text="The closure allowed repairs to the River bridge.", ids=[1])]))
        r = self.client.post("/api/detect", json=data).json
        self.assertEqual(r["summary_sources"], [1])
        self.assertIn("repairs", r["summary"])
        page = self.client.post("/detect", data=data).data
        self.assertIn(b"#source-1", page)
        self.assertIn(b"Page text", page)
        # The consent dialog identifies processors. The actual report must stay provider-neutral.
        self.assertNotIn(b"Tavily", page.split(b'<div id="report">', 1)[1])
        self.assertNotIn(b"fake-test-key", page)
        self.assertEqual(request.call_count, 2)
        self.gnews.assert_not_called()
        self.search_google_news_rss.assert_not_called()
        self.read.assert_not_called()

    @patch("services.tavily_search.request")
    def test_budget_and_partial_success(self, request):
        for data in [{}, usage(plan_usage=1000), usage(current_plan="Paid"),
                     usage(paygo_limit=20), usage(plan_usage=None),
                     dict(usage(), key=dict(usage=5, limit=5))]:
            request.reset_mock()
            request.return_value = data
            self.assertFalse(t.search(["one"])[0])
            self.assertEqual(request.call_count, 1)
        request.reset_mock()
        request.side_effect = [usage(plan_usage=999), dict(results=[result()])]
        rows, notices = t.search(["one", "two", "three"])
        self.assertEqual(len(rows), 1)
        self.assertIn("exhausted", " ".join(notices))
        self.assertEqual([c.args[0] for c in request.call_args_list], ["usage", "search"])

    @patch("services.tavily_search.request")
    def test_one_check_covers_distinct_queries_and_cache_hits(self, request):
        request.side_effect = lambda path, *args: usage(plan_usage=20) if path == "usage" else dict(results=[result()])
        with patch.object(t.time, "time", return_value=1800000000):
            for i in range(12):
                self.assertTrue(t.search([str(i)])[0])
            self.assertTrue(t.search(["0"])[0])
        self.assertEqual([c.args[0] for c in request.call_args_list], ["usage"] + ["search"] * 12)
        self.assertEqual(t.budget_snapshot()["used"], 32)
        self.assertNotIn("fake-test-key", str(t.budget_snapshot()))

    @patch("services.tavily_search.request")
    def test_expiry_requires_fresh_confirmation(self, request):
        request.side_effect = [usage(), dict(results=[result()]), dict(results=[result()]),
                               t.Unavailable("offline"), usage(current_plan="paid")]
        with patch.object(t.time, "monotonic", return_value=100) as clock:
            self.assertTrue(t.search(["a"])[0])
            clock.return_value = 699
            self.assertTrue(t.search(["b"])[0])
            clock.return_value = 700
            self.assertIsNone(t.budget_snapshot())
            self.assertFalse(t.search(["c"])[0])
            self.assertFalse(t.search(["d"])[0])
        self.assertEqual([c.args[0] for c in request.call_args_list],
                         ["usage", "search", "search", "usage", "usage"])

    @patch("services.tavily_search.request")
    def test_key_limit_and_rotation(self, request):
        request.side_effect = [dict(usage(), key=dict(usage=4, limit=5)), dict(results=[result()]),
                               usage(paygo_limit=10)]
        rows, notices = t.search(["a", "b"])
        self.assertEqual(len(rows), 1)
        self.assertIn("key allowance exhausted", notices[0])
        with patch.dict("os.environ", {"TAVILY_API_KEY": "another-test-key"}):
            self.assertIsNone(t.budget_snapshot())
            self.assertFalse(t.search(["a"])[0])
        self.assertEqual([c.args[0] for c in request.call_args_list], ["usage", "search", "usage"])

    @patch("services.tavily_search.request")
    def test_timeout_still_reserves_last_credit(self, request):
        request.side_effect = [usage(plan_usage=999), t.Unavailable("timeout")]
        self.assertFalse(t.search(["a"])[0])
        self.assertIn("exhausted", t.search(["b"])[1][0])
        self.assertEqual(request.call_count, 2)

    @patch("services.tavily_search.request")
    def test_concurrent_last_credit_and_next_window(self, request):
        request.side_effect = [usage(plan_usage=999), dict(results=[result()]),
                               usage(plan_usage=0), dict(results=[result()])]
        with patch.object(t.time, "monotonic", return_value=100) as clock:
            with ThreadPoolExecutor(max_workers=4) as workers:
                replies = list(workers.map(t.search, [["a"], ["b"], ["c"], ["d"]]))
            self.assertEqual(sum(bool(rows) for rows, _ in replies), 1)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(t.budget_snapshot()["used"], 1000)
            clock.return_value = 700
            self.assertTrue(t.search(["new"])[0])
            self.assertEqual(t.budget_snapshot()["used"], 1)
        self.assertEqual([c.args[0] for c in request.call_args_list],
                         ["usage", "search", "usage", "search"])

    @patch("services.tavily_search.request")
    def test_usage_rate_limit_does_not_allow_an_unchecked_search(self, request):
        request.side_effect = [t.RateLimited("usage", None), usage(), dict(results=[result()])]
        with patch.object(t.time, "monotonic", return_value=100) as clock:
            self.assertIn("429", t.search(["a"])[1][0])
            clock.return_value = 699
            self.assertIn("429", t.search(["b"])[1][0])
            self.assertIsNone(t.budget_snapshot())
            self.assertEqual(request.call_count, 1)
            clock.return_value = 700
            self.assertTrue(t.search(["c"])[0])
        self.assertEqual([c.args[0] for c in request.call_args_list], ["usage", "usage", "search"])

    @patch("services.tavily_search.request")
    def test_denial_invalidates_allowance(self, request):
        request.side_effect = [usage(), t.AccessDenied("blocked"), usage(plan_usage=1000)]
        self.assertFalse(t.search(["a"])[0])
        self.assertIsNone(t.budget_snapshot())
        self.assertFalse(t.search(["b"])[0])
        self.assertEqual(request.call_args.args[0], "usage")

    @patch("services.tavily_search.request")
    def test_rate_limit_respects_retry_after_and_keeps_cached_results(self, request):
        request.side_effect = [usage(), dict(results=[result()]), t.RateLimited("search", "30"),
                               dict(results=[result()])]
        with patch.object(t.time, "monotonic", return_value=100) as clock:
            self.assertTrue(t.search(["first"])[0])
            self.assertIn("429", t.search(["second"])[1][0])
            clock.return_value = 129
            self.assertTrue(t.search(["first"])[0])
            self.assertIn("429", t.search(["third"])[1][0])
            self.assertEqual(request.call_count, 3)
            clock.return_value = 130
            self.assertTrue(t.search(["third"])[0])
        self.assertEqual(t.RateLimited("usage", None).delay, 600)

    @patch("services.tavily_search.requests.request")
    def test_errors_and_fallback(self, http):
        for code in (401, 403, 429, 432, 500, 302):
            t._retry_at = 0
            http.return_value.__enter__.return_value.status_code = code
            r = self.client.post("/api/detect", json=dict(query="River bridge")).json
            self.assertIn("RSS fallback", " ".join(r["notices"]))
            self.assertNotIn("fake-test-key", str(r))
        http.side_effect = requests.Timeout("fake-test-key")
        self.assertEqual(t.search(["x"])[1], ["Tavily timed out."])
        self.gnews.assert_not_called()

    @patch("services.tavily_search.request")
    def test_claim_requires_direct_page(self, request):
        text = "River bridge will close on Friday."
        request.side_effect = lambda path, *args: usage() if path=="usage" else dict(results=[result(text)])
        ask = lambda: self.client.post("/api/detect", json=dict(query=text)).json
        self.assertEqual(ask()["supported"], 0)
        self.read.return_value = [text]
        self.assertEqual(ask()["supported"], 1)

    @patch("services.tavily_search.request")
    def test_bengali_and_missing_text(self, request):
        request.side_effect = lambda path, *args: usage() if path=="usage" else dict(
            results=[result(None, "কলকাতা মেট্রো")])
        r = self.client.post("/api/detect", json=dict(query="কলকাতা মেট্রো")).json
        self.assertEqual(r["summary_basis"], "Headline only")
        self.assertNotIn("SNIPPET", str(r))
        self.assertEqual([c.args[2]["query"] for c in request.call_args_list if c.args[0]=="search"],
                         ["কলকাতা মেট্রো", "kolkata metro"])
        self.assertEqual(len(r["sources"]), 1)

    @patch("services.tavily_search.request")
    def test_bad_data_and_cap(self, request):
        request.side_effect = [usage(), dict(results=None)]
        self.assertIn("results list", t.search(["bad"])[1][0])
        request.side_effect = [dict(results=[])] * 2
        self.assertFalse(t.search(["a","a","b","c"])[0])
        self.assertEqual([c.args[0] for c in request.call_args_list], ["usage", "search", "search", "search"])
        for url in ("javascript:alert(1)", "http://127.0.0.1", "https://user:pass@example.org", "http://["):
            self.assertIsNone(t.normalize(dict(url=url, title="sample")))
        self.assertFalse(t.normalize(result("River bridge repairs"))["extracted"])

    @patch("services.tavily_search.request")
    @patch("services.story_summary.generate")
    @patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "test-key"})
    def test_multisource_model_and_homepage_isolation(self, model, request):
        rows = [result("River bridge repairs start Monday."),
                dict(result("River bridge repairs will take a week."), url="https://daily.example/repairs")]
        request.side_effect = [usage(), dict(results=rows)]
        model.return_value = [dict(text="River bridge repairs start Monday and will take a week.", ids=[1,2])]
        r = self.client.post("/api/detect", json=dict(query="When do River bridge repairs start?")).json
        self.assertIn("Gemini", r["summary_basis"])
        self.assertEqual(r["summary_sources"], [1,2])
        self.assertEqual(request.call_args.args[2]["query"], "When do River bridge repairs start?")
        with patch("services.news_api.search_google_news_rss", return_value=[]), patch("services.news_api.GNEWS_API_KEY","test"):
            self.assertEqual(self.client.post("/search", data={"q": "roads"}).status_code, 200)
        self.gnews.assert_called()
        self.assertEqual(request.call_count, 2)

    @patch("services.tavily_search.request")
    def test_missing_key(self, request):
        with patch.dict("os.environ", {"TAVILY_API_KEY":""}):
            r = self.client.post("/api/detect", json=dict(query="River bridge")).json
        self.assertIn("TAVILY_API_KEY", " ".join(r["notices"]))
        request.assert_not_called()
        self.gnews.assert_not_called()
