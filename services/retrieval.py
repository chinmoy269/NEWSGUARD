"""Small in-process passage index. Optional local models, no implicit downloads."""
from functools import lru_cache
import os
from math import log, sqrt
from services.evidence import rewrite, paraphrase
from services.discovery import terms


def lexical_rank(queries, rows):
    # Tiny sparse index for deployments without neural weights.
    def concepts(text):
        return set(terms(paraphrase(rewrite(text)))) - {"will", "not", "would", "may", "could"}

    documents = [concepts(p) for _, p in rows]
    for query in queries:
        target = concepts(query)
        weights = {t: 1 + log((len(rows)+1)/(1+sum(t in d for d in documents))) for t in target}
        denominator = sum(weights.values()) or 1
        scores = []
        for doc in documents:
            shared = doc & target
            recall = sum(weights[t] for t in shared) / denominator
            score = sqrt(recall * len(shared) / max(1, len(doc)))
            scores.append(score if len(shared) >= 2 else 0)
        yield scores

from pathlib import Path
from threading import Lock

LOCK = Lock()


@lru_cache(maxsize=1)
def models(folder, classifier):
    if not Path(folder).is_dir() or (classifier and not Path(classifier).is_dir()):
        raise ValueError("Missing local model")
    from sentence_transformers import SentenceTransformer
    encoder = SentenceTransformer(folder, local_files_only=True, trust_remote_code=False)
    nli = None
    if classifier:
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        nli = (AutoTokenizer.from_pretrained(classifier, local_files_only=True),
               AutoModelForSequenceClassification.from_pretrained(
                   classifier, local_files_only=True, use_safetensors=True).eval())
    return encoder, nli


def retrieve(value, claims, sources, bodies, split, notices):
    folder = os.getenv("NEWSGUARD_EMBEDDINGS")
    rows = []
    for n, (source, body) in enumerate(zip(sources, bodies), 1):
        if source.get("duplicate_of") or source["reason"] != "Article text checked":
            continue
        passages = [p for line in body for p in split(line) if 12 <= len(p) <= 480]
        rows.extend((n, p) for p in passages[:24])
    if not rows:
        return []
    queries = [c["text"][:500] for c in claims] or [value[:500]]
    if not folder:
        results = []
        for i, scores in enumerate(lexical_rank(queries, rows)):
            for index in sorted(range(len(rows)), key=scores.__getitem__, reverse=True)[:2]:
                number, passage = rows[index]
                if scores[index] >= .60 and not any(p["text"] == passage for p in sources[number-1].get("passages", [])):
                    results.append(dict(number=number, text=passage, hint="Shared terms",
                                        claim=i+1 if claims else None))
        return results
    try:
        with LOCK:
            encoder, nli = models(folder, os.getenv("NEWSGUARD_NLI"))
            vectors = encoder.encode(queries + [p for _, p in rows], normalize_embeddings=True)
            scores = vectors[:len(queries)] @ vectors[len(queries):].T
            results = []
            for i, ranking in enumerate(scores):
                for index in ranking.argsort()[::-1][:2]:
                    if ranking[index] < .60:
                        continue
                    number, passage = rows[index]
                    hint = "Related passage"
                    if claims and nli:
                        tokenizer, model = nli
                        pair = tokenizer(passage, queries[i], return_tensors="pt", truncation=True, max_length=512)
                        logits = model(**pair).logits[0]
                        label = model.config.id2label[int(logits.argmax())].lower()
                        hint = {"entailment": "Possible support", "contradiction": "Possible conflict"}.get(label, hint)
                    results.append(dict(number=number, text=passage, hint=hint, claim=i+1 if claims else None))
            return results
    except Exception:
        notices.append("Local semantic models unavailable. Using text comparison only.")
        return []

