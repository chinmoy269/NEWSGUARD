import unittest
from datetime import date
from unittest.mock import patch

from app import app
from permission_fixture import opted_in
from services.answers import age_answer, profile_birth
from bs4 import BeautifulSoup
from services.detector_service import sentences


class PreciseAnswers(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(app.config, TESTING=True))
        self.client = opted_in(app)
        self.rows = {}
        self.enterContext(patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": ""}))
        self.enterContext(patch("services.detector_service.read",
                                side_effect=lambda url, bucket: self.rows[url]))
        self.lookup = self.enterContext(patch("services.detector_service.discover"))

    def ask(self, query, *passages):
        items = []
        for i, passage in enumerate(passages):
            host = f"source{i}.example"
            url = f"https://{host}/story"
            self.rows[url] = [passage]
            items.append(dict(host=host, url=url, publisher=host, title="Report", date=""))
        self.lookup.return_value = (items, [])
        response = self.client.post("/api/detect", json=dict(query=query))
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_age_uses_birthday_and_cites_right_person(self):
        for query in ["virat kohli age", "How old is Virat Kohli?", "What is Virat Kohli's age?"]:
            with self.subTest(query=query):
                r = self.ask(query, "Another Player was born on 4 July 1982.",
                             "Virat Kohli was born on November 5, 1988 in Delhi.")
                self.assertIn("years old", r["summary"])
                self.assertEqual(r["summary_sources"], [2])
                self.assertIn("date of birth", self.lookup.call_args.args[0][1])
        for day, age in [(4, 37), (5, 38)]:
            result = age_answer("virat kohli", [dict(title="Virat Kohli")],
                                [["Virat Kohli (born 5 November 1988) is a cricketer."]],
                                date(2026, 11, day))
            self.assertIn(f"{age} years old", result["summary"])

    def test_no_guess_from_conflicting_or_partial_dates(self):
        r = self.ask("Virat Kohli age", "Virat Kohli was born in 1988.")
        self.assertEqual(r["summary_basis"], "Insufficient evidence")
        r = self.ask("Virat Kohli age", "Virat Kohli was born on 5 November 1988.",
                     "Virat Kohli was born on 6 November 1988.")
        self.assertEqual(r["summary_basis"], "Different accounts")
        self.assertNotIn("years old", r["summary"])

    def test_profile_field_and_rendered_citation(self):
        page = BeautifulSoup("<h1>Virat Kohli</h1><dl><dt>Born</dt><dd>5 Nov 1988</dd></dl>", "html.parser")
        r = self.ask("Virat Kohli age", *profile_birth(page))
        self.assertEqual(r["summary_basis"], "Calculated age")
        response = self.client.post("/detect", data={"query": "Virat Kohli age"})
        self.assertIn(b"years old", response.data)
        self.assertIn(b'href="#source-1"', response.data)

    def test_news_explanation_preserves_verdict(self):
        with patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "test"}), \
                patch("services.story_summary.generate",
                      return_value=[dict(text="The closure followed a pipe failure.", ids=[1,2])]):
            r = self.ask("The library closed.", "The library closed. A pipe failure caused the closure.")
            self.assertEqual("Supported", r["verdict"])
            self.assertNotIn("Supported.", r["summary"])
            self.assertIn("pipe failure", r["summary"])
            self.assertEqual(r["summary_sources"], [1])

    def test_denial_and_disagreement(self):
        claim = "Kolkata Metro is open."
        q = "Is it true that Kolkata Metro is open?"
        denial = claim + " This claim is not true."
        r = self.ask(q, denial)
        self.assertEqual(r["claims"][0]["label"], "Contradicted")
        self.assertEqual("Contradicted", r["verdict"])
        self.assertEqual(r["verdict_sources"], [1])
        self.assertEqual(self.ask(q, claim, denial)["claims"][0]["label"], "Mixed")
        self.assertIn("Unverified", self.ask(q, "Kolkata Metro announced new fares.")["verdict"])
        self.assertIn("Supported", self.ask(claim + " True or false?", claim)["verdict"])

    def test_dates_and_abbreviations(self):
        r = self.ask("Kolkata Metro starts on 5 May.", "Kolkata Metro starts on 05 May.")
        self.assertEqual(r["supported"], 1)
        q = "Kolkata Metro opens at 9 a.m. on Sunday."
        r = self.ask(q, q.replace("Sunday", "Monday"))
        self.assertEqual(r["claims"][0]["text"], q)
        self.assertEqual(r["supported"], 0)
        self.assertEqual(len(sentences("Dr. Sen arrived on Dec. 22, 2026.")), 1)

    def test_scheduled_activity_delay(self):
        claim = "The board delayed the meeting."
        self.assertEqual(self.ask(claim, "The board postponed the meeting.")["supported"], 1)
        self.assertEqual(self.ask(claim, "The board cancelled the meeting.")["supported"], 0)
        self.assertEqual(self.ask("Traffic delayed trains.", "Traffic postponed trains.")["supported"], 0)

    def test_no_unrelated_passage_when_question_unanswered(self):
        text = "Cedar library opens a new reading room."
        for key in ("", "test"):
            with patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": key}), \
                    patch("services.story_summary.generate", return_value=[dict(text=text, ids=[1,2])]):
                result = self.ask("When does Cedar library open?", text)
                self.assertNotIn("reading room", result["summary"])
                self.assertFalse(result["summary_sources"])
