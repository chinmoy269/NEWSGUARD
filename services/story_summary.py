"""Build a short local digest of one story, independently of claim scoring."""
import re

from services.discovery import fold, terms

# Keep initials, common titles and decimals together.
BREAK = re.compile(r"(?<!\b[A-Z]\.)(?<!Dr\.)(?<!Mr\.)(?<!Ms\.)(?<!Mrs\.)(?<=[.!?])\s+|(?<=।)\s*|\n+")
NOISE = re.compile(r"^(subscribe|read more|also read|sign up|advertisement|all rights reserved|আরও পড়ুন)\b|https?://", re.I)
CONTEXT = re.compile(r"\b(denied|false|unconfirmed|alleged|reportedly|however|correction|rumour|rumor)\b|গুজব|অস্বীকার|মিথ্যা", re.I)


def lines(text):
    seen = set()
    for line in BREAK.split(text):
        line = " ".join(line.split())
        key = fold(line).rstrip(".!।")
        if len(line.split()) < 3 or key in seen or NOISE.search(line):
            continue
        seen.add(key)
        yield line


def digest(rows, topic, lead):
    # Keep the lead and favour new details, nearby context and corrections.
    selected = [lead]
    tokens = [set(terms(s)) for s in rows]
    covered = set(tokens[lead])
    budget = 600 - len(rows[lead])
    for _ in range(2):
        choices = []
        for i, row in enumerate(rows):
            if i in selected or len(row) > budget or not tokens[i] - covered:
                continue
            shared = tokens[i] & (topic | tokens[lead])
            if not shared and abs(i-lead) > 2:
                continue
            score = (bool(CONTEXT.search(row)), 3/(1+abs(i-lead)) +
                     min(3, len(shared)) + min(5, len(tokens[i]-covered))/5)
            choices.append((score, -i))
        if not choices:
            break
        i = -max(choices)[1]
        selected.append(i)
        covered.update(tokens[i])
        budget -= len(rows[i])
    return "\n".join(rows[i] for i in sorted(selected))


def summarize(value, has_claims, sources, bodies):
    """Return story text, provenance and a source number. Never blend events."""
    submitted = list(lines(value))
    topic = set(terms(value))
    if (len(submitted) >= 2 and (has_claims or "?" not in value)) or (len(value.split()) >= 35 and "?" not in value):
        if submitted:
            return digest(submitted, topic, 0), "Submitted story · Unverified", None

    candidates = []
    for number, (source, body) in enumerate(zip(sources, bodies), 1):
        rows = list(lines("\n".join(body)))[:120]
        heading = set(terms(source["title"]))
        numbers = {word for word in topic if word.isdecimal()}
        if numbers and not numbers <= heading | set(terms(" ".join(rows))):
            continue
        for i, row in enumerate(rows):
            overlap = set(terms(row)) & topic
            if len(overlap) < min(2, len(topic)) or len(row) > 600:
                continue
            score = (bool(source["passages"]), len(overlap | (heading & topic)),
                     len(overlap), -i, -number)
            candidates.append((score, number, rows, i))
    if candidates:
        _, number, rows, lead = max(candidates, key=lambda x: x[0])
        return digest(rows, topic, lead), "Related report · Selected excerpts", number
    if has_claims and submitted:
        return digest(submitted, topic, 0), "Submitted story · Unverified", None
    if sources:
        number, source = max(enumerate(sources, 1),
                             key=lambda pair: len(set(terms(pair[1]["title"])) & topic))
        return source["title"], "Headline only · No article summary available", number
    return "", "No story text available. Paste the article for a summary.", None
