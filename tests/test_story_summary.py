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
        self.assertNotIn("extra trains", text)
        self.assertNotIn("denied", text)
        self.assertLess(len(text), len(story))
        self.assertEqual("Insufficient evidence", basis)
        self.assertIsNone(ref)

    @patch("services.detector_service.read")
    @patch("services.detector_service.discover")
    def test_keywords_read_story_without_scoring_it(self, discover, read):
        discover.return_value = ([dict(title="বিগ বস বাংলা ফিরছে", host="example.org",
                                       publisher="Daily", date="", url="https://example.org/story")], [])
        read.return_value = ["বিগ বস বাংলা ফিরছে। প্রথম পর্ব রবিবার রাত আটটায় দেখানো হবে।"]
        client = opted_in(app)
        data = dict(query="Bigg Boss Bangla")
        self.enterContext(patch("services.story_summary.generate", return_value=[
            dict(text="রবিবার রাত আটটায় শুরু হচ্ছে বিগ বস বাংলা।", ids=[1,2])]))
        result = client.post("/api/detect", json=data).json
        self.assertIn("রবিবার", result["summary"])
        self.assertEqual(result["summary_source"], 1)
        self.assertEqual(result["claims"], [])
        html = client.post("/detect", data=data).get_data(as_text=True)
        self.assertLess(html.index("রবিবার"), html.index("<h2>Verification"))
        read.return_value = []
        self.assertIn("Headline only", client.post("/api/detect", json=data).json["summary_basis"])

    def test_no_evidence(self):
        self.assertIn("No supporting evidence", summarize("Metro schedule", False, [], [])["summary"])
        claim = "Kolkata Metro will not close on Friday."
        self.assertNotIn(claim, summarize(claim, True, [], [])["summary"])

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

    @patch("services.story_summary.chat")
    def test_title_can_scope_year_but_cannot_answer_the_question(self, chat):
        from services.story_summary import cached_answer, validate, Rejected
        cached_answer.cache_clear()
        self.addCleanup(cached_answer.cache_clear)
        query = "Who led the 2023 expedition?"
        source = dict(title="Expedition 2023 overview; new routes expected next year", date="2022-12-12")
        line = "The expedition was led by Mira Das, a veteran climber."
        summary = "Mira Das led the 2023 expedition."
        chat.return_value = dict(status="answer", sentences=[dict(text=summary, ids=[1])])
        result = summarize(query, False, [source], [[line]])
        self.assertEqual(result["summary"], summary)
        self.assertEqual(source["summary_quotes"], [line])
        for title in ("Expedition 2022", "Expedition 2023 and 2024", "Unrelated 2023"):
            self.assertFalse(summarize(query, False, [dict(title=title, date="2023-04-12")], [[line]])["summary_sources"])
        refs = [dict(source, text=line)]
        for text, q in [
            ("Mira Das led the 2023 expedition.", "When did Mira Das lead the expedition?"),
            ("Mira Das led 14 climbers.", query), ("Mira Das led the 2024 expedition.", query),
            ("Mira Das led the expedition in May 2023 on the 15th.", query),
        ]:
            with self.subTest(text=text), self.assertRaises(Rejected):
                validate([dict(text=text, ids=[1])], refs, q)

    def test_undated_update_after_a_retrospective_does_not_set_the_year(self):
        from services.story_summary import excerpts
        rows = ["Aster exhibited in 2019 and 2021.", "Aster has now won the prize for design."]
        result = excerpts("Did Aster win the design prize in 2019?", [dict(title="Aster wins", date="")], [rows])
        self.assertEqual([r["text"] for r in result], rows[:1])

    def test_keep_predictions_separate_from_reported_facts(self):
        from services.story_summary import Rejected, validate
        line = "The board approved library repairs, but officials may cancel the festival."
        refs = [dict(text=line), dict(text="The board meets every Friday.")]
        validate([dict(text="Repairs to the library received board approval.", ids=[1])], refs)
        validate([dict(text="The festival might be cancelled.", ids=[1])], refs)
        for text in ("Officials cancelled the festival.", "The board cancelled the festival.",
                     "The board may meet, but officials cancelled the festival."):
            with self.subTest(text=text), self.assertRaisesRegex(Rejected, "uncertainty"):
                validate([dict(text=text, ids=[1, 2])], refs)
        for text in ("The board could approve repairs.", "The board reportedly approved repairs."):
            with self.assertRaisesRegex(Rejected, "uncertainty"):
                validate([dict(text="The board approved repairs.", ids=[1, 2])], [dict(text=text), refs[1]])

    def test_title_qualifier_about_same_event_still_matters(self):
        from services.story_summary import validate, Rejected
        for title in ("Unconfirmed report of bridge closure", "Bridge closure reportedly planned"):
            with self.subTest(title=title), self.assertRaisesRegex(Rejected, "uncertainty"):
                validate([dict(text="The bridge closure was announced.", ids=[1])],
                         [dict(text="The bridge closure was announced today.", title=title)])

    def test_direct_answer_can_use_a_clear_fact_under_a_mixed_headline(self):
        row = dict(title="History of Meadow Lane; film release expected soon", date="")
        result = summarize("Who wrote Meadow Lane?", False, [row], [["Ravi Bose wrote Meadow Lane."]], allow_ai=False)
        self.assertIn("Ravi Bose", result["summary"])
        self.assertEqual(result["summary_sources"], [1])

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
        self.assertNotIn("library", result["summary"])
