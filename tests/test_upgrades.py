import json
import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
from app import app
from permission_fixture import opted_in
from services import cache, detector_service as detector, evidence, retrieval
from services.discovery import discover


def row(n):
    return dict(title="Kolkata schools are closed", date="2026-01-01",
                host=f"{n}.example.org", url=f"https://{n}.example.org/news",
                time=1767225600, publisher=f"Paper {n}")


@patch.dict(os.environ, {"NEWSGUARD_GEMINI_KEY":"", "NEWSGUARD_EMBEDDINGS":"",
                         "NEWSGUARD_RSS":"", "NEWSGUARD_DISK_CACHE":""})
class Upgrades(unittest.TestCase):
    def test_provenance(self):
        self.assertEqual(evidence.source_type("pib.gov.in"), "Government domain")
        self.assertEqual(evidence.source_type("notaltnews.in"), "Other domain")
        self.assertEqual(evidence.source_type("www.altnews.in"), "Fact-check publisher")
        self.assertEqual(evidence.canonical_url("https://www.site.in/a?utm_source=x&id=3"),
                         evidence.canonical_url("https://site.in/a?id=3#section"))

    @patch("services.detector_service.discover", return_value=([row(1),row(2)], []))
    @patch("services.detector_service.read", return_value=["Kolkata schools are closed.",
           "The board issued a circular for local schools after torrential rainfall disrupted train services across the city on Monday morning."])
    def test_copies(self, read, lookup):
        result = detector.check_news("কলকাতা স্কুল বন্ধ আছে।")
        self.assertEqual(result["coverage"], 100)
        self.assertEqual(result["distinct_domains"], 1)
        self.assertEqual(result["sources"][1]["duplicate_of"], 1)
        self.assertEqual(len(result["timeline"]), 2)

    @patch("services.detector_service.discover", return_value=([row(1)], []))
    @patch("services.detector_service.read", return_value=["Kolkata schools are open."])
    def test_stream(self, read, lookup):
        response = opted_in(app).post("/detect/stream", data={"query":"कोलकाता स्कूल बंद हैं।"})
        events = list(map(json.loads, response.data.splitlines()))
        self.assertEqual(len(events[0]["links"]), 1)
        self.assertIn("Contradicted", events[-1]["html"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(opted_in(app).post("/detect/stream").status_code, 400)

    def test_cache(self):
        with TemporaryDirectory() as tmp, patch.object(cache,"__file__",str(Path(tmp)/"services"/"cache.py")):
            with patch.dict(os.environ, {"NEWSGUARD_DISK_CACHE":"1"}):
                cache.pages("test", 1, ["story"])
                self.assertEqual(cache.pages("test", 1), ["story"])
                self.assertIsNone(cache.pages("test", 2))

    @patch("services.discovery.tavily_search.search", return_value=([], []))
    def test_fact_check_query(self, search):
        discover(["Viral river bridge claim"], lambda *a, **kw: [], checker=True)
        self.assertTrue(any("fact check" in q for q in search.call_args.args[0]))

    def test_absent_models(self):
        notes = []
        with patch.dict(os.environ, {"NEWSGUARD_EMBEDDINGS":"missing-local-model"}):
            result = retrieval.retrieve("school", [], [{"reason":"Article text checked"}],
                                        [["Schools are open."]], detector.sentences, notes)
        self.assertEqual(result, [])
        self.assertTrue(notes)

    def test_negative_cases(self):
        for text in ("Delhi schools are closed.", "Kolkata schools may be closed.",
                     "Kolkata schools were closed.", "Kolkata schools are closed in 2024."):
            self.assertFalse(detector.evidence("Kolkata schools are closed.", "", [text]))

    def test_specific_paraphrase(self):
        self.assertIn("Supported", detector.evidence("The board called off exams.", "",
                                                      ["The board cancelled exams."]))


    def test_cross_origin(self):
        client = opted_in(app)
        response = client.post("/api/detect", json={"query":"News"}, headers={"Origin":"https://other.example"})
        self.assertEqual(response.status_code, 403)

    def test_budget_guard(self):
        from collections import deque
        from time import monotonic
        with patch("app._recent", deque([monotonic()]*60)), patch.dict(app.config, TESTING=False):
            self.assertEqual(opted_in(app).post("/detect/stream",data={"query":"News"}).status_code, 429)

    def test_sparse(self):
        sample = [{"reason":"Article text checked"}, {"reason":"Headline only"}]
        rows = [["River bridge is closed for repairs."], ["River bridge repairs start tomorrow."]]
        suggestions = retrieval.retrieve("River bridge repairs", [], sample, rows, detector.sentences, [])
        self.assertEqual([r["number"] for r in suggestions], [1])
