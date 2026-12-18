import unittest
from unittest.mock import patch

from app import app
from permission_fixture import opted_in
from services.story_summary import summarize


@patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": ""})
class SummaryTests(unittest.TestCase):
    def test_article_digest(self):
        story = ("Kolkata Metro will run extra trains on Sunday. "
                 "The last train leaves at 11 pm. Tickets will cost the usual fare. "
                 "The operator denied reports of a fare increase.")
        result = summarize(story, True, [], [])
        text, basis, ref = result["summary"], result["summary_basis"], result["summary_source"]
        self.assertIn("extra trains", text)
        self.assertIn("denied", text)
        self.assertLess(len(text), len(story))
        self.assertIn("Unverified", basis)
        self.assertIsNone(ref)

    @patch("services.detector_service.read")
    @patch("services.detector_service.discover")
    def test_keywords_read_story_without_scoring_it(self, discover, read):
        discover.return_value = ([dict(title="বিগ বস বাংলা ফিরছে", host="example.org",
                                       publisher="Daily", date="", url="https://example.org/story")], [])
        read.return_value = ["বিগ বস বাংলা ফিরছে। প্রথম পর্ব রবিবার রাত আটটায় দেখানো হবে।"]
        client = opted_in(app)
        data = dict(query="Bigg Boss Bangla")
        result = client.post("/api/detect", json=data).json
        self.assertIn("রবিবার", result["summary"])
        self.assertEqual(result["summary_source"], 1)
        self.assertEqual(result["claims"], [])
        html = client.post("/detect", data=data).get_data(as_text=True)
        self.assertLess(html.index("রবিবার"), html.index("<h2>Verification"))
        read.return_value = []
        self.assertIn("Headline only", client.post("/api/detect", json=data).json["summary_basis"])

    def test_no_evidence(self):
        self.assertIn("enough detail", summarize("Metro schedule", False, [], [])["summary"])
        claim = "Kolkata Metro will not close on Friday."
        self.assertEqual(summarize(claim, True, [], [])["summary"], claim)

    @patch("services.story_summary.generate")
    def test_question_and_multiple_sources(self, model):
        sources = [dict(title="Metro delay", date=""), dict(title="Metro repair", date="")]
        bodies = [["Metro trains stopped because a cable failed."], ["Metro crews replaced the cable."]]
        question = "Why did Metro trains stop and what happened next?"
        with patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "test-key"}):
            model.return_value = [dict(text="A cable failed and crews replaced it.", ids=[1,2])]
            result = summarize(question, False, sources, bodies)
            self.assertEqual(model.call_args.args[0], question)
            self.assertEqual(result["summary_sources"], [1,2])
            self.assertEqual(result["summary"], model.return_value[0]["text"])
            for bad in [dict(text="Yes", ids=[99]), dict(text="Delay of 90 minutes.", ids=[1]),
                        dict(text="word "*501, ids=[1])]:
                model.return_value = [bad]
                result = summarize(question, False, sources, bodies)
                self.assertIn("failed validation", result["summary_basis"])
                self.assertLessEqual(len(result["summary"].split()),500)

    def test_wrong_year_and_swapped_month(self):
        from services.story_summary import excerpts, validate
        rows = [dict(title="Metro opening 2025", date="2026-01-01")]
        self.assertEqual(excerpts("Metro opening 2026", rows, [["Metro opens in May."]]), [])
        refs = [dict(text="Metro opens on 6 May and closes on 7 June.")]
        with self.assertRaises(ValueError):
            validate([dict(text="Metro opens on 6 June.", ids=[1])], refs)
        validate([dict(text="৬ মে", ids=[1])], refs)

    @patch("services.story_summary.chat")
    def test_review_and_cache(self, chat):
        from services.story_summary import cached_answer
        import json
        cached_answer.cache_clear()
        data = json.dumps(dict(question="Is Metro open?", passages=[
            dict(id=1,text="Metro is open."), dict(id=2,text="Metro is not open.")]))
        chat.side_effect = [dict(status="answer", sentences=[dict(text="Yes.", ids=[1])]),
                            dict(status="answer", sentences=[dict(text="Reports disagree.", ids=[1,2])])]
        with self.assertRaises(ValueError):
            cached_answer(data, 1)
        self.assertEqual(cached_answer(data, 1), cached_answer(data, 1))
        self.assertEqual(chat.call_count, 2)
        cached_answer.cache_clear()

    def test_reversed_negation(self):
        from services.story_summary import validate
        for answer, passage in [("No, he is not hosting.", "He is the host."),
                                ("Yes, he is hosting.", "He is not the host.")]:
            with self.assertRaises(ValueError):
                validate([dict(text=answer, ids=[1])], [dict(text=passage)])

    def test_omitted_opposite(self):
        from services.story_summary import validate
        with self.assertRaises(ValueError):
            validate([dict(text="Metro is open.", ids=[1])],
                     [dict(text="Metro is open."), dict(text="Metro is not open.")])

    def test_live_model_example_and_wrong_name(self):
        from services.story_summary import validate
        refs = [dict(text="Kolkata, 7 August 2026: Bigg Boss Bangla premieres on 30 August on Star Jalsha and JioHotstar with Sourav Ganguly taking charge as host.")]
        answer = "Sourav Ganguly is the host of Big Boss Bangla 2026, as per the report from Kolkata on 7 August 2026."
        validate([dict(text=answer, ids=[1])], refs)
        with self.assertRaises(ValueError):
            validate([dict(text=answer.replace("Sourav Ganguly", "Salman Khan"), ids=[1])], refs)

    def test_summary_word_boundaries(self):
        from services.story_summary import validate, Rejected
        refs = [dict(text="Library reports available.")]
        for count in (1, 101, 500):
            validate([dict(text="library " * count, ids=[1])], refs)
        with self.assertRaisesRegex(Rejected, "over 500 words"):
            validate([dict(text="library " * 250, ids=[1]),
                      dict(text="library " * 251, ids=[1])], refs)
        with self.assertRaises(Rejected):
            validate([dict(text=" ", ids=[1])], refs)
        result = summarize("library " * 520, True, [], [])
        self.assertEqual(len(result["summary"].split()), 500)
