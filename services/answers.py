"""Direct, cited answers derived from source text rather than model arithmetic."""
import re
from datetime import date


def age_subject(query):
    q = " ".join(query.lower().strip(" ?!.").split())
    q = re.sub(r" (?:now|today|right now)$", "", q)
    q = re.sub(r"^(?:tell me |please tell me |what is |what's )", "", q)
    match = re.fullmatch(
        r"(?:(?:the )?(?:current )?age of |how old is )(.+?)"
        r"|(.+?)(?:'s|’s)? (?:current )?age", q)
    if not match:
        return None
    name = match[1] or match[2]
    if re.fullmatch(r"[a-z][a-z'’-]*(?: [a-z][a-z'’-]*){1,4}", name):
        return name


MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
BIRTH = re.compile(
    rf"(?:born|date of birth|dob)\s*[:\-]?\s*(?:on\s+)?"
    rf"(?:(?:({DAY})\s+({MONTH})|({MONTH})\s+({DAY})),?\s+(\d{{4}})|(\d{{4}})-(\d\d)-(\d\d))\b", re.I)


def birth_date(match):
    if match[6]:
        return date.fromisoformat("-".join(match.group(6, 7, 8)))
    month = (match[2] or match[3])[:3].lower()
    number = "jan feb mar apr may jun jul aug sep oct nov dec".split().index(month) + 1
    return date(int(match[5]), number, int(re.match(r"\d+", match[1] or match[4])[0]))


def profile_birth(page):
    """Read labelled profile fields even when the date is outside a paragraph."""
    heading = page.find("h1")
    if not heading:
        return []
    name = heading.get_text(" ", strip=True)
    if not re.fullmatch(r"[A-Za-z'’ -]{3,80}", name):
        return []
    for label in page.find_all(string=re.compile(r"^\s*(?:born|date of birth|dob):?\s*$", re.I), limit=3):
        field = label.find_next(string=lambda s: s and s.strip())
        if field:
            pair = f"{label.strip()} {field.strip()}"
            match = BIRTH.match(pair)
            if match:
                return [f"{name} {match[0]}"]
    return []


def direct(text, basis, refs):
    refs = sorted(set(refs))
    return dict(summary=text, summary_basis=basis, summary_rejected=False,
                summary_parts=[dict(text=text, refs=refs)], summary_sources=refs,
                summary_source=refs[0] if refs else None)


def age_answer(name, sources, bodies, today=None):
    today = today or date.today()
    births = {}
    subject = re.compile(r"(?<!\w)" + re.escape(name) + r"(?:['’]s)?\s*(?:\(|,|:|-)?\s*(?:who )?(?:was |is )?$", re.I)
    for n, (source, body) in enumerate(zip(sources, bodies), 1):
        if source.get("reason", "").startswith(("Feed description", "Headline only")):
            continue
        profile = re.match(re.escape(name) + r"\b.*\b(profile|biography|bio)\b", source["title"], re.I)
        for paragraph in body:
            line = " ".join(paragraph.split())
            for match in BIRTH.finditer(line):
                prefix = line[:match.start()]
                person = subject.search(prefix)
                if not person and not (profile and not prefix):
                    continue
                if re.search(r"\b(?:false|incorrect|rumou?r|fake|denied|not true|debunked|died|deceased)\b", line, re.I):
                    continue
                try:
                    dob = birth_date(match)
                except ValueError:
                    continue
                if dob > today or today.year - dob.year > 125:
                    continue
                births.setdefault(dob, []).append(n)
                quote = line[person.start() if person else 0:match.end()]
                if quote not in source.setdefault("summary_quotes", []):
                    source["summary_quotes"].append(quote)
    if len(births) != 1:
        if births:
            return direct("The sources give different birth dates, so I can’t confirm the age.",
                          "Different accounts", [n for group in births.values() for n in group])
        return direct(f"I couldn’t verify a full birth date for {name.title()} to calculate the age.",
                      "Insufficient evidence", [])
    dob, refs = next(iter(births.items()))
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return direct(f"{name.title()} is {age} years old as of {today.day} {today:%B %Y}, "
                  f"based on a birth date of {dob.day} {dob:%B %Y}.", "Calculated age", refs)


def verification_request(text):
    """Extract a proposition only when the user explicitly requests a verdict."""
    match = re.fullmatch(
        r"(?:is (?:it|this) true that|is this (?:news )?true[:?]|fact[ -]?check|verify(?: this claim)?|true or false)"
        r"[\s:,-]+(.+?)|(.+?)[\s?,:.-]+(?:(?:is (?:it|this|that) )?(?:true or false|real or fake)|is (?:it|this|that) (?:true|fake))",
        text.strip(" ?!."), re.I)
    return (match[1] or match[2]).strip(" ?!.") if match else None


def verdict(claims, sources, digest):
    """Use direct claim comparisons for verdicts. A generated answer is never proof."""
    refs = sorted({r["number"] for c in claims for r in c["refs"]})
    def result(label, reason):
        return dict(verdict=label, assessment=reason, verdict_sources=refs)

    if not sources:
        return result("No evidence found", "The search returned no relevant reports. This does not establish that the claim is false.")
    if not claims:
        refs = digest.get("coverage_sources", digest["summary_sources"])
        if digest["summary_basis"] == "Different accounts":
            return result("Mixed evidence", "The cited reports disagree about the same detail.")
        if refs:
            return result("Relevant coverage found", "These sources cover the topic. No individual claim was scored.")
        return result("Unverified", "The available links did not establish the requested details.")

    labels = {c["label"] for c in claims}
    if "Mixed" in labels:
        return result("Mixed evidence", "Direct passages both support and dispute the same statement.")
    if {"Supported", "Contradicted"} <= labels:
        return result("Partially true", "Separate statements have supporting and contradicting evidence. See each claim below.")
    if labels == {"Supported"}:
        return result("Supported", "Direct reporting supports each sampled statement.")
    if labels == {"Contradicted"}:
        if len(claims) == 1:
            for n in refs:
                source = sources[n-1]
                if source.get("category") != "Fact-check publisher":
                    continue
                for passage in source["passages"]:
                    if passage["label"] != "Contradicted":
                        continue
                    text = passage["text"].lower().rstrip(" .!")
                    if text.endswith(" is misleading") or text.startswith("misleading claim:"):
                        return result("Misleading", "A cited fact-check explicitly identifies the claim as misleading.")
                    if text.endswith((" is false", " is not true")) or text.startswith("false claim:"):
                        return result("False", "A cited fact-check explicitly rejects this exact statement.")
        return result("Contradicted", "The cited passages give a different account of the sampled statements.")
    return result("Unverified", "At least one statement lacks a direct passage that supports or contradicts it.")
