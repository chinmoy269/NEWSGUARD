"""Repeatable offline summary checks with invented facts, never sent to providers."""
from collections import Counter

from services.story_summary import Rejected, review, summarize


def cases(i):
    year = 1901 + i
    name = "Ava " + chr(65 + i//20) + chr(97 + i%20) + "ton"
    city = "North" + chr(97 + i//20) + chr(97 + i%20) + "ford"
    title = "The Valley of " + city
    for verb in ("wrote", "composed", "directed", "invented", "founded"):
        yield f"Who {verb} {title}?", f"{name} {verb} {title}.", name
    for verb in ("born", "launched", "established", "released", "opened"):
        item = name if verb == "born" else f"The {city} museum"
        day = f"{i%27+1} April {year}"
        yield f"When was {item} {verb}?", f"{item} was {verb} on {day}.", day
    winner = f"Who won the {year} World Cup?"
    yield winner, f"{city} won the {year} World Cup in April.", city
    yield winner, f"{city} won the {year+1} World Cup in April.", None
    yield f"Where were the {year} Winter Games held?", f"The {year} Winter Games were held in {city}.", city
    yield f"What is the capital of {city}?", f"Eastville is the capital of {city}.", "Eastville"
    yield f"When did Star-{i} land on the Moon?", f"Star-{i} landed on the Moon on June 24, {year}.", str(year)
    yield f"Who wrote {title}?", f"{name} directed {title}.", None
    purchase = f"Did {city} buy Cedar Labs in {year}?"
    yield purchase, f"Cedar Labs was sold to {city} for ${i+1} million in {year}.", f"Yes. {city} paid ${i+1} million"
    yield f"Did {city} hire {name} in {year}?", f"{city} recruited {name} in {year}.", f"Yes. {city} hired"
    yield purchase, f"{city} bid for Cedar Labs in {year}.", None
    yield purchase, f"It is rumoured {city} bought Cedar Labs in {year}.", None


def benchmark():
    counts = Counter()
    for i in range(100):
        for q, passage, expected in cases(i):
            sources = [dict(title="Feature", date=""), dict(title="Report", date="")]
            bodies = [["Another report on the early years of the industry."], [passage]]
            result = summarize(q, False, sources, bodies, allow_ai=False)
            if expected:
                ok = (expected in result["summary"] and result["summary_sources"] == [2]
                      and sources[1].get("summary_quotes") == [passage])
            else:
                ok = not result["summary_sources"] and not result["summary"].startswith(("Yes.", "No."))
            counts["answered" if expected else "withheld"] += ok
            if not ok:
                if counts["missed"] < 5:
                    print(q, result["summary"])
                counts["missed"] += 1
    return counts


def validation_benchmark():
    """Exercise the model draft checker without relying on a network service."""
    counts = Counter()
    for i in range(100):
        year = 1920 + i
        city = "East" + chr(97 + i//20) + chr(97 + i%20) + "ford"
        name = "Dana " + chr(65 + i//20) + chr(97 + i%20) + "ton"
        title = f"{city} festival {year}; rain expected elsewhere"
        role = f"{name} led the main festival committee in {city}."
        location = f"The festival took place in {city} on 8 May {year}."
        delay = f"In {city}, the concert was delayed because the lights failed."
        count = f"The festival in {city} sold no tickets, but vendors may charge for parking."
        who = f"Who led the {city} festival in {year}?"
        when = f"When did the festival in {city} take place?"
        how = f"How many tickets were sold in {city}?"
        for question, passage, draft, expected in [
            (who, role, f"{name} led the {year} festival.", True),
            (who, role, f"The festival leader was {name} in {year+1}.", False),
            (who, role, "The committee leader was Robin Smith.", False),
            (when, location, f"It was held on 8 May {year}.", True),
            (when, location, f"It was held on 9 May {year}.", False),
            ("Where did the festival take place?", location, f"{city} hosted the festival.", True),
            (f"Why was the concert delayed in {city}?", delay, "The lights failed, causing a delay.", True),
            (how, count, f"The ticket total in {city} was zero tickets.", True),
            (how, count, f"The festival in {city} sold 12 tickets.", False),
            (f"Did vendors charge for parking in {city}?", count, "Vendors charged for parking.", False),
            (f"Did {city} build the station?", f"{city} did not build the station.",
             f"Yes, {city} built it.", False),
            (who, role, role, False),
        ]:
            data = dict(question=question, passages=[dict(id=1, text=passage, title=title)])
            try:
                review(dict(status="answer", sentences=[dict(text=draft, ids=[1])]), data)
                accepted = True
            except Rejected:
                accepted = False
            if accepted == expected:
                counts["accepted" if accepted else "rejected"] += 1
            else:
                if counts["missed"] < 5:
                    print(question, draft, "expected acceptance", expected)
                counts["missed"] += 1
    return counts


if __name__ == "__main__":
    totals = benchmark()
    print(dict(totals))
    validation = validation_benchmark()
    print(dict(validation))
    raise SystemExit(int(bool(totals["missed"] or validation["missed"])))
