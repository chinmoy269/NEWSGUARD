from unittest import TestCase
from unittest.mock import patch

from bs4 import BeautifulSoup
from app import app
from permission_fixture import opted_in
from services.ipl_roles import current_captain, listing
from services.story_summary import summarize


class RoleTests(TestCase):
    @patch("services.ipl_roles.read_article_page")
    def test_listing(self, fetch):
        listing.cache_clear()
        self.addCleanup(listing.cache_clear)
        fetch.return_value = BeautifulSoup("<title>Kolkata Knight Riders</title>"
                                           "<p><b>Captain</b> Sample Player</p>", "html.parser")
        data = dict(query="IS HARDIK PANDYA KKR CAPTAIN")
        result = opted_in(app).post("/api/detect", json=data).json
        self.assertIn("Sample Player", result["summary"])
        self.assertEqual(result["sources"][0]["summary_quotes"], ["Captain Sample Player"])
        self.assertTrue(current_captain("Is Sample Player the captain of KKR?")["summary"].startswith("Yes"))
        self.assertIn("Sample Player", current_captain("Hardik Pandya is a captain of KKR.")["summary"])
        for q in ("Who was KKR captain?", "Who is KKR captain in 2027?", "Is he vice captain of KKR?"):
            self.assertIsNone(current_captain(q))
        listing.cache_clear()
        fetch.return_value = BeautifulSoup("<title>Other Team</title>", "html.parser")
        self.assertIsNone(current_captain(data["query"]))

    @patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY": "test-key"})
    @patch("services.story_summary.generate")
    def test_previews_and_diagnostics(self, model):
        sources = [dict(reason="Feed description only", title="KKR captain", date="")]
        body = [["A commentator warns against KKR captaincy."]]
        query = "Is Hardik Pandya KKR captain?"
        self.assertIn("Only previews", summarize(query, False, sources, body)["summary_basis"])
        model.assert_not_called()
        sources[0]["reason"] = "Article text checked"
        body = [["KKR announced the captain at the press conference."]]
        model.return_value = [dict(text="Yes.", ids=[9])]
        self.assertIn("invalid citation", summarize(query, False, sources, body)["summary_basis"])
