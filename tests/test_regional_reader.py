import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from services.detector_service import check_news, paragraphs


class ReaderTests(unittest.TestCase):
    @patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "", "NEWSGUARD_RSS": "", "TAVILY_API_KEY": ""})
    @patch("services.news_api.GNEWS_API_KEY", "sample")
    @patch("services.discovery.gnews", return_value=[])
    @patch("services.detector_service.search_google_news_rss", return_value=[])
    @patch("services.detector_service.read")
    def test_host_question(self, read, rss, direct):
        question = "IS SOURAV GANGULI IS THE HOST OF BIG BOSS BANGLA 2026"
        rss.return_value = [dict(title="Bigg Boss Bangla 2026 host announcement",
                                 url="https://example.org/announcement", source={"name":"JioStar"})]
        read.return_value = ["Sourav Ganguly takes charge as host of Bigg Boss Bangla in 2026."]
        with patch("services.story_summary.generate", return_value=[
                dict(text="In 2026, Bigg Boss Bangla is hosted by Sourav Ganguly.", ids=[1])]):
            result = check_news(question)
        self.assertIn("Ganguly", result["summary"])
        self.assertEqual(result["sources"][0]["publisher"], "JioStar")
        direct.assert_not_called()
        read.return_value = []
        self.assertEqual(check_news(question)["summary_basis"], "Headline only")
        rss.return_value = []
        articles = [dict(title="Bigg Boss Bangla returns", url="https://example.org/a",
                                    description="Bigg Boss Bangla will return in August.")]
        with patch("services.discovery.feed", return_value=articles), patch.dict(
                "os.environ", {"NEWSGUARD_RSS": "https://example.org/feed"}):
            result = check_news("Bigg Boss Bangla will return in August.")
        self.assertIn("previews", result["summary_basis"])
        self.assertEqual(result["supported"], 0)

    def test_structured_body(self):
        page = BeautifulSoup('<script type="application/ld+json">{"articleBody":"Report text"}</script>', "html.parser")
        self.assertEqual(paragraphs(page), ["Report text"])
