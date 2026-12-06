import unittest
from unittest.mock import patch

from app import app
from services.story_summary import Rejected


class LabelTests(unittest.TestCase):
    @patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "test-key"})
    @patch("services.story_summary.generate", side_effect=Rejected("conflicting accounts need explicit attribution"))
    @patch("services.detector_service.read", return_value=["The River bridge closed for repairs."])
    @patch("services.detector_service.discover")
    def test_rejection_label(self, discover, read, generate):
        discover.return_value = ([dict(host="example.org", url="https://example.org/report",
                                       title="River bridge", date="", publisher="Daily")], [])
        client = app.test_client()
        data = {"query": "Why did the River bridge close?"}
        html = client.post("/detect", data=data).get_data(as_text=True)
        self.assertIn("Source excerpts", html)
        self.assertIn("closed for repairs", html)
        self.assertIn("#source-1", html)
        self.assertNotIn("failed validation", html)
        self.assertNotIn("explicit attribution", html)
        self.assertIn("explicit attribution", client.post("/api/detect", json=data).json["summary_basis"])
