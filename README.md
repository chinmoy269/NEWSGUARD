# NewsGuard

A local Flask news reader with category feeds, article previews, headline matching and English and Bengali screenshot OCR.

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
- Search news uses the GNews search endpoint. Open a story to see its publisher, date and preview. If the feed excerpt is short, the reader tries to show up to three paragraphs and 1,400 characters from the public publisher page. The feed excerpt serves as a fallback.
- The original article link opens the publisher's story. Reading an article does not trigger source checking.

## Check sources

Open the centered homepage button or the navigation link on other pages. Enter a headline, keywords, a question, article text or a public article URL. Alternatively, upload a screenshot and review the extracted text before submitting. Tesseract.js reads English and Bengali in the browser.

The server uses the opening line or sentence, or extracts the headline from a link. It sends up to ten search terms to Google News RSS and compares up to 35 returned headlines. Matching uses word overlap and checks numeric terms. Publisher, publication date when available, link and reason appear with each result.

| Result | Meaning |
|---|---|
| MATCH FOUND | At least one similar headline matched. Repeated reports can count separately. |
| CONTRADICTED | All qualifying headlines explicitly refute the submitted wording under a limited set of English phrase rules. |
| NO MATCH FOUND | The lookup completed without a qualifying headline. |

Read the individual reasons for mixed results. These labels describe coverage and cannot establish factual accuracy. Search failures show an error. Older ML and Gemini files are outside the active website workflow.

## Routes and API

`/` and `/search` display feeds. `/news` displays the article preview. `/detect` opens the checker. Footer links open `/privacy` and `/terms`.

Send JSON to `POST /api/detect`, for example `{"query":"Kolkata Metro timetable"}`. The first nonempty field among `query`, `title`, `text` and `article_url` is used. Responses include `success`, `status`, `claim`, `query` and `sources`. Invalid input returns HTTP 400 and unavailable lookups return HTTP 503.

## Code and checks

- `app.py` handles Flask routes. `templates/` and `static/` provide the interface.
- `services/news_api.py` handles news providers and caching. `services/article_reader.py` reads public pages. `services/detector_service.py` matches headlines.
- `static/js/detector-ocr.js` extracts editable screenshot text.

Run `python -m unittest discover -s tests -v` in the activated environment. The pull-request workflow also checks JavaScript syntax, Chromium navigation, mobile and desktop widths, bilingual OCR and error handling. It records a live RSS lookup and uploads screenshots and a report. Feed tests use sample data.
