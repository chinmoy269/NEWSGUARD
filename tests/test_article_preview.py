import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup
from services.article_reader import ArticleUnavailable, article_preview


class PreviewTests(unittest.TestCase):
    @patch("services.article_reader.read_article_page")
    def test_longer_publisher_preview_and_fallback(self, read):
        first = "A detailed opening paragraph reporting the local news of the day."
        second = "The next paragraph gives more context about the announced changes."
        read.return_value = BeautifulSoup(f"<article><p>{first}</p><p>{second}</p></article>", "html.parser")
        self.assertEqual(article_preview("https://example.org/news", "Snippet"), first + "\n\n" + second)
        read.side_effect = ArticleUnavailable()
        self.assertEqual(article_preview("https://example.org/news", "Snippet"), "Snippet")
