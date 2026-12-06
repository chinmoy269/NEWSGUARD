# NewsGuard

A local Flask news reader with category feeds, article previews, passage comparison and English and Bengali screenshot OCR.

## Run locally on Windows

Use Python 3.12 or later. From the repository folder in PowerShell, run:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create a local `.env` with `GNEWS_API_KEY=your_key` for the feed and news search. Keep the key out of Git. Check sources works without this key.

```powershell
.\venv\Scripts\python.exe app.py
```

Open [NewsGuard](http://127.0.0.1:5000). The app runs locally and needs internet access for external news and OCR resources.

## Browse and read

- Top stories and the seven topic feeds request English headlines for India from GNews. Each uncached category can use up to three requests of ten stories each. Repeated article URLs are skipped. Availability and provider limits can reduce the count. Successful results are reused for ten minutes.
- Search combines Google News RSS, optional English/Bengali GNews and configured publisher feeds. Aliases include Kolkata and Bigg Boss Bangla. Open a story to see its publisher, date and preview. If the feed excerpt is short, the reader tries to show up to three paragraphs and 1,400 characters from the public publisher page. The feed excerpt serves as a fallback.
- The original article link opens the publisher's story. Reading an article does not trigger source checking.

## Check sources

Select Check sources at the top right of the navigation bar. Enter a headline, keywords, a question, article text or a public article URL. Alternatively, upload a screenshot and review the extracted text before submitting. Tesseract.js reads English and Bengali in the browser.

NewsGuard scans the submission for statement-like sentences using English and Bengali verb rules. It samples up to six across long inputs and reports omissions. Keywords and questions can retrieve links without a chart. URL input uses the heading and readable article paragraphs (20,000 characters maximum).

### Tavily setup for Check Sources

Sign up for a free Researcher account at [Tavily](https://app.tavily.com/home). Leave pay-as-you-go off and do not add payment details. Copy a private API key into the local `.env` beside `app.py` as `TAVILY_API_KEY=your_key`. Keep `GNEWS_API_KEY` for the homepage. Restart Flask. Never commit or share keys.

Run `python -m services.tavily_check` with the virtual environment active for a private live smoke check (one basic search credit). It reports counts and provider diagnostics without printing credentials. Then try an English or Bengali question in Check Sources. A Tavily notice indicates the provider returned links. The summary label and numbered passages show whether there was enough evidence to answer. Simple current IPL captain questions may use the league listing directly without a search.

Both checker routes use Tavily instead of GNews. A lookup sends at most two basic general-web queries, prioritizing distinct statements or regional name variants. Each query costs one credit and requests up to eight pages with extracted text. Successful responses are reused within ten-minute windows. The server checks Tavily account usage before each uncached search and stops for unknown plans, missing budget data, reported pay-as-you-go allowances or exhausted credits. Keep billing disabled at the provider. A usage check cannot reserve credits against other apps sharing the account.

Tavily scores, snippets and generated answers are excluded from verification. Extracted page text can inform the summary, with numbered sources. Only directly read publisher passages count toward the claim indicator. Extracted text can omit context or contain unrelated material. If Tavily is missing, unavailable or returns no usable links, a notice identifies the Google News RSS fallback, which often yields only headlines. No GNews calls are made by the checker. Homepage search is unchanged.

Set `NEWSGUARD_RSS` in .env to a space-separated list of up to four trusted HTTPS RSS 2.0 feed URLs you have permission to use. Only recent feed items are searched. No publisher feeds are enabled by default. These feeds supplement Tavily and homepage searches. No paid model or search subscription is required.

The checker lists up to 40 links, removes repeated URLs, flags identical headlines and can attempt eight direct (up to sixteen when fewer than three yield relevant passages) publisher article pages (100 paragraphs each). Google News wrapper links and links on the submitted hostname are headline only. Without direct links, claims may all remain unresolved.

MATCH FOUND and NO MATCH FOUND describe related coverage. The separate claim labels are Supported (matching passage), Contradicted (limited explicit denial rules), Mixed (both), and Unresolved (insufficient evidence). News summary pools up to four relevant sentences per readable report. Numbered links lead to the exact passages. With Gemini generation enabled, the model answers the submitted question or summarizes the news in up to 500 words. Without it, NewsGuard shows labelled excerpts or an evidence warning. An unverified submitted story can be summarized separately when no reports are readable. The ring counts claims. Numbered references link to expandable passages. Claim scoring stays rule-based and independent of the optional Gemini model.

Exact wording checks miss paraphrases and translations, and can misread quotations, dates, copied stories and missing context. Search aliases cover selected regional terms only. Results cannot establish truth or publisher independence.

### Gemini answers

Create a free-tier key in [Google AI Studio](https://aistudio.google.com/apikey) with billing disabled. Add NEWSGUARD_GEMINI_KEY=your_key to the local .env and restart Flask. This dedicated setting opts into sending questions and excerpts to Google. Free quotas apply. NewsGuard cannot verify Google billing status. Never use a billed project if you require zero cost. Gemini 3.5 Flash-Lite is the sole generator. No paid fallback or Google Search grounding is enabled. Missing keys and provider failures show labelled excerpts.

The model sees selected passages and up to 800 input characters. NewsGuard rejects responses exceeding 500 whitespace-separated words, invalid passage IDs and unsupported digit strings. These checks cannot guarantee factual agreement, correct dates, or resistance to misleading input. Inspect the cited passages. Model failures fall back to excerpts. Tests simulate model responses.

## Routes and API

`/` and `/search` display feeds. `/news` displays the article preview. `/detect` opens the checker. Footer links open `/privacy` and `/terms`.

Send JSON to `POST /api/detect`, for example `{"query":"Kolkata Metro timetable"}`. Supply `query`, or `title` and `text` together, or `article_url`, in that order of precedence. Responses include `success`, `status`, `claim`, `query`, `sources`, `claims`, `summary`, `summary_basis`, `summary_source`, `summary_sources`, `summary_parts`, `supported` and `notices`. Invalid input returns HTTP 400 and unavailable lookups return HTTP 503.

## Code and checks

- `app.py` handles Flask routes. `templates/` and `static/` provide the interface.
- `services/news_api.py` handles news providers and caching. `services/article_reader.py` reads public pages. `services/detector_service.py` checks passages. `services/discovery.py` combines and ranks search results.
- `static/js/detector-ocr.js` extracts editable screenshot text.

Run `python -m unittest discover -s tests -v` in the activated environment. The pull-request workflow also checks JavaScript syntax, Chromium navigation, mobile and desktop widths, bilingual OCR and error handling. It records a live RSS lookup and uploads screenshots and a report. Feed tests use sample data.

When a direct page cannot be read, feed descriptions may appear as labelled excerpts. They never count toward claim support. For 2026 Bigg Boss Bangla host searches a curated JioStar announcement link is also tried. Its text must be retrieved at runtime.

Summary selection filters conflicting explicit years and caps selected passage records at approximately 4,200 characters. Generation checks common English and Bengali day/month pairs, explicit negation, literal opposites and some Latin-script names. Gemini uses a constrained output schema. These heuristic checks can reject valid paraphrases or miss semantic conflicts. Rejected answers fall back to excerpts. Up to 32 successful answers are cached in memory by prompt and evidence in ten-minute windows.

For simple English present-tense IPL captain questions without a season, NewsGuard first tries the official team listing. A readable captain field yields a cited answer without a model call. Other searches follow the usual workflow. A listing may lag an announcement and does not establish a future appointment. All inputs exclude feed previews from generation. Preview-only questions explain the evidence gap and link to the previews. Topic searches can show labelled excerpts. Gemini failures distinguish timeout, connectivity, malformed response and validation errors.

The checker prioritizes different publishers, attempts a second batch when evidence is sparse, and filters common explicit season, date and place mismatches. Some recurring-event questions ask for a date. Literal opposing reports or competing dates in otherwise identical wording are shown together. The Gemini model can indicate missing evidence, ambiguity or conflict. Generation uses a smaller context and a 45-second read timeout. These are limited language rules and can miss context or ask for unnecessary clarification. Neither the model nor the claim count guarantees truth.

Up to 16 ranked passages are sent per generation.

The 500-word ceiling applies to the combined summary, excluding citation labels. Simple answers stay short. Longer drafts can hit the model token or timeout limit before reaching 500 words.

Checker ranking allows common plural and joined-word variants, prioritizes dates and explanations, and separates some related events such as trailer premieres. Explicit release or launch date queries can use the second basic Tavily search for official announcements. Search terms do not establish source authority. These heuristics may miss alternative wording and regional dates. When the model abstains, cited passages remain labelled unconfirmed.

The website keeps provider notices under Sources → Search details. Summary citations remain numbered. Publisher context and detailed diagnostics remain available to the backend. Recognized attribution that cannot be safely hidden is linked under Sources.
