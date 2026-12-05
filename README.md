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

Check Sources shares homepage regional aliases and search providers. Optional GNews queries use the same ten-term limit and reserve one request per language. Alias expansion helps find coverage across scripts. It does not translate or verify a passage.

Discovery interleaves related headlines for selected statements. It uses up to 14 Google News RSS searches (including shorter terms and a gov.in query when within budget), up to two optional GNews searches and optional publisher feeds. Search responses and publisher paragraphs use bounded caches with ten-minute reuse windows. Partial failures appear as notices.

Set `NEWSGUARD_RSS` in .env to a space-separated list of up to four trusted HTTPS RSS 2.0 feed URLs you have permission to use. Only recent feed items are searched. No publisher feeds are enabled by default. Use a free GNews account or omit the key. No paid model or search subscription is required.

The checker lists up to 40 links, removes repeated URLs, flags identical headlines and attempts up to eight direct article pages (100 paragraphs each). Google News wrapper links and links on the submitted hostname are headline only. Without direct links, claims may all remain unresolved.

MATCH FOUND and NO MATCH FOUND describe related coverage. The separate claim labels are Supported (matching passage), Contradicted (limited explicit denial rules), Mixed (both), and Unresolved (insufficient evidence). News summary selects up to three sentences locally from the submitted story or one relevant readable report, retaining the original language and wording. Short queries can trigger article reads too. The basis and source number appear separately. If only a headline is available it is labelled explicitly. Excerpts may omit context and do not imply verification. The ring counts claims. Numbered references link to expandable passages. No ML or Gemini service runs.

Exact wording checks miss paraphrases and translations, and can misread quotations, dates, copied stories and missing context. Search aliases cover selected regional terms only. Results cannot establish truth or publisher independence.

## Routes and API

`/` and `/search` display feeds. `/news` displays the article preview. `/detect` opens the checker. Footer links open `/privacy` and `/terms`.

Send JSON to `POST /api/detect`, for example `{"query":"Kolkata Metro timetable"}`. Supply `query`, or `title` and `text` together, or `article_url`, in that order of precedence. Responses include `success`, `status`, `claim`, `query`, `sources`, `claims`, `summary`, `summary_basis`, `summary_source`, `supported` and `notices`. Invalid input returns HTTP 400 and unavailable lookups return HTTP 503.

## Code and checks

- `app.py` handles Flask routes. `templates/` and `static/` provide the interface.
- `services/news_api.py` handles news providers and caching. `services/article_reader.py` reads public pages. `services/detector_service.py` checks passages. `services/discovery.py` combines and ranks search results.
- `static/js/detector-ocr.js` extracts editable screenshot text.

Run `python -m unittest discover -s tests -v` in the activated environment. The pull-request workflow also checks JavaScript syntax, Chromium navigation, mobile and desktop widths, bilingual OCR and error handling. It records a live RSS lookup and uploads screenshots and a report. Feed tests use sample data.
