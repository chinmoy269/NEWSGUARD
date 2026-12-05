import unittest
from unittest.mock import patch

from app import app
from services.story_summary import summarize


class SummaryTests(unittest.TestCase):
    def test_article_digest(self):
        story = ("Kolkata Metro will run extra trains on Sunday. "
                 "The last train leaves at 11 pm. Tickets will cost the usual fare. "
                 "The operator denied reports of a fare increase.")
        text, basis, ref = summarize(story, True, [], [])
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
        self.assertEqual(summarize("Metro schedule", False, [], [])[0], "")
        claim = "Kolkata Metro will not close on Friday."
        self.assertEqual(summarize(claim, True, [], [])[0], claim)
