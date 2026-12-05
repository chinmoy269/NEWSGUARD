import unittest
from unittest.mock import patch

from app import app
from services.story_summary import summarize


@patch.dict("os.environ", {"NEWSGUARD_LOCAL_AI": "0"})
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
        client = app.test_client()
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
        with patch.dict("os.environ", {"NEWSGUARD_LOCAL_AI": "1"}):
            model.return_value = [dict(text="A cable failed and crews replaced it.", ids=[1,2])]
            result = summarize(question, False, sources, bodies)
            self.assertEqual(model.call_args.args[0], question)
            self.assertEqual(result["summary_sources"], [1,2])
            self.assertEqual(result["summary"], model.return_value[0]["text"])
            for bad in [dict(text="Yes", ids=[99]), dict(text="Delay of 90 minutes.", ids=[1]),
                        dict(text="word "*101, ids=[1])]:
                model.return_value = [bad]
                result = summarize(question, False, sources, bodies)
                self.assertIn("failed validation", result["summary_basis"])
                self.assertLessEqual(len(result["summary"].split()),100)
