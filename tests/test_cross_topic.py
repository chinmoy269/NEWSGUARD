import unittest
from unittest.mock import patch
from services.detector_service import check_news
from services.story_summary import summarize, validate, cached_answer


def ask(q, *texts):
    sources = [dict(title="Local report", date="2026-11-13", reason="Article text checked")
               for text in texts]
    return summarize(q, False, sources, [[text] for text in texts])


@patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "test-key"})
class TopicTests(unittest.TestCase):
    @patch("services.story_summary.generate")
    def test_transport_scope(self, model):
        line = "Flights in Delhi were delayed by fog on 6 May 2026."
        model.return_value = [dict(text="Fog delayed flights in Delhi.", ids=[1])]
        self.assertEqual(ask("Why were flights delayed in Delhi?", line)["summary"], "Fog delayed flights in Delhi.")
        model.reset_mock()
        for city, date in [("Mumbai", "6 May"), ("Delhi", "8 May")]:
            self.assertEqual(ask(f"Why were flights delayed in {city} on {date}?", line)["summary_sources"], [])
        model.assert_not_called()
        model.return_value = [dict(text="Fog delayed flights in Delhi.", ids=[1])]
        result = ask("Why were flights delayed in Delhi on 6 May 2026?", line)
        self.assertIn("Gemini", result["summary_basis"])

    @patch("services.story_summary.generate")
    def test_conflict_and_speculation(self, model):
        for q, rows in [
            ("When will the Harbor bridge open?", ["The Harbor bridge will open on 8 May 2027.",
                                                   "The Harbor bridge will open on 9 May 2027."]),
            ("স্কুল কি বন্ধ থাকবে?", ["কলকাতায় স্কুল বন্ধ থাকবে।", "কলকাতায় স্কুল বন্ধ থাকবে না।"]),
        ]:
            r = ask(q, *rows)
            self.assertEqual(r["summary_basis"], "Different accounts")
            self.assertEqual(r["summary_sources"], [1, 2])
        line = "Analysts say Acme could acquire Northwind."
        self.assertIn("possibilities", ask("Did Acme acquire Northwind?", line)["summary_basis"])
        with self.assertRaises(ValueError):
            validate([dict(text="Acme acquired Northwind.", ids=[1])], [dict(text=line)])
        model.assert_not_called()

    @patch("services.story_summary.chat")
    def test_model_abstention(self, chat):
        cached_answer.cache_clear()
        chat.return_value = dict(status="insufficient", sentences=[])
        result = ask("Who won the science prize?", "The science prize finalists were announced on Monday.")
        self.assertIn("do not establish", result["summary_basis"])
        chat.return_value = dict(status="clarify", sentences=[])
        self.assertEqual(ask("Who won the science prize?", "The science prize has two categories.")["summary_basis"],
                         "Insufficient evidence · Reports do not establish the answer")

    @patch("services.story_summary.generate")
    def test_editions(self, model):
        rows = ["Riverside season 2 premieres on Monday.", "Riverside season 3 premieres on Sunday."]
        self.assertEqual(ask("When does Riverside premiere?", *rows)["summary_basis"], "Insufficient evidence")
        model.assert_not_called()
        model.return_value = [dict(text="Sunday marks the premiere of Riverside season 3.", ids=[1])]
        self.assertEqual(ask("When does Riverside season 3 premiere?", *rows)["summary_sources"], [2])

    @patch("services.detector_service.discover")
    @patch("services.detector_service.read")
    @patch("services.story_summary.generate")
    def test_second_batch(self, model, read, discover):
        discover.return_value = ([dict(host="example.org", title="Library closure", date="",
                                       publisher="Local", url=f"https://example.org/{i}") for i in range(18)], [])
        read.side_effect = lambda url, bucket: ["The library closed because a pipe burst."] if url.endswith("/9") else []
        model.return_value = [dict(text="A burst pipe closed the library.", ids=[1])]
        r = check_news("Why did the library close?")
        self.assertEqual(read.call_count, 16)
        self.assertEqual(r["summary_sources"], [10])
