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

Check Sources shares homepage regional aliases and search providers. Optional GNews queries use the same ten-term limit and use one request per language for alias pairs. For untranslated checker searches the second request uses shorter terms worldwide. Alias expansion helps find coverage across scripts. It does not translate or verify a passage.

Discovery interleaves related headlines for selected statements. It uses up to 14 Google News RSS searches (including shorter terms and a gov.in query when within budget), up to two optional GNews searches and optional publisher feeds. Search responses and publisher paragraphs use bounded caches with ten-minute reuse windows. Partial failures appear as notices.

Set `NEWSGUARD_RSS` in .env to a space-separated list of up to four trusted HTTPS RSS 2.0 feed URLs you have permission to use. Only recent feed items are searched. No publisher feeds are enabled by default. Use a free GNews account or omit the key. No paid model or search subscription is required.

The checker lists up to 40 links, removes repeated URLs, flags identical headlines and attempts eight direct (up to sixteen when fewer than three yield relevant passages) publisher article pages (100 paragraphs each). Google News wrapper links and links on the submitted hostname are headline only. Without direct links, claims may all remain unresolved.

MATCH FOUND and NO MATCH FOUND describe related coverage. The separate claim labels are Supported (matching passage), Contradicted (limited explicit denial rules), Mixed (both), and Unresolved (insufficient evidence). News summary pools up to four relevant sentences per readable report. Numbered links lead to the exact passages. With local generation enabled, the model answers the submitted question or summarizes the news in up to 100 words. Without it, NewsGuard shows labelled excerpts or an evidence warning. An unverified submitted story can be summarized separately when no reports are readable. The ring counts claims. Numbered references link to expandable passages. Claim scoring stays rule-based and independent of the optional local model.

Exact wording checks miss paraphrases and translations, and can misread quotations, dates, copied stories and missing context. Search aliases cover selected regional terms only. Results cannot establish truth or publisher independence.

### Free local answers on Windows

Install [Ollama](https://ollama.com/download/windows), open it and run `ollama pull qwen3:4b`. Add `NEWSGUARD_LOCAL_AI=1` to the local .env and restart Flask. No cloud API key is required for generation. The model needs several GB of memory. The app contacts only the loopback Ollama endpoint for generation. Set the flag to 0 to disable it.

The model sees selected passages and up to 1,800 input characters. NewsGuard rejects responses exceeding 100 whitespace-separated words, invalid passage IDs and unsupported digit strings. These checks cannot guarantee factual agreement, correct dates, or resistance to misleading input. Inspect the cited passages. Model failures fall back to excerpts. Tests simulate model responses.

## Routes and API

`/` and `/search` display feeds. `/news` displays the article preview. `/detect` opens the checker. Footer links open `/privacy` and `/terms`.

Send JSON to `POST /api/detect`, for example `{"query":"Kolkata Metro timetable"}`. Supply `query`, or `title` and `text` together, or `article_url`, in that order of precedence. Responses include `success`, `status`, `claim`, `query`, `sources`, `claims`, `summary`, `summary_basis`, `summary_source`, `summary_sources`, `summary_parts`, `supported` and `notices`. Invalid input returns HTTP 400 and unavailable lookups return HTTP 503.

## Code and checks

- `app.py` handles Flask routes. `templates/` and `static/` provide the interface.
- `services/news_api.py` handles news providers and caching. `services/article_reader.py` reads public pages. `services/detector_service.py` checks passages. `services/discovery.py` combines and ranks search results.
- `static/js/detector-ocr.js` extracts editable screenshot text.

Run `python -m unittest discover -s tests -v` in the activated environment. The pull-request workflow also checks JavaScript syntax, Chromium navigation, mobile and desktop widths, bilingual OCR and error handling. It records a live RSS lookup and uploads screenshots and a report. Feed tests use sample data.

When a direct page cannot be read, feed descriptions may appear as labelled excerpts. They never count toward claim support. For 2026 Bigg Boss Bangla host searches a curated JioStar announcement link is also tried. Its text must be retrieved at runtime.

Summary selection filters conflicting explicit years and caps selected passage records at approximately 4,200 characters. Generation checks common English and Bengali day/month pairs, explicit negation, literal opposites and some Latin-script names. Ollama uses a constrained output schema. These heuristic checks can reject valid paraphrases or miss semantic conflicts. Rejected answers fall back to excerpts. Up to 32 successful answers are cached in memory by prompt and evidence in ten-minute windows.

For simple English present-tense IPL captain questions without a season, NewsGuard first tries the official team listing. A readable captain field yields a cited answer without a model call. Other searches follow the usual workflow. A listing may lag an announcement and does not establish a future appointment. All inputs exclude feed previews from generation. Preview-only questions explain the evidence gap and link to the previews. Topic searches can show labelled excerpts. Local failures distinguish timeout, connectivity, malformed response and validation errors.

The checker prioritizes different publishers, attempts a second batch when evidence is sparse, and filters common explicit season, date and place mismatches. Some recurring-event questions ask for a date. Literal opposing reports or competing dates in otherwise identical wording are shown together. The local model can indicate missing evidence, ambiguity or conflict. Generation uses a smaller context and a 120-second read timeout. These are limited language rules and can miss context or ask for unnecessary clarification. Neither the model nor the claim count guarantees truth.
