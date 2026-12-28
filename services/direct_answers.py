"""Small, extractive fallback for unambiguous facts with a known sentence form.

Only the slots come from the article. Never infer a negative from an omitted
fact, splice two reports together or complete an answer from the question.
"""
import re

from services.discovery import concepts


PERSON = r"[A-Z][\w’'-]+(?: (?:[A-Z]\.|[A-Z][\w’'-]+)){1,3}"
PLACE = r"[A-Z][\w’-]+(?: [A-Z][\w’-]+){0,3}"
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DATE = rf"(?:{MONTH} \d{{1,2}},? \d{{4}}|\d{{1,2}} {MONTH} \d{{4}})"


def fact_pattern(q):
    """Return a sentence pattern and a renderer for the requested relation."""
    match = re.fullmatch(r"who (wrote|directed|composed|invented|founded) (.{2,90})", q, re.I)
    if match:
        verb, obj = match[1].lower(), re.escape(match[2])
        role = {"wrote": "author", "composed": "composer", "directed": "director",
                "invented": "inventor", "founded": "founder"}[verb]
        return (rf'^(?P<actor>{PERSON}) {verb} ["“]?(?P<object>(?i:{obj}))["”]?(?=[.,!]|$)',
                lambda m: f"The {role} of {m['object']} was {m['actor']}.")
    match = re.fullmatch(r"(?:what|who) is the ([a-z]+(?: [a-z]+)?) of (.{2,65})", q, re.I)
    if match:
        role, owner = map(re.escape, match.groups())
        return (rf"^(?P<value>{PLACE}) is the (?P<role>(?i:{role})(?: city)?) of (?P<owner>(?i:{owner}))(?=[.,]|$)",
                lambda m: f"{m['owner']}'s {m['role']} is {m['value']}.")
    match = re.fullmatch(r"where (?:was|were) (?:the )?(.{3,80}) held", q, re.I)
    if match:
        event = re.escape(match[1])
        return (rf"^(?:The )?(?P<event>(?i:{event})) (?:was|were) held in (?P<place>{PLACE})(?=[.,]| from | on |$)",
                lambda m: f"{m['place']} hosted the {m['event']}.")
    match = re.fullmatch(r"when was (.{2,80}) (born|founded|established|launched|released|opened)", q, re.I)
    if match:
        subject, action = re.escape(match[1]), match[2].lower()
        return (rf"^(?P<subject>(?i:{subject})) was {action} on (?P<day>{DATE})(?=[.,]|$)",
                lambda m: f"On {m['day']}, {m['subject']} was {action}.")
    match = re.fullmatch(r"when did (.{2,65}) ([a-z]{3,}) ((?:on|in|at|to|from) .{2,50})", q, re.I)
    if match:
        actor, verb, obj = match.groups()
        past = re.escape(verb + ("d" if verb.endswith("e") else "ed"))
        return (rf"^(?P<actor>(?i:{re.escape(actor)})) (?P<action>(?i:{past} {re.escape(obj)})) on (?P<day>{DATE})(?=[.,]|$)",
                lambda m: f"On {m['day']}, {m['actor']} {m['action']}.")
    match = re.fullmatch(r"(?:who won|did (.{2,50}) win) (?:the )?(.{3,75})", q, re.I)
    if match:
        event = re.escape(match[2])
        def winner(m):
            prefix = ""
            if match[1]:
                if m["actor"].casefold() == match[1].casefold():
                    prefix = "Yes. "
                elif re.search(rf"\b(?:beating|defeating) {re.escape(match[1])}\b", m.string, re.I):
                    prefix = "No. "
                else:
                    return None
            return f"{prefix}{m['actor']} was the winner of the {m['event']}."
        return (rf"^(?P<actor>{PLACE}) won the (?P<event>(?i:{event}))(?=[.,]| in |$)", winner)
    return None


def question_focus(query):
    """Separate the main question from a following reason or background clause."""
    match = re.match(r"^(?:is|are|was|were|did|do|does|has|have|had|will) (.+?) "
                     r"(?:over|regarding|concerning|because of|about|following|after)\b", query, re.I)
    if not match:
        return []
    main = re.split(r"\s+(?:in|at|near|across|by|from)\s+", match[1], maxsplit=1, flags=re.I)[0]
    return [w for w in concepts(main) if w not in ("there", "any", "some", "ever", "been")][:3]


# Subject, verb and object must be bound in a single clause. Only use
# reversible constructions whose active and passive senses are unambiguous.
VERBS = {
    "buy": ("bought|purchased|acquired", "sold to|bought by|purchased by|acquired by", "acquired"),
    "hire": ("hired|recruited", "hired by|recruited by", "hired"),
    "acquire": ("acquired|bought|purchased", "acquired by|sold to|purchased by", "acquired"),
    "approve": ("approved", "approved by", "approved"),
    "reject": ("rejected", "rejected by", "rejected"),
    "launch": ("launched", "launched by", "launched"),
    "publish": ("published", "published by", "published"),
    "build": ("built", "built by", "built"),
    "found": ("founded", "founded by", "founded"),
    "sign": ("signed", "signed by", "signed"),
}
NAME = r"[A-Z][\w’'-]*(?: [A-Z][\w’'-]*){0,4}"


def actor_relation(q, records, caution):
    verbs = "|".join(VERBS)
    match = re.fullmatch(rf"did (.{{1,65}}?) ({verbs}) (.{{2,70}}?)(?: (?:in|for|during|at) (.{{2,65}}))?", q, re.I)
    if not match:
        return []
    actor, verb, obj, context = match.groups()
    verb = verb.lower()
    if not re.fullmatch(NAME, actor) or not re.fullmatch(NAME, obj):
        return []
    active, passive, action = VERBS[verb]
    named = re.escape(obj)
    patterns = (rf"^(?P<actor>{NAME}) (?:has |have )?(?:{active}) (?P<object>(?i:{named}))",
                rf"^(?P<object>(?i:{named})) (?:has been |was )?(?:{passive}) (?P<actor>{NAME})")
    facts = {}
    for r in records:
        text = r["text"]
        if caution(r) or re.search(r"\b(?:if|unless|mock|except|but|would|could)\b|\?", text, re.I):
            continue
        if context:
            required = set(concepts(context)) - {"season"}
            if not required <= set(concepts(text)) or len(set(re.findall(r"\b(?:19|20)\d\d\b", text))) > 1:
                continue
        for pattern in patterns:
            m = re.match(pattern + r"(?=[.,]|$| (?:for|at|in|during|on) )", text)
            if not m:
                continue
            subject = m["actor"]
            initials = "".join(w[0] for w in subject.split())
            same = actor.casefold() == subject.casefold() or (len(initials) >= 3 and initials == actor.upper())
            fee = re.match(r" for ((?:₹|\$|£|€|Rs\.?)\s*\d+(?:\.\d+)?(?: (?:crore|lakh|million|billion))?)\b",
                           text[m.end():], re.I)
            years = re.findall(r"\b(?:19|20)\d\d\b", context or "")
            period = f" in {years[0]}" if years and context == years[0] else ""
            cost = f" for {fee[1]}" if fee else ""
            # An alternative actor does not by itself disprove the premise.
            prefix = "Yes. " if same else ""
            if fee and action == "acquired":
                answer = f"{prefix}{subject} paid {fee[1]} to acquire {m['object']}{period}."
            else:
                answer = f"{prefix}{subject} {action} {m['object']}{cost}{period}."
            facts.setdefault(answer, []).append(r)
    if len(facts) == 1:
        answer, refs = next(iter(facts.items()))
        return [(answer, refs[:2])]
    return []


def concise_fact(question, draft, evidence=""):
    """Rephrase a validated single fact when the draft echoed a source.

    Only move intact time adjuncts or omit wording already in the question.
    Do not infer a new subject, tense, number or polarity.
    """
    question = " ".join(question.strip(" ?.").split())
    # Long relative clauses in an identity question can force a near-verbatim
    # answer. Keep the named subject and its role when both are explicit.
    role = re.match(r"who (has|had|holds|held) (?:the )?([a-z]+(?: [a-z]+){0,2}) "
                    r"(?:over|of|for|in|at|on)\b", question, re.I)
    if role:
        verb = {"has": "has|holds", "holds": "has|holds", "held": "had|held", "had": "had|held"}[role[1].lower()]
        phrase = rf"({NAME}) ({verb}) (?:the )?({re.escape(role[2])})\b"
        subject = re.match(phrase, draft)
        if subject and re.search(rf"\b{re.escape(subject[1])} (?:{verb}) (?:the )?{re.escape(subject[3])}\b", evidence):
            return f"{subject[1]} {subject[2]} {subject[3]}."
    kind = re.match(r"(?:what|which) ([a-z]+) (is|was)\b", question, re.I)
    if kind:
        subject = re.match(rf"(The {NAME} (?i:{re.escape(kind[1])})) (?:by|is|was)\b", draft)
        if subject and subject[1][4:].lower() in evidence.lower():
            return f"It {kind[2].lower()} the {subject[1][4:]}."
    # A yes/no answer often repeats a long description and incidental details.
    # Retain the named participants and the same action in the same order.
    if re.match(r"did\b", question, re.I):
        fact = re.fullmatch(
            rf"Yes[,.] ({NAME}) ([a-z]+ed) (?:[A-Z]\w+ [a-z-]+ )?({NAME}) "
            r"(?:for|at|in|on|during) [^,;.!?]+[.]?", draft)
        if fact:
            actor, action, obj = fact.groups()
            if (re.search(rf"\b{re.escape(obj)}\b", question, re.I)
                    and re.search(rf"\b{re.escape(actor)}(?: \([A-Z]+\))? (?:has |have )?{action} "
                                  rf"(?:the [a-z]+ of )?(?:[A-Z]\w+ [a-z-]+ )?{re.escape(obj)}\b", evidence)):
                return f"Yes, {actor} {action} {obj}."
    who = re.fullmatch(r"who (may|can|could|should|would|must) (.{3,180})", question, re.I)
    if who:
        subject = re.fullmatch(rf"((?:An? |The )?[\w'-]+(?: [\w'-]+){{0,4}}) "
                               rf"{who[1]} {re.escape(who[2])}[.]?", draft, re.I)
        if subject:
            return f"{subject[1]} {who[1].lower()} do so."
    if re.match(r"^(?:when|(?:in |on )?(?:what|which) (?:day|year|decade|month|century|date))\b", question, re.I):
        clause = re.fullmatch(rf"({NAME}) ([a-z][\w -]{{1,75}}?) (in|on|during) "
                              rf"((?:the )?\d{{4}}s?|{DATE})[.]?", draft)
        if clause:
            subject = clause[1]
            if subject.lower() in question.split() or subject in ("The", "An", "These", "Those"):
                subject = subject.lower()
            return f"{clause[3].capitalize()} {clause[4]}, {subject} {clause[2]}."
    return None


def direct_answer(value, records, caution):
    query = " ".join(value.strip(" ?.!").split())
    if len(query) > 180:
        return []
    rule = fact_pattern(query)
    if not rule:
        return actor_relation(query, records, caution)
    pattern, render = rule
    answers = {}
    for row in records:
        if caution(row) or re.search(r"\b(?:if|but|however|fictional|satire|hoax|myth|mock)\b", row["text"], re.I):
            continue
        match = re.match(pattern, row["text"])
        if match and (answer := render(match)):
            answers.setdefault(answer, []).append(row)
    if len(answers) != 1:
        return []
    answer, refs = next(iter(answers.items()))
    return [(answer, refs[:2])]
