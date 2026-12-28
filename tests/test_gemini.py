import json
import unittest
from unittest.mock import patch

from services.story_summary import summarize, cached_answer


@patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY":"secret-test"})
class GeminiTests(unittest.TestCase):
    def ask(self):
        cached_answer.cache_clear()
        return summarize("When does Cedar open?", False,
                         [dict(title="Cedar opening", date="")],
                         [["Cedar opens on 7 April."]])

    @patch("services.story_summary.requests.post")
    def test_success(self, post):
        post.return_value.status_code = 200
        text = json.dumps(dict(status="answer", sentences=[dict(text="The opening of Cedar is scheduled for 7 April.", ids=[1])]))
        post.return_value.json.return_value = dict(candidates=[
            dict(finishReason="STOP", content=dict(parts=[dict(text=text)]))])
        result = self.ask()
        self.assertIn("Gemini answer", result["summary_basis"])
        self.assertEqual(result["summary_sources"], [1])
        self.assertEqual(post.call_args.kwargs["headers"]["x-goog-api-key"], "secret-test")
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertNotIn("secret-test", str(result))

    @patch("services.story_summary.requests.post")
    def test_failures(self, post):
        with patch.dict("os.environ", {"NEWSGUARD_GEMINI_KEY":""}):
            self.assertIn("Gemini is off", self.ask()["summary_basis"])
            post.assert_not_called()
        for status in [403,429,500,200]:
            post.return_value.status_code = status
            post.return_value.json.return_value = dict(candidates=[dict(finishReason="MAX_TOKENS")])
            self.assertIn("No generated answer", self.ask()["summary_basis"])
