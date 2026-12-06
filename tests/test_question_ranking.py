import unittest
from services.story_summary import excerpts, incompatible, compact


def rank(question, *lines):
    sources = [dict(title="Local report", date="") for _ in lines]
    return excerpts(question, sources, [[line] for line in lines])


class RankingTests(unittest.TestCase):
    def test_variants_and_related_events(self):
        rows = rank("WHAT IS THE RELEASE DATE OF AVENGER DOOMS DAY ?",
                    "Avengers Doomsday trailer releases on 1 May.",
                    "However the release date is under discussion.",
                    "Avengers: Doomsday hits theaters on December 18.")
        self.assertEqual([r["number"] for r in rows], [3])

    def test_launch_across_different_wording(self):
        q = "What is the launch date of Sky Lab?"
        rows = rank(q, "Skylab launches on 6 March.", "The launch of Skylab is set for March 7.")
        self.assertTrue(incompatible(rows, q))

    def test_explanation_survives_prompt_compaction(self):
        rows = rank("Why did Riverside close?", *["Riverside held meeting number %d." % i
                    for i in range(8)], "Riverside closed because a pipe burst.")
        self.assertIn("pipe burst", compact(dict(question="Why?", passages=rows))["passages"][0]["text"])

    def test_bengali(self):
        rows = rank("মেট্রো কবে খুলবে?", "মেট্রো নিয়ে আলোচনা হয়েছে।", "মেট্রো খুলবে ৬ ডিসেম্বর।")
        self.assertEqual(rows[0]["number"], 2)
