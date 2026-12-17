"""Offline, synthetic passage benchmark. Labels concern evidence, not real events."""
import json
from services.detector_service import evidence, statement

CASES = [
    ("direct", "River bridge will reopen.", "River bridge will reopen.", "Supported"),
    ("paraphrase", "The board called off exams.", "The board cancelled exams.", "Supported"),
    ("opposite", "The council approved repairs.", "The council rejected repairs.", "Contradicted"),
    ("denial", "The race will start.", "The race will not start.", "Contradicted"),
    ("figure", "The final score was 45.", "The final score was 54.", "Contradicted"),
    ("date", "River fair opens on 12 May.", "River fair opens on 15 May.", "Contradicted"),
    ("year", "The festival opens in 2026.", "The festival opens in 2025.", "Unresolved"),
    ("satire", "Metro trains will stop.", "Metro trains will stop.", "Unresolved", "Satire"),
    ("place", "Delhi schools are closed.", "Mumbai schools are closed.", "Unresolved"),
    ("Bengali", "কলকাতা স্কুল বন্ধ আছে।", "Kolkata schools are closed.", "Supported"),
    ("Hindi", "दिल्ली स्कूल बंद हैं।", "Delhi schools are open.", "Contradicted"),
    ("mixed", "The vote will start.", "The vote will start. The vote will not start.", "Mixed"),
    ("hedge", "The league will start.", "The league might start.", "Unresolved"),
    ("unrelated", "The clinic is open.", "The hospital is closed.", "Unresolved"),
    ("reversed", "Bengal beat Mumbai.", "Mumbai beat Bengal.", "Unresolved"),
    ("unseen paraphrase", "The committee delayed voting.", "The committee postponed voting.", "Supported"),
]


def evaluate():
    pairs = []
    errors = []
    for case in CASES:
        name, claim, line, expected, *title = case
        labels = evidence(claim, title[0] if title else "", [line]) if statement(claim) else {}
        actual = "Mixed" if len(labels) > 1 else next(iter(labels), "Unresolved")
        pairs.append((expected, actual))
        if actual != expected:
            errors.append(dict(case=name, expected=expected, actual=actual))
    metrics = {}
    for label in sorted({x for x, y in pairs}):
        tp = pairs.count((label, label))
        precision = tp / max(1, sum(y == label for x, y in pairs))
        recall = tp / sum(x == label for x, y in pairs)
        metrics[label] = dict(precision=precision, recall=recall,
                              f1=2*precision*recall/(precision+recall) if tp else 0)
    return dict(total=len(pairs), misses=errors, metrics=metrics)


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
