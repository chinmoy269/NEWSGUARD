import unittest
from unittest.mock import Mock, patch

from services import news_api


class FeedTests(unittest.TestCase):
    @patch.dict(news_api._gnews_cache, clear=True)
    @patch.object(news_api, "GNEWS_API_KEY", "test")
    @patch.object(news_api.requests, "get")
    def test_category_pagination_cache_and_partial_failure(self, get):
        def batch(start):
            items = [{"title": str(i), "url": str(i)} for i in range(start, start + 10)]
            return Mock(status_code=200, json=lambda: {"articles": items})

        get.side_effect = [batch(0), batch(10), batch(20), batch(0), batch(9), Mock(status_code=429)]
        self.assertEqual(len(news_api.get_top_headlines()), 30)
        self.assertEqual(len(news_api.get_top_headlines("sports")), 19)
        self.assertEqual(len(news_api.get_top_headlines()), 30)
        self.assertEqual([call.kwargs["params"]["page"] for call in get.call_args_list], [1, 2, 3, 1, 2, 3])
