"""Offline retrieval check. Pass the path to Stanford's SQuAD 2.0 dev JSON.

Scores answer-string recall in the actual context sent for summarization,
not generated-answer accuracy. Use adjacent paragraphs as distractors.
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

from services.story_summary import compact, excerpts


def normalize(text):
    return " " + " ".join(re.findall(r"\w+", text.casefold())) + " "


def benchmark(articles):
    counts = Counter()
    for article in articles:
        paragraphs = article["paragraphs"]
        source = dict(title=article["title"].replace("_", " "), date="", reason="Article text checked")
        for i, paragraph in enumerate(paragraphs):
            body = [p["context"] for p in paragraphs[max(0, i-1):i+2]]
            for item in paragraph["qas"]:
                q = item["question"]
                records = excerpts(q, [source], [body])
                rows = compact(dict(question=q, passages=records))["passages"]
                counts["questions"] += 1
                if not item["answers"]:
                    counts["no_gold_answer"] += 1
                    continue
                answers = {normalize(a["text"]) for a in item["answers"]} - {"  "}
                counts["answerable"] += 1
                for rank, row in enumerate(rows):
                    if any(a in normalize(row["text"]) for a in answers):
                        counts["retrieved"] += 1
                        counts["first"] += rank == 0
                        break
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    print(benchmark(json.loads(parser.parse_args().dataset.read_text(encoding="utf-8"))["data"]))
