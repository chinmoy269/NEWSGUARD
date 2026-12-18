"""Read the IPL's live team listing for narrow present-tense role questions."""
import re
import time
import os
from functools import lru_cache

from services.article_reader import ArticleUnavailable, read_article_page

TEAMS = {
    "kkr": "Kolkata Knight Riders", "csk": "Chennai Super Kings",
    "mi": "Mumbai Indians", "dc": "Delhi Capitals", "gt": "Gujarat Titans",
    "lsg": "Lucknow Super Giants", "pbks": "Punjab Kings",
    "rr": "Rajasthan Royals", "rcb": "Royal Challengers Bengaluru",
    "srh": "Sunrisers Hyderabad",
}


@lru_cache(maxsize=0 if os.getenv("NEWSGUARD_PRODUCTION") == "1" else 20)
def listing(team, url, bucket):
    page = read_article_page(url, allow_redirects=False)
    if not page.title or team.casefold() not in page.title.get_text(" ", strip=True).casefold():
        raise ValueError()
    names = set()
    for label in page.find_all(string=re.compile(r"^\s*Captain\s*:?\s*$", re.I)):
        node = label.parent
        for _ in range(3):
            if not node:
                break
            text = " ".join(node.stripped_strings)
            match = re.fullmatch(r"Captain\s*[:\-]?\s+([A-Z][A-Za-z'’.-]+(?:\s+[A-Z][A-Za-z'’.-]+){1,3})", text)
            if match and not re.search(r"\b(Coach|Owner|Venue|Announced|TBD)\b", text):
                names.add((match[1], text))
                break
            node = node.parent
    if len(names) != 1:
        raise ValueError()
    return names.pop()


def current_captain(question):
    q = " ".join(question.casefold().strip().rstrip("?.").replace("’", "'").split())
    if re.search(r"\b(former|past|next|future|new|vice|stand|acting|previous|last|first|ever|not|still|going|will|was|would|could|should|be|become|women|temporary)\b", q):
        return None
    for code, team in TEAMS.items():
        club = rf"(?:{code}|{team.lower()})(?:'s)?"
        role = rf"(?:(?:a|the) )?(?:current )?(?:{club} (?:current )?captain|captain (?:of|for) (?:the )?{club})"
        match = re.fullmatch(rf"(?:who is |who's |is (?P<name>[a-z]+(?: [a-z]+){{0,3}}?) ){role}", q)
        if not match:
            match = re.fullmatch(rf"(?P<name>[a-z]+(?: [a-z]+){{0,3}}?) is {role}", q)
        if not match:
            continue
        url = "https://www.iplt20.com/teams/" + team.lower().replace(" ", "-")
        try:
            captain, passage = listing(team, url, int(time.time() // 600))
        except (ArticleUnavailable, ValueError, OSError):
            return None
        candidate = match["name"]
        prefix = "Yes. " if candidate == captain.casefold() else ""
        # Avoid definitive denials for nicknames, initials or misspellings.
        answer = f"{prefix}The IPL team page lists {captain} as captain of {team} ({code.upper()})."
        source = dict(publisher="Indian Premier League", title=team, date="", url=url,
                      reason="Official team listing", label="MATCH FOUND", group=1,
                      passages=[], summary_quotes=[passage])
        return dict(status="MATCH FOUND", claim=question, query=q, claims=[], supported=0,
                    notices=[], sources=[source], summary=answer,
                    summary_basis="Official team listing · No season specified",
                    summary_parts=[dict(text=answer, refs=[1])], summary_sources=[1],
                    summary_source=1)
    return None
