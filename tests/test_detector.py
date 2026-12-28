import unittest
from unittest.mock import patch

from app import app
from permission_fixture import opted_in


def headline(title):
    return {"title": title, "url": "https://example.org/report",
            "source": {"name": "Daily"}, "published": "Mon, 30 Nov 2026 12:00:00 GMT"}


class DetectorTests(unittest.TestCase):
    @patch("services.detector_service.discover", return_value=([], []))
    @patch("services.detector_service.read_article_page")
    def test_long_first_paragraph_keeps_body(self, read_page, discover):
        from bs4 import BeautifulSoup
        sentence = "Kolkata Metro will open on Monday."
        read_page.return_value = BeautifulSoup(
            "<title>Metro timetable</title><article><p>" + (sentence + " ") * 700 + "</p></article>",
            "html.parser")
        url = "https://example.org/story"
        result = self.client.post("/api/detect", json={"article_url": url}).get_json()
        self.assertGreater(len(result["claim"]), 19000)
        self.assertLessEqual(len(result["claim"]), 20000)
        self.assertTrue(result["claim"].endswith(sentence))
        self.assertEqual(result["claims"][0]["text"], sentence)
        page = self.client.post("/detect", data={"query": url})
        self.assertIn(b"20,000 characters", page.data)

    @patch("services.detector_service.discover", return_value=([], ["TAVILY_API_KEY missing"]))
    def test_selection_notice_visible_without_provider_details(self, discover):
        query = " ".join(f"Metro line {i} will open on Monday." for i in range(8))
        page = self.client.post("/detect", data={"query": query})
        self.assertIn(b"6 of 8 claims", page.data)
        self.assertNotIn(b"TAVILY_API_KEY", page.data)
        self.assertEqual(page.data.count(b'<li id="claim-'), 6)

    @patch("services.detector_service.discover", return_value=([], []))
    def test_questions_without_punctuation_are_not_claims(self, discover):
        for question in ("Was Kolkata Metro closed", "Has Kolkata Metro opened", "Can trains run",
                         "কলকাতায় স্কুল কবে বন্ধ থাকবে"):
            with self.subTest(question=question):
                result = self.client.post("/api/detect", json={"query": question}).get_json()
                self.assertEqual(result["claims"], [])
        query = "Has Kolkata Metro opened\nKolkata Metro has opened."
        result = self.client.post("/api/detect", json={"query": query}).get_json()
        self.assertEqual([c["text"] for c in result["claims"]], ["Kolkata Metro has opened."])

    def test_blank_search_returns_to_feed(self):
        response = self.client.post("/search", data={"q": "  "})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/")

    @patch("services.news_api.search_google_news_rss", return_value=[])
    @patch("services.news_api.GNEWS_API_KEY", "test")
    @patch("services.discovery.gnews")
    def test_search_keeps_valid_results_after_bad_rows(self, provider, rss):
        provider.return_value = [None, {"title": 42, "url": []},
                                 dict(headline("Metro timetable"), source="Daily", publishedAt=123)]
        page = self.client.post("/search", data={"q": "Metro timetable"})
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Daily", page.data)
        self.assertIn(b"Read Article: Metro timetable", page.data)

    @patch("services.detector_service.search_google_news_rss", return_value=[])
    @patch("services.detector_service.read_article_page")
    def test_empty_heading_uses_article_title(self, read_page, rss):
        from bs4 import BeautifulSoup
        read_page.return_value = BeautifulSoup("<title>Metro timetable</title><h1> </h1>", "html.parser")
        result = self.client.post("/api/detect", json={"article_url": "https://example.org/story"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["claim"], "Metro timetable")

    def setUp(self):
        for mock in (patch("services.news_api.GNEWS_API_KEY", None),
                     patch.dict("os.environ", {"NEWSGUARD_RSS": "", "TAVILY_API_KEY": "", "NEWSGUARD_GEMINI_KEY": ""}),
                     patch("services.detector_service.read", return_value=[])):
            mock.start()
            self.addCleanup(mock.stop)
        self.client = opted_in(app)

    @patch("services.detector_service.search_google_news_rss")
    def test_get_only_opens_panel(self, lookup):
        response = self.client.get("/detect?article_url=https://example.org")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b' id="picture"', response.data)
        lookup.assert_not_called()

    def test_visible_media_controls_and_private_files(self):
        from bs4 import BeautifulSoup
        page = BeautifulSoup(self.client.get("/detect").data, "html.parser")
        form = page.select_one("#lookup-form")
        tools = form.select("button[data-file]")
        self.assertEqual([b.get_text(strip=True) for b in tools], ["Image", "PDF", "Audio", "Video"])
        for button in tools + form.select("#voice"):
            self.assertEqual(button["type"], "button")
            self.assertFalse(button.find_parent(["details", "fieldset"]))
            self.assertFalse(button.has_attr("hidden"))
        for button in tools:
            file = form.find("input", id=button["data-file"])
            self.assertEqual(file["type"], "file")
            self.assertFalse(file.has_attr("name"))
            self.assertTrue(file.find_parent("fieldset").has_attr("disabled"))
        self.assertEqual(form.select_one("#audio")["accept"], "audio/*")
        self.assertEqual(form.select_one("#pdf")["accept"], "application/pdf")
        self.assertEqual(form.select_one("#search-button")["type"], "submit")

    def test_article_page(self):
        page = self.client.post("/news", data={"title": "Sample", "url": "https://example.org"})
        self.assertIn(b"Original Source", page.data)
        self.assertNotIn(b"/detect?title=", page.data)

    @patch("services.detector_service.search_google_news_rss")
    def test_form_and_legacy_api(self, lookup):
        lookup.return_value = [headline("Kolkata Metro timetable - Daily")] * 2
        page = self.client.post("/detect", data={"query": "Kolkata Metro timetable"})
        self.assertIn(b"Unverified", page.data)
        self.assertIn(b"Daily", page.data)
        result = self.client.post("/api/detect", json={"title": "Kolkata Metro timetable"}).json
        self.assertEqual(result["status"], "MATCH FOUND")
        self.assertEqual(len(result["sources"]), 1)

    @patch("services.detector_service.search_google_news_rss")
    def test_refutation_and_unrelated_results(self, lookup):
        lookup.return_value = [headline("False claim: City schools close tomorrow")]
        post = lambda: self.client.post("/api/detect", json={"query": "City schools close tomorrow"})
        self.assertEqual(post().json["claims"][0]["label"], "Unresolved")
        lookup.return_value = [headline("Basketball finals begin")]
        self.assertEqual(post().json["status"], "NO MATCH FOUND")
        lookup.side_effect = OSError()
        self.assertEqual(post().status_code, 503)

    def test_empty_input_and_private_link(self):
        for query in ("", "http://127.0.0.1/report"):
            self.assertEqual(self.client.post("/api/detect", json={"query": query}).status_code, 400)

    @patch("services.detector_service.search_google_news_rss")
    def test_evidence_and_ui(self, lookup):
        parts = ["Kolkata Metro will open on 5 May 2027.",
                 "কলকাতায় স্কুল বন্ধ থাকবে।",
                 "Kolkata Metro will open on 6 May 2027."]
        lookup.return_value = [headline(parts[0])]
        query = " ".join(parts)
        with patch("services.detector_service.read", return_value=parts[:2]):
            page = self.client.post("/detect", data={"query": query})
            self.assertIn(b"2/3", page.data)
            self.assertIn(b'href="#claim-2"', page.data)
            self.assertIn(b'id="source-1"', page.data)
        with patch("services.detector_service.read", return_value=[
                parts[0], parts[0].replace("will", "will not"), "কলকাতায় স্কুল বন্ধ থাকবে না।"]):
            result = self.client.post("/api/detect", json={"query": query}).json
            self.assertEqual([c["label"] for c in result["claims"]],
                             ["Mixed", "Contradicted", "Unresolved"])

    @patch("services.news_api.search_google_news_rss")
    def test_regional_search(self, lookup):
        title = "বিগ বস বাংলা ফিরছে"
        lookup.return_value = [headline(title), dict(headline("Bigg Boss Hindi"), url="https://example.org/b")]
        page = self.client.post("/search", data={"q": "Bigg Boss Bengali"})
        self.assertIn(title.encode(), page.data)
        self.assertNotIn(b"Bigg Boss Hindi", page.data)
        self.assertIn("বিগ বস বাংলা", [c.args[0] for c in lookup.call_args_list])

    @patch("services.detector_service.search_google_news_rss")
    def test_keywords(self, lookup):
        lookup.return_value = []
        page = self.client.post("/detect", data={"query": "Bigg Boss Bangla"})
        self.assertNotIn(b'aria-label="Claim support"', page.data)

    @patch("services.news_api.GNEWS_API_KEY", "test-only")
    @patch("services.discovery.gnews", return_value=[])
    @patch("services.detector_service.search_google_news_rss")
    def test_checker_regional_search(self, rss, direct):
        for query, title in [("Bigg Boss Bengali", "বিগ বস বাংলা ফিরছে"),
                             ("বিগ বস বাংলা", "Bigg Boss Bangla returns")]:
            rss.return_value = [headline(title)]
            page = self.client.post("/detect", data={"query": query})
            self.assertIn(title.encode(), page.data)
            self.assertIn(b"Headline only", page.data)
        direct.reset_mock()
        rss.reset_mock()
        result = self.client.post("/api/detect", json={
            "query": "The channel announced its schedule. Bigg Boss Bangla will return on Friday."
        }).json
        self.assertEqual(result["supported"], 0)
        self.assertEqual(result["status"], "MATCH FOUND")
        direct.assert_not_called()
        self.assertIn("bigg boss bengali will return friday", [c.args[0] for c in rss.call_args_list])
