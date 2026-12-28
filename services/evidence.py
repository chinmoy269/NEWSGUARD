"""Conservative equivalences and source provenance. No domain confers truth."""
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlsplit, unquote_plus

FACT_CHECKERS = ("altnews.in", "boomlive.in", "factly.in", "vishvasnews.com", "factcheck.afp.com")
ALIASES = (
    ("kolkata", "কলকাতা", "कोलकाता", "calcutta"),
    ("delhi", "দিল্লি", "दिल्ली"),
    ("mumbai", "মুম্বাই", "मुंबई"),
    ("metro", "মেট্রো", "मेट्रो"),
    ("schools", "স্কুল", "स्कूल"),
    ("trains", "ট্রেনগুলি", "ट्रेनें"),
    ("west bengal", "পশ্চিমবঙ্গ", "पश्चिम बंगाल"),
    ("india", "ভারত", "भारत"),
    ("closed", "বন্ধ", "बंद"),
    ("open", "খোলা", "खुले"),
)
NUM = re.compile(r"(?<!\w)\d+(?:[.,:]\d+)*(?!\w)")
RISK = re.compile(r"\b(?:might|possibly|reportedly|could|if|likely|expected|proposed|rumours?|satirical)\b|संभव|সম্ভব", re.I)


def source_type(host):
    host = host.lower().rstrip(".")
    if host.endswith((".gov.in", ".nic.in")):
        return "Government domain"
    if any(host == site or host.endswith("." + site) for site in FACT_CHECKERS):
        return "Fact-check publisher"
    return "News index" if host == "news.google.com" else "Other domain"


def canonical_url(url):
    parts = urlsplit(url)
    query = "&".join(q for q in parts.query.split("&")
                     if not unquote_plus(q.split("=")[0]).lower().startswith(("utm_", "fbclid", "gclid")))
    return parts.netloc.lower().removeprefix("www."), parts.path.rstrip("/"), query


def normalize(s):
    return unicodedata.normalize("NFC", s.lower()).translate(
        str.maketrans("০১২৩৪৫৬৭৮৯०१२३४५६७८९", "01234567890123456789")).strip(" ।.!?")


def rewrite(s):
    s = normalize(s)
    for word, *forms in ALIASES:
        for form in forms:
            s = re.sub(r"(?<!\S)" + normalize(form) + r"(?!\S)", word, s)
    return s


def status_fact(s):
    # Only translate complete, unambiguous sentence patterns.
    if not re.search(r"schools|metro|trains|[\u0900-\u09ff]", s):
        return
    s = re.sub(r"^the ", "", rewrite(s))
    match = re.fullmatch(r"(kolkata|delhi|mumbai|west bengal) (schools|metro|trains) (.*)", s)
    if not match:
        return
    place, subject, predicate = match.groups()
    for state in ("open", "closed"):
        if re.fullmatch(fr"(?:(?:is|are) {state}|{state} (?:है|हैं|আছে|রয়েছে))", predicate):
            return place, subject, state


def paraphrase(s):
    s = re.sub(r"^the ", "", normalize(s))
    for pattern, replacement in (
        (r"\b(?:cancelled|canceled|called off)\b", "cancelled"),
        (r"\b(?:postponed|put off)\b", "postponed"),
        # Limit this equivalence to scheduled activities, not delays in transit.
        (r"\bdelayed(?= (?:the )?(?:voting|vote|election|meeting|hearing|exams?)\b)", "postponed"),
        (r"\b(?:will begin|will start)\b", "will start"),
        (r"\b(?:shut down|closed down)\b", "closed down"),
    ):
        s = re.sub(pattern, replacement, s)
    return s


_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_REPORTER = r"(?:the )?(?:police|officials|authorities|the department|a spokesperson)"


def reported_fact(s):
    """Compare complete propositions while tolerating dates and attribution."""
    text = paraphrase(s)
    text = re.sub(rf"^{_REPORTER} (?:said|confirmed|announced) (?:that )?", "", text)
    text = re.sub(rf", {_REPORTER} (?:said|confirmed|announced)$", "", text)
    text = re.sub(rf"\b{_MONTH}\.? {_DAY},? (\d{{4}})\b",
                  lambda m: f"{int(m[2])} {m[1][:3]} {m[3]}", text)
    text = re.sub(rf"\b{_DAY} {_MONTH}\.?,? (\d{{4}})\b",
                  lambda m: f"{int(m[1])} {m[2][:3]} {m[3]}", text)
    text = re.sub(r"^on (\d{1,2} [a-z]{3} \d{4}),? (.+)$", r"\2 on \1", text)
    text = re.sub(r"\s+(?:on )?(\d{1,2} [a-z]{3} \d{4})$", r" on \1", text)
    # Preserve who acted on whom. Do not compare unordered sets of keywords.
    passive = re.fullmatch(r"(.+?) (?:was|were) (arrested|detained|rescued|approved|rejected|"
                           r"postponed|cancelled|released|announced|launched|inaugurated|opened|closed) by (.+)", text)
    if passive:
        obj, verb, actor = passive.groups()
        actor, sep, date = actor.partition(" on ")
        text = f"{actor.removeprefix('the ')} {verb} {obj}{sep}{date}"
    return re.sub(r"\bthe (?=\w)", "", text)


def compare(a, b):
    if max(len(a), len(b)) > 500 or RISK.search(a + " " + b):
        return
    left, right = status_fact(a), status_fact(b)
    if left and right and left[:2] == right[:2]:
        return "Supported" if left == right else "Contradicted"
    x, y = paraphrase(a), paraphrase(b)
    if x == y or reported_fact(x) == reported_fact(y):
        return "Supported"
    if re.search(r"\b(?:not|never|or|and|about|over|under|more|less|at least|up to)\b", x):
        return
    for first, second in (("open", "closed"), ("approved", "rejected")):
        if first == "open" and not re.search(r"\b(?:is|are|was|were|will be) (open|closed)$", x):
            continue
        if len(re.findall(fr"\b(?:{first}|{second})\b", x)) == 1:
            for p, q in ((first, second), (second, first)):
                if re.sub(fr"\b{p}\b", q, x) == y and x != y:
                    return "Contradicted"
    # A different season or reporting period is not a conflicting figure.
    if re.search(r"\b(?:starts? on|opens? on|will start on|total (?:is|was)|final score was)\b", x):
        if len(NUM.findall(x)) == len(NUM.findall(y)) == 1 and NUM.sub("#", x) == NUM.sub("#", y):
            if not re.search(r"\b(?:19|20)\d\d\b", x + " " + y):
                return "Contradicted"


def annotate(sources, bodies):
    fingerprints = []
    timeline = []
    for n, (source, body) in enumerate(zip(sources, bodies), 1):
        host = urlsplit(source["url"]).hostname or ""
        source.update(domain=host, category=source_type(host))
        if source.get("timestamp"):
            try:
                day = datetime.fromtimestamp(source["timestamp"], timezone.utc).date().isoformat()
                timeline.append(dict(day=day, number=n))
            except (ValueError, OSError, OverflowError):
                pass
        if not body or source["reason"] != "Article text checked":
            continue
        words = normalize(" ".join(body)[:16000]).split()
        if len(words) < 20:
            continue
        shingles = set(zip(words, words[1:], words[2:], words[3:], words[4:]))
        for number, previous in fingerprints:
            if len(shingles & previous) >= .82 * len(shingles | previous):
                source["duplicate_of"] = number
                break
        else:
            fingerprints.append((n, shingles))
    return sorted(timeline, key=lambda x: x["day"])

