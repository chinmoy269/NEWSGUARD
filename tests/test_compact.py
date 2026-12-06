import json
import unittest
from unittest.mock import patch
from services.story_summary import compact, cached_answer, Rejected


class CompactTests(unittest.TestCase):
    @patch("services.story_summary.chat")
    def test_hidden_citation(self, chat):
        rows = [dict(id=i, text=f"News report number {i}.") for i in range(1, 18)]
        data = dict(question="News reports", passages=rows)
        self.assertEqual(len(compact(data)["passages"]), 16)
        chat.return_value = dict(status="answer", sentences=[dict(text=rows[-1]["text"], ids=[17])])
        with self.assertRaisesRegex(Rejected, "outside model input"):
            cached_answer(json.dumps(data), 0)

    def test_preserves_original_ids_and_whole_sentences(self):
        rows = [dict(id=i, text=str(i)*1800) for i in range(1, 5)]
        rows.append(dict(id=5, text="One more detail."))
        selected = compact(dict(question="News", passages=rows))["passages"]
        self.assertEqual([r["id"] for r in selected], [1,2,5])
