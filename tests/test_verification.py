import unittest
from unittest.mock import patch

from app import app
from permission_fixture import opted_in
from services.detector_service import check_news
from services.discovery import discover
from services.story_summary import excerpts, summarize, cached_answer


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.lookup = self.enterContext(patch("services.detector_service.discover"))
        self.read = self.enterContext(patch("services.detector_service.read"))

    def check(self, query, *reports, host="news.example"):
        items = [dict(title="Local report", host=host, publisher="Daily", date="",
                      url=f"https://{host}/{i}") for i in range(len(reports))]
        self.lookup.return_value = items, []
        self.read.side_effect = lambda url, bucket: [reports[int(url.split("/")[-1])]]
        return check_news(query, allow_ai=False)

    def test_direct_verdicts(self):
        q = "Kolkata Metro is open."
        opposite = "Kolkata Metro is closed."
        for label, reports in [
            ("Supported", [q]), ("Contradicted", [opposite]),
            ("Mixed evidence", [q, opposite]), ("Unverified", ["New fares announced."]),
            ("No evidence found", []),
        ]:
            with self.subTest(label=label):
                self.assertEqual(self.check(q, *reports)["verdict"], label)
        self.assertEqual(self.check("Is Kolkata Metro open?", opposite)["verdict"], "Contradicted")
        for label in ["False", "Misleading"]:
            denial = f"The claim that Kolkata Metro is open is {label.lower()}."
            self.assertEqual(self.check(q, denial, host="factly.in")["verdict"], label)
            self.assertEqual(self.check(q, denial)["verdict"], "Contradicted")

    def test_partial_in_report(self):
        query = "Kolkata Metro is open and Delhi schools are closed."
        result = self.check(query, "Kolkata Metro is open.", "Delhi schools are open.")
        self.assertEqual(result["verdict"], "Partially true")
        self.assertEqual(result["verdict_sources"], [1, 2])
        with patch("app.check_news", return_value=result):
            html = opted_in(app).post("/detect", data={"query":query}).get_data(as_text=True)
        self.assertLess(html.index("News summary"), html.index("<h2>Verification"))
        self.assertLess(html.index("<h2>Verification"), html.index("Partially true"))
        verification = html.split("<h2>Verification</h2>", 1)[1].split("</section>", 1)[0]
        self.assertNotIn('href="#source-', verification)
        self.assertIn('id="source-2"', html)

    def test_outage(self):
        self.lookup.side_effect = OSError()
        r = opted_in(app).post("/api/detect", json={"query":"Delhi schools"})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json["verdict"], "Search unavailable")


class TopicTests(unittest.TestCase):
    query = "forest fire in India in 2026"

    @patch.dict("os.environ", {"NEWSGUARD_RSS":""})
    @patch("services.discovery.tavily_search.search")
    def test_wildfires(self, lookup):
        texts = ["A house fire damaged homes in India in 2026.",
                 "Mexico recorded many forest fires in 2026.",
                 "India reported wildfires in 2026.",
                 "India reported wildfires in 2026."]
        rows = [dict(title=t, url=f"https://news.example/{i}", extracted=[t])
                for i,t in enumerate(texts)]
        lookup.return_value = rows, []
        result, _ = discover([self.query], lambda *args, **kw: [], checker=True)
        self.assertEqual([r["title"] for r in result], [texts[2]])
        self.assertIn("wildfires in India in 2026", lookup.call_args.args[0])
        sources = [dict(title="Global roundup", date="2026-01-01")]
        records = excerpts(self.query, sources, [texts[:3]])
        self.assertEqual([r["text"] for r in records], [texts[2]])

    @patch("services.story_summary.chat")
    def test_one_rewrite(self, chat):
        cached_answer.cache_clear()
        self.addCleanup(cached_answer.cache_clear)
        line = "India experienced several forest fires in 2026."
        revised = "In 2026, several wildfires affected India."
        chat.side_effect = [dict(status="answer", sentences=[dict(text=t, ids=[1])])
                            for t in (line, revised)]
        result = summarize(self.query, False, [dict(title="India wildfire report", date="")], [[line]])
        self.assertEqual(result["summary"], revised)
        self.assertEqual(chat.call_count, 2)

    @patch("services.story_summary.generate")
    def test_no_copy_or_question(self, model):
        line = "India experienced several forest fires in 2026."
        for text in (line, "Which incident in India in 2026?", "India saw house fires in 2026."):
            model.return_value = [dict(text=text, ids=[1])]
            result = summarize(self.query, False, [dict(title="India wildfire report", date="")], [[line]])
            self.assertNotIn(text, result["summary"])
            self.assertEqual(result["summary_basis"], "Local topic summary")
            self.assertEqual(result["summary_sources"], [1])

    def test_local_trend_requires_direct_scope(self):
        sources = [dict(title="India forest fires in 2026", date="")]
        line = "Forest fires in India rose in early 2026."
        result = summarize(self.query, False, sources, [[line]], allow_ai=False)
        self.assertIn("increase in wildfires in India", result["summary"])
        self.assertNotIn(line, result["summary"])
        result = summarize(self.query, False, sources, [["Forest fires in Mexico rose in 2026."]], allow_ai=False)
        self.assertNotIn("increase", result["summary"])
