import unittest
from unittest.mock import patch

from app import app
from permission_fixture import opted_in
from services.story_summary import Rejected


class LabelTests(unittest.TestCase):
    @patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "test-key"})
    @patch("services.story_summary.generate", side_effect=Rejected("conflicting accounts need explicit attribution"))
    @patch("services.detector_service.read", return_value=["The River bridge closed for repairs."])
    @patch("services.detector_service.discover")
    def test_rejection_label(self, discover, read, generate):
        discover.return_value = ([dict(host="example.org", url="https://example.org/report",
                                       title="River bridge", date="", publisher="Daily")], [])
        client = opted_in(app)
        data = {"query": "Why did the River bridge close?"}
        html = client.post("/detect", data=data).get_data(as_text=True)
        self.assertIn("could not produce a reliable summary", html)
        self.assertNotIn("closed for repairs", html.split("<h2>Verification")[0])
        self.assertIn('id="source-1"', html)
        self.assertNotIn("failed validation", html)
        self.assertNotIn("explicit attribution", html)
        self.assertIn("explicit attribution", client.post("/api/detect", json=data).json["summary_basis"])

    @patch("app.check_news")
    def test_publishers_only_in_sources(self, check):
        sources = [dict(title="Report", publisher=name, url="https://example.org",
                        date="", reason="", group=i)
                   for i, name in enumerate(["Daily & News", None, "Uncited", "Gemini"], 1)]
        check.return_value = dict(summary_basis="Gemini answer", sources=sources, claims=[],
                                  summary_parts=[dict(text="The library reopened.", refs=[1,2,4])])
        from bs4 import BeautifulSoup
        html = opted_in(app).post("/detect", data={"query":"library"}).data
        box = BeautifulSoup(html, "html.parser").select_one('[aria-labelledby="summary"]')
        self.assertEqual(box.select_one('a[href="#source-1"]').get_text(strip=True), "[1]")
        self.assertEqual(box.select_one('a[href="#source-2"]').get_text(strip=True), "[2]")
        self.assertNotIn("Gemini", box.get_text())
        self.assertNotIn("Uncited", box.get_text())

        self.assertNotIn("Daily & News", box.get_text())
        self.assertIn(b"Daily &amp; News", html)
