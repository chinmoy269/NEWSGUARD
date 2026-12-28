import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from services import home_feed as feed


def reply(rows, token=None):
    return Mock(status_code=200, json=lambda: dict(status="success", results=rows, next_page=token))


class HomeFeedTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for setting in (patch.object(feed, "STATE", Path(temp.name)),
                        patch.object(feed.news_api, "GNEWS_API_KEY", ""),
                        patch.dict(feed._rss_cache, clear=True),
                        patch.dict(os.environ, NEWSDATA_API_KEY="demo", NEWSGUARD_HOME_RSS="")):
            setting.start()
            self.addCleanup(setting.stop)

    def test_rss_photo_priority(self):
        node = feed.ElementTree.fromstring("""<item xmlns:media="http://search.yahoo.com/mrss/">
          <media:thumbnail url="https://images.test/thumb.jpg"/>
          <enclosure type="audio/mpeg" url="https://example.org/audio.mp3"/>
          <media:content medium="image" url="/photo.jpg"/>
        </item>""")
        self.assertEqual(feed._photos(node, "https://example.org/news"), {
            "image": "https://example.org/photo.jpg", "thumbnail": "https://images.test/thumb.jpg"})
        node = feed.ElementTree.fromstring('<item><enclosure type="image/jpeg" url="//img.test/photo.cms"/></item>')
        self.assertEqual(feed._photos(node, "https://example.org/"), {"image":"https://img.test/photo.cms"})

    def test_duplicate_uses_illustrated_story_without_mixing_publishers(self):
        plain = dict(title="Rail link opens", url="https://example.org/", source={"name":"One"})
        photo = dict(title="Rail link opens!", url="https://daily.test/", source={"name":"Two"},
                     image="https://daily.test/photo.jpg")
        self.assertEqual(feed._merge([[plain], [photo]]), [photo])
        for size in range(10):
            rows = [dict(title=str(i),image="https://img.test/a.jpg") for i in range(size)]
            self.assertEqual(feed._merge([rows]), rows)

    @patch.object(feed.requests, "get")
    def test_paging_key_and_cache(self, get):
        get.side_effect = [
            reply([dict(title="Metro opens", url="https://daily.test/news",
                        source={"name":"Daily"}, media={"image_url":"https://daily.test/img"},
                        meta_description="New line", published_at="2026-11-01T00:00:00Z"),
                   None, dict(title="Bad", url="javascript:void(0)")], "next"),
            reply([dict(title="New station", link="https://daily.test/2", source_name="Times")])]
        rows = feed._metered("newsdata", "general")
        self.assertEqual([x["title"] for x in rows], ["Metro opens", "New station"])
        self.assertEqual(rows[0]["image"], "https://daily.test/img")
        self.assertEqual(rows[1]["source"]["name"], "Times")
        self.assertEqual(rows, feed._metered("newsdata", "general"))
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.kwargs["params"]["page"], "next")
        self.assertEqual(get.call_args.kwargs["params"]["category"], "top")
        self.assertEqual(get.call_args.kwargs["headers"]["X-ACCESS-KEY"], "demo")
        self.assertNotIn("demo", str(get.call_args.kwargs["params"]))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])

    @patch.object(feed.requests, "get")
    def test_absent_key_and_cooldown(self, get):
        with patch.dict(os.environ, NEWSDATA_API_KEY=""):
            self.assertEqual(feed._metered("newsdata", "general"), [])
        get.assert_not_called()
        get.return_value = Mock(status_code=429)
        self.assertEqual(feed._metered("newsdata", "sports"), [])
        self.assertEqual(feed._metered("newsdata", "business"), [])
        self.assertEqual(get.call_count, 1)

    def test_rolling_limits_and_independent_providers(self):
        with patch.dict(feed.LIMITS, newsdata=(3, 2)), patch.object(feed.time, "time") as now:
            now.return_value = 1000000
            with ThreadPoolExecutor(8) as workers:
                self.assertEqual(sum(workers.map(feed._reserve, ["newsdata"] * 8)), 2)
            self.assertTrue(feed._reserve("gnews"))
            now.return_value += 901
            self.assertTrue(feed._reserve("newsdata"))
            self.assertFalse(feed._reserve("newsdata"))
            now.return_value += 86400
            self.assertTrue(feed._reserve("newsdata"))

    @patch.object(feed.requests, "get")
    def test_unwritable_ledger_fails_closed(self, get):
        with patch.object(feed, "STATE", Path(__file__)), patch.object(feed, "_rss", return_value=[
                {"title": "Public headline", "url": "https://daily.test/news"}]):
            with self.assertLogs("services.home_feed", level="WARNING"):
                self.assertEqual(feed.get_top_headlines("world")[0]["title"], "Public headline")
        get.assert_not_called()

    @patch.object(feed.requests, "get")
    def test_failed_requests_count_and_survive_key_change(self, get):
        get.side_effect = feed.requests.Timeout()
        with patch.dict(feed.LIMITS, newsdata=(1, 1)):
            self.assertEqual(feed._metered("newsdata", "general"), [])
            with patch.dict(os.environ, NEWSDATA_API_KEY="another"):
                self.assertEqual(feed._metered("newsdata", "world"), [])
        self.assertEqual(get.call_count, 1)

    @patch.object(feed.requests, "get")
    def test_gnews_checks_each_page(self, get):
        with patch.object(feed.news_api, "GNEWS_API_KEY", "example"), patch.dict(
                feed.news_api._gnews_cache, clear=True), patch.dict(feed.LIMITS, gnews=(1, 1)):
            get.return_value = Mock(status_code=200, json=lambda: {"articles":[
                {"title":str(i)} for i in range(10)]})
            self.assertEqual(len(feed._metered("gnews", "general")), 10)
            self.assertEqual(get.call_count, 1)

    @patch.object(feed, "_urls", return_value=["https://example.org/rss"])
    @patch.object(feed.requests, "get")
    def test_feed_without_api_keys(self, get, urls):
        response = Mock(status_code=200, is_redirect=False)
        response.raw.read.return_value = b"""<rss><channel><item><title>Port opens - Daily</title>
            <source>Daily</source><link>https://daily.test/story</link></item></channel></rss>"""
        get.return_value.__enter__ = Mock(return_value=response)
        get.return_value.__exit__ = Mock(return_value=False)
        with patch.dict(os.environ, NEWSDATA_API_KEY=""):
            rows = feed.get_top_headlines("sports")
            self.assertEqual(rows[0]["title"], "Port opens")
            self.assertEqual(rows, feed.get_top_headlines("sports"))
            self.assertEqual(get.call_count, 1)

    def test_duplicates_and_cap(self):
        rows = feed._merge([[dict(title="A new road", url="https://daily.test/1")],
                            [dict(title="A new road!", url="https://other.test/"),
                             dict(title="Road opens", url="https://daily.test/1?utm_source=x")]])
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(feed._merge([[dict(title=str(n)) for n in range(200)]])), 150)

    @patch("app.get_top_headlines")
    def test_only_home_and_category_use_feed(self, headlines):
        from app import app
        headlines.return_value = [dict(title=str(i), source={}) for i in range(25)]
        client = app.test_client()
        self.assertIn(b'id="more-stories"', client.get("/").data)
        self.assertIn(b'id="more-stories"', client.get("/?category=world").data)
        self.assertNotIn(b'id="more-stories"', client.get("/detect").data)
        client.get("/?category=invalid")
        self.assertEqual(headlines.call_count, 2)
