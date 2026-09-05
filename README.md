# NewsGurad — News Aggregation & Fake News Detection System

**Project Type:** Web-based News Aggregation and Fake News Detection System
**Development Level:** BCA 3rd Year Student Project
**Status:** Actively being debugged and improved

This document is the full, up-to-date master reference for NewsGurad — what the
project is, how it's built, and a complete log of every change made to it so
far, with the reasoning behind each fix.

---

## 1. What NewsGurad Does

A user browses or searches for news, opens an article, and NewsGurad
automatically analyzes whether the article is likely **REAL**, **FAKE**, or
**UNCERTAIN** — without requiring the user to click an "Analyze" button.

The system deliberately does **not** rely on a single ML model. Early testing
showed that a machine learning classifier alone can confidently mislabel a
perfectly legitimate article (a real example: a genuine American Cancer
Society article was flagged FAKE at ~58% confidence) simply because its
writing style didn't match the model's training data. So NewsGurad combines:

1. A local, fast ML classifier (style-based signal)
2. Full article text extraction (so analysis isn't limited to a short snippet)
3. Cross-source web search for independent evidence
4. Gemini, given that real evidence, reasoning about whether the article's
   claims are supported or contradicted

**Final weighting:** ML = 20%, Evidence Verification = 80%.

---

## 2. Technology Stack

| Layer | Technology |
|---|---|
| Backend | Python + Flask |
| Frontend | HTML + CSS + JavaScript + Jinja2 |
| Machine Learning | TF-IDF + Logistic Regression (scikit-learn, joblib) |
| News API | GNews API |
| Article extraction | Trafilatura / custom extraction |
| AI verification | Google Gemini API (`gemini-3.7-flash`) |
| Web verification | GNews + Google News RSS |

**Environment:** Python 3.13.5, Windows, `venv`. Flask runs at
`http://127.0.0.1:5000`.

---

## 3. Project Structure

```text
NewsGurad/
│
├── venv/
│
├── data/
│   ├── Fake.csv
│   └── True.csv
│
├── templates/
│   ├── index.html
│   ├── news.html
│   └── detect.html
│
├── static/
│   └── css/
│       └── style.css
│
├── services/
│   ├── __init__.py
│   └── news_api.py          ← GNews, Google News RSS, evidence pipeline
│
├── ml/
│   ├── fake_news_detector.py
│   └── fake_news_model.pkl
│
├── article_extractor.py
├── gemini_verifier.py         ← Gemini evidence-analysis call
├── .env
└── app.py                     ← Flask routes, scoring/combination logic
```

---

## 4. How a Detection Runs (End-to-End)

```text
1. User opens an article
2. Full article text is downloaded and extracted (Trafilatura)
3. ML model predicts REAL/FAKE + confidence on the extracted text
4. In parallel: GNews + Google News RSS are searched for independent
   evidence about the same claims
5. Evidence is deduplicated, and articles from the same publisher as the
   original are excluded (not "independent" evidence)
6. A simple keyword heuristic gives evidence a rough supporting/
   contradicting/unclear label
7. Gemini is given the article + the real evidence, and returns its own
   REAL / FAKE / UNCERTAIN verdict with a confidence score, reasoning only
   from what it was actually shown (never inventing facts or sources)
8. The keyword heuristic and Gemini's verdict are blended into a single
   "verification score" (Gemini weighted much more heavily — see Fix #9)
9. ML's score (20%) and the verification score (80%) are combined into a
   final score
10. Final score → LIKELY REAL (≥70) / UNCERTAIN (30–70) / LIKELY FAKE (≤30)
```

---

## 5. Complete Change Log

Everything below was diagnosed and fixed in this session, in order. Each
entry states the file touched, the exact problem, why it happened, and what
changed.

---

### Fix 1 — Search bar returned no results

**File:** `app.py` — `/search` route

**Problem:** Typing anything into the search bar produced nothing, no matter
what was searched.

**Root cause:** `search_news()` (in `services/news_api.py`) already returns a
plain **list** of article dictionaries. But `app.py` treated the return value
as if it were a **dictionary** with an `"articles"` key:

```python
if "articles" in result:      # always False when result is a list
    news = result["articles"]
else:
    news = []                  # always executed
```

`"articles" in result` on a list checks whether the literal string
`"articles"` is one of the list's items — never true for a list of article
dicts. So `news` was silently always `[]`, even when GNews returned good
results.

**Fix:** Use the list returned by `search_news()` directly instead of
indexing into it as a dict.

---

### Fix 2 — Homepage showed no news

**File:** `app.py` — `/` route

**Problem:** Same symptom as Fix 1, but on the homepage.

**Root cause:** Identical bug pattern — `get_top_headlines()` also returns a
plain list, but the homepage route checked `"articles" in result` the same
incorrect way.

**Fix:** Same pattern as Fix 1 — use the returned list directly.

---

### Fix 3 — GNews daily quota kept running out

**File:** `services/news_api.py`

**Problem:** After some testing, GNews started returning `403 — request
limit reached for today` (confirmed directly from GNews's own error
response). Not a bug — a real, external rate limit — but development
(reloading the homepage repeatedly, re-testing searches) was burning through
it fast.

**Fix:** Added a simple in-memory cache (`_gnews_cache`, `_cache_get`,
`_cache_set`) with a 10-minute TTL. `get_top_headlines()` and `search_news()`
now check the cache before calling GNews, and only cache successful,
non-empty results (a failed/quota-exceeded call is never cached, so it
naturally retries next time instead of getting stuck). This doesn't fix the
quota limit itself — it just makes repeated requests during development
reuse recent results instead of spending quota on identical calls.

---

### Fix 4 — Search returned 200 OK but zero articles

**File:** `services/news_api.py` — `search_news()`

**Problem:** After Fix 3, GNews responded `200 OK` to searches like `ipl` or
`messi`, but `articles` came back empty.

**Root cause:** Added temporary debug logging that printed GNews's raw
response body, which revealed the real cause directly from GNews itself:

```json
"totalArticles": 54357,
"articlesRemovedFromResponse": {
  "historicalArticles": {
    "message": "10 articles were removed... historical data beyond 30 days
                is only available on paid plans."
  }
}
```

The search used `"sortby": "relevance"`, which can surface articles older
than 30 days. GNews's free tier silently **strips out** any article older
than 30 days before sending the response — so the "most relevant" matches
were all getting removed, leaving an empty list even though 54,357 real
matches existed.

**Fix:** Changed `"sortby": "relevance"` to `"sortby": "publishedAt"`, so
results are naturally recent and don't get stripped by the free-tier 30-day
filter.

---

### Fix 5 — Cross-source evidence search was slow

**File:** `services/news_api.py` — `search_related_news()`

**Problem:** Running detection on an article took a long time.

**Root cause:** Evidence search called four sources — GNews, DuckDuckGo,
Bing, Google News RSS — **sequentially**, each with its own hardcoded delay
(up to 13 requests + ~8.6 seconds of pure `time.sleep()`, one after another,
before Gemini was even called).

**Fix:** Wrapped each source's logic in its own function and ran all four
**concurrently** using `concurrent.futures.ThreadPoolExecutor`, instead of
waiting for each one to finish before starting the next. A timing simulation
confirmed roughly a 2.4x speedup from the sleep delays alone (real-world
speedup is likely larger, since real network latency is also now paid once
per batch instead of once per source).

---

### Fix 6 — DuckDuckGo and Bing removed from the evidence pipeline

**File:** `services/news_api.py`

**Investigation:** Asked directly "is GNews/DuckDuckGo/Bing/RSS really
helping?" — checked each source's actual code:

- **DuckDuckGo Lite** was requesting `https://lite.duckduckgo.com/l/` — which
  is DuckDuckGo's internal **redirect/link-wrapper** endpoint, not the real
  search page (`https://lite.duckduckgo.com/lite/`). This explains the
  project's own previously-documented "DuckDuckGo Lite results: 0" — it was
  hitting the wrong URL and had never actually been searching anything.
- **Bing** worked structurally (real HTML scraping, real results) but had
  zero relevance filtering, so it surfaced plenty of generic/irrelevant pages
  alongside genuine matches (matches the project's own documented "generic
  government homepage" noise problem).

**Decision (user's call):** Remove both from the active pipeline. `GNews` and
`Google News RSS` remain as the two evidence sources. The standalone
`search_duckduckgo_lite()` and `search_bing()` functions are left in the file,
unused, in case they're wanted again later — nothing was deleted, just no
longer called.

---

### Fix 7 — Gemini's actual verdict was being silently discarded (major fix)

**File:** `app.py` — inside `verify_news()`

**Problem:** User reported the biggest quality complaint: wrong final
verdicts (REAL marked FAKE, or vice versa).

**Root cause — a real, serious bug:** `gemini_verifier.py` always returns
one of exactly three verdict strings: `"REAL"`, `"FAKE"`, or `"UNCERTAIN"`.
But the code converting that verdict into a numeric score checked for
completely different strings:

```python
if gemini_verdict == "TRUE":       # Gemini never says "TRUE"
    gemini_real_score = gemini_confidence
elif gemini_verdict == "FALSE":    # Gemini never says "FALSE"
    gemini_real_score = 100 - gemini_confidence
else:
    gemini_real_score = 50         # this ALWAYS ran instead
```

Since Gemini never actually says `"TRUE"`/`"FALSE"`, this condition always
fell through to the `else` branch — **`gemini_real_score` was always 50
(neutral), no matter how confidently Gemini said REAL or FAKE.** Gemini's
real analysis was being computed correctly and then thrown away every single
time, replaced with a coin-flip value, before being blended into the final
score.

**Fix:** Changed the string checks to match Gemini's actual output:
`"TRUE"` → `"REAL"`, `"FALSE"` → `"FAKE"`. Verified with a simulation:
confident REAL now correctly pushes toward 90+, confident FAKE toward 10,
UNCERTAIN stays neutral at 50 (previously all three collapsed to 50).

---

### Fix 8 — Google News RSS redirect resolution failing 100% of the time

**File:** `services/news_api.py` — `search_google_news_rss()`

**Problem:** A real detection log showed Google News RSS returning 18
articles, but every single one got discarded with:
`Ignoring search-engine URL: https://news.google.com/rss/articles/...`

**Root cause:** `resolve_google_news_url()` only follows real HTTP 3xx
redirects. Modern Google News `/rss/articles/CBMi...` links use a
**client-side (JavaScript) redirect**, not a real HTTP redirect — so
`response.url` never actually changes, and the function silently falls back
to returning the original, useless Google link every time. With zero
survivable evidence, Gemini correctly returned `UNCERTAIN, confidence: 0` —
it wasn't wrong, it was accurately reporting "no evidence was given to me."

**Fix:** The RSS feed's own `<source url="...">` attribute (which points to
the real publisher's domain) was being read for its **text** (publisher
name) but never for its **url** attribute. Now, when the HTTP-redirect
approach fails, the code falls back to this `<source url="...">` attribute
instead of discarding the article. Verified via a parsing test that this
attribute is correctly extracted (e.g.
`https://timesofindia.indiatimes.com`). This still correctly gets filtered
out if it happens to be the same domain as the original article — it only
rescues genuinely different, independent publishers.

---

### Fix 9 — Rebalanced how much the crude keyword heuristic influences the score

**File:** `app.py` — inside `verify_news()`

**Context:** User asked for more accurate REAL/FAKE probabilities. The
`verification_score` (80% of the final result) is itself a blend of two
signals of very different quality:

- A naive keyword scanner that flags evidence as "contradicting" if words
  like `"denied"`, `"false"`, `"rejected"` appear **anywhere** in the
  evidence text — regardless of what's actually being denied, or whether
  it's even about the same claim.
- Gemini's actual evidence-grounded reasoning (now fixed by Fix 7).

The blend was **40% keyword heuristic / 60% Gemini** — giving a genuinely
blunt, easily-misled heuristic 40% of the vote against a much more reliable,
evidence-reasoned signal.

**Fix:** Changed the blend to **15% keyword heuristic / 85% Gemini**.
Simulated before/after with realistic conflict scenarios:

| Scenario | Old (40/60) | New (15/85) |
|---|---|---|
| Gemini confidently FAKE, heuristic noisily disagrees | 32 → "UNCERTAIN" | 18.25 → correctly "LIKELY FAKE" |
| Gemini confidently REAL, heuristic noisily disagrees | 68 → "UNCERTAIN" | 81.75 → correctly "LIKELY REAL" |
| No evidence at all (neutral/neutral) | 50 | 50 (unaffected) |

Before this fix, the blunt keyword scanner was pulling genuinely confident,
evidence-based Gemini verdicts back into "UNCERTAIN" territory in exactly
these kinds of conflicts. Fallback behavior (when Gemini is unavailable) is
unchanged — it still uses the keyword heuristic alone in that case.

---

### Confirmed, not a bug — Gemini model name

**File:** `gemini_verifier.py`

User asked whether a real Gemini model was actually being used. Confirmed via
web search: `gemini-3.7-flash` is a real, currently GA (generally available)
Google model, released August 13, 2026. No change needed — this part of the
architecture was already correct.

---

### Discussed, not yet implemented — ML model replacement

User asked about replacing the ML model entirely for better accuracy.
Discussed trade-offs (swap classifier only vs. embeddings-based model vs.
fine-tuned transformer vs. improving the training dataset) and recommended
an **embeddings + classifier** approach (e.g. `sentence-transformers`
embeddings + Logistic Regression/SVM) as the best effort-to-accuracy ratio if
pursued later. Also discussed ML vs. LLM-only verification — concluded the
current architecture (LLM reasoning over *retrieved evidence*, not the LLM's
own memorized "knowledge") is the most trustworthy shape, and recommended
keeping ML as a small, fast, independent secondary signal rather than
replacing either component outright.

**Status:** Parked at the user's request — no code changed for this item.

---

## 6. Known Remaining Issues (Not Yet Fixed)

These are still open, in rough priority order:

1. **Keyword-based support/contradiction detector is still crude.** It scans
   evidence text for words like "denied," "confirmed," "reported" without
   checking whether they actually relate to the article's specific claim.
   Fix 9 reduced its influence but didn't fix its underlying logic.
2. **ML model is still TF-IDF + Logistic Regression**, trained on a static,
   dataset-specific vocabulary — known to sometimes misfire on real-world
   articles whose writing style differs from the training set. An
   embeddings-based upgrade was discussed but not implemented.
3. **ML confidence is not calibrated** — sklearn's raw `predict_proba` output
   isn't guaranteed to reflect true real-world probability, especially on
   out-of-distribution articles. `CalibratedClassifierCV` was suggested as a
   future option but would require retraining.
4. **DuckDuckGo and Bing are fully removed**, not fixed — if broader evidence
   coverage is wanted later, DuckDuckGo's endpoint bug (Fix 6) would need
   fixing and Bing would need relevance filtering before being worth
   re-adding.
5. **Duplicate Gemini log header and a benign SDK warning** ("Direct use of
   automatic function calling (AFC)...") were noticed in logs but are purely
   cosmetic — not functional bugs.

---

## 7. Project Philosophy (For Any AI or Developer Continuing This Work)

- Do not rebuild the project from scratch.
- Do not remove working features unnecessarily.
- Preserve the current folder structure.
- Make the smallest necessary change for each fix.
- Test one change at a time; wait for confirmation before moving to the next.
- Never assume an API is broken before checking its actual raw response.
- Never expose API keys.
- Explanations should stay simple and direct — this is a student project,
  not a production system, and every fix should be easy to verify by
  restarting Flask and watching the terminal output.
