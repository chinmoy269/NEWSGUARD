import unittest
from services.story_summary import validate, Rejected
from services.tavily_search import normalize


class LiveRegressions(unittest.TestCase):
    def test_record_requires_context(self):
        passage = "The lander made the closest ever landing near the pole."
        with self.assertRaises(Rejected):
            validate([dict(text=passage, ids=[1])], [dict(text=passage)])
        validate([dict(text="The lander landed near the pole.", ids=[1])], [dict(text=passage)])

    def test_social_domains(self):
        for host in ["facebook.com", "www.facebook.com", "m.facebook.com.", "instagram.com"]:
            self.assertIsNone(normalize(dict(title="Date announcement", url="https://" + host)))
        self.assertIsNotNone(normalize(dict(title="Announcement", url="https://example.org")))
