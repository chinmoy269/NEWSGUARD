from datetime import date
import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup

from app import app
from permission_fixture import opted_in
from services.detector_service import check_news, evidence
from services.discovery import discover, news_index
from services.story_summary import Rejected, resolve_time, validate


QUERY = "Nodia truck accident driver was encountered by police or not"
REPORT = ("The truck driver held over a school van crash in Nadia was killed in police firing on Friday "
          "after he allegedly tried to escape, an officer said.")


class RecentReports(unittest.TestCase):
    def setUp(self):
        self.lookup = self.enterContext(patch("services.detector_service.discover"))
        self.read = self.enterContext(patch("services.detector_service.read", return_value=[REPORT]))
        self.lookup.return_value = ([dict(title="Driver dies in alleged police firing", date="",
                                         host="local.example", publisher="Local", url="https://local.example/items")], [])

    def test_outcome_not_inferred_from_the_crash(self):
        for line in ["The truck driver was arrested by police over the Nadia crash.",
                     "The van driver died after the accident with a truck in Nadia, police said.",
                     "Police shot a pedestrian near the truck driver after the Nadia crash.",
                     "The truck driver shot a police officer after the Nadia accident.",
                     "Police denied that the truck driver was killed in a police encounter after the Nadia crash.",
                     REPORT.replace("Nadia", "Noida")]:
            with self.subTest(line=line):
                self.read.return_value = [line]
                result = check_news(QUERY, allow_ai=False)
                self.assertFalse(result["summary_sources"])
                self.assertEqual(result["supported"], 0)
                self.assertNotIn("fatally shot", result["summary"])
        self.read.return_value = []
        self.lookup.return_value[0][0].update(title=REPORT, extracted=[REPORT])
        self.assertEqual(check_news(QUERY, allow_ai=False)["supported"], 0)

    @patch("services.story_summary.generate")
    def test_outcome_and_separate_passage(self, generate):
        generate.return_value = [dict(text="Police fatally shot the truck driver in Nadia on Friday.", ids=[1])]
        for q in [QUERY, "Was the truck driver in the Nadia accident killed in a police encounter?",
                  "Did police shoot the lorry driver involved in the Nadia crash?"]:
            with self.subTest(q=q):
                result = check_news(q, allow_ai=True)
                # Questions use the same factual-coverage policy as other topics.
                self.assertEqual(result["search_type"], "Factual question")
                self.assertEqual(result["verdict"], "Relevant coverage found")
                self.assertEqual(result["claims"], [])
                self.assertEqual(result["verdict_sources"], [1])
                self.assertIn("fatally shot", result["summary"])
                self.assertNotIn(REPORT, result["summary"])
                self.assertEqual(result["sources"][0]["summary_quotes"], [REPORT])
        with patch("app.check_news", return_value=result):
            response = opted_in(app).post("/detect", data=dict(query=q))
        page = BeautifulSoup(response.data, "html.parser")
        self.assertEqual(page.select_one(".summary-text").get_text(), result["summary"])
        self.assertEqual(page.select_one(".summary-passages blockquote").get_text(), REPORT)
        self.assertFalse(page.select(".summary-text a, .verdict a, .claims a"))

    @patch("services.story_summary.generate")
    def test_background_stays_with_the_actual_question(self, generate):
        self.lookup.return_value[0][0]["title"] = "Local report"
        for query, report, summary in [
            ("in Nadia truck accident case where students got died and injured.\n"
             "is the TRUCK driver got encountered by police", REPORT,
             "Police fatally shot the truck driver in Nadia on Friday."),
            ("A new terminal opened in Dublin.\nWho designed the terminal?",
             "The new terminal in Dublin was designed by Mira Walsh.",
             "Mira Walsh was the designer of the Dublin terminal."),
        ]:
            with self.subTest(query=query):
                self.read.return_value = [report]
                generate.return_value = [dict(text=summary, ids=[1])]
                result = check_news(query)
                self.assertEqual(result["claim"], query)
                self.assertEqual(result["claims"], [])
                self.assertEqual(generate.call_args.args[0], query)
                self.assertEqual(result["summary"], summary)
                self.assertEqual(result["summary_sources"], [1])
                self.assertNotIn("injured", result["summary"])

    @patch("services.story_summary.generate")
    def test_focused_summary(self, model):
        self.read.return_value = ["The driver was arrested following the Nadia crash.", REPORT]
        model.return_value = [dict(text="On Friday police fatally shot the truck driver in Nadia.", ids=[1]),
                              dict(text="Police said he tried to escape.", ids=[1])]
        result = check_news(QUERY, allow_ai=True)
        self.assertEqual(result["summary_basis"].split()[0], "Gemini")
        self.assertIn("Police said", result["summary"])
        self.assertEqual(result["sources"][0]["summary_quotes"], [REPORT])
        with self.assertRaises(Rejected):
            validate([dict(text="He tried to escape.", ids=[1])], [dict(text=REPORT)])

    def test_dates_and_active_passive(self):
        query = resolve_time("The bridge was opened by the council two days ago.", date(2027, 1, 1))
        self.assertIn("30 Dec 2026", query)
        self.assertIn("Supported", evidence(query, "", ["On December 30, 2026, the council opened the bridge."]))
        self.assertFalse(evidence(query, "", ["On December 31, 2026, the council opened the bridge."]))
        self.assertFalse(evidence("Police arrested the man.", "", ["The police were arrested by the man."]))

    @patch.dict("os.environ", {"NEWSGUARD_RSS": ""})
    @patch("services.discovery.tavily_search.search", return_value=([dict(
        title="Unrelated accident", url="https://example.org/a", extracted=[])], []))
    @patch("services.discovery.requests.get")
    def test_discovery_uses_public_index_without_sharing_query(self, get, search):
        news_index.cache_clear()
        self.addCleanup(news_index.cache_clear)
        response = get.return_value.__enter__.return_value
        response.status_code = 200
        response.raw.read.return_value = b"""<urlset xmlns:news="urn:news">
        <url><loc>https://indianexpress.com/story/</loc><news:news>
        <news:title>Truck driver killed in police firing following Nadia crash</news:title>
        </news:news></url><url><loc>https://other.example/story/</loc>
        <news:title>Truck driver killed in police firing following Nadia crash</news:title></url></urlset>"""
        rows, _ = discover([QUERY], lambda *a: [], checker=True)
        self.assertEqual([r["url"] for r in rows], ["https://indianexpress.com/story/"])
        self.assertIn(QUERY, search.call_args.args[0])
        self.assertNotIn("Nadia", str(search.call_args_list))
        self.assertNotIn("Nadia", str(get.call_args_list))
