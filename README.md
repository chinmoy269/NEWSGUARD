# NewsGuard

## Privacy choices

Headlines and policy pages remain available without opting in. Use **Privacy choices** to opt in or withdraw in this tab. Search and article preview use POST. The browser attaches ng_terms=v1 and ng_search=v1 after consent. One checkbox covers the terms, searches, AI summaries and media processing. The checker also submits ng_ai=v1 after consent. News photos load automatically from third-party hosts, which can see visitor IP addresses and browser information. Media tools run when selected. Dictation asks on each use. Saved searches have a separate clear button.

For JSON clients, collect these choices from the person before submitting. Send X-NewsGuard-Terms and X-NewsGuard-Search with value v1. Send X-NewsGuard-AI with value v1 only on explicit opt-in. Production also requires the same-origin session and CSRF header. These are request flags, not proof of identity or a permanent consent record.

See [Deployment and security review](DEPLOYMENT.md) for the production configuration, required checks and outstanding capacity validation. The local defaults below do not expose a public listener.

## Evidence and reports

The checker normalises tracking URLs, ranks government and fact-check domains when relevant, broadens forwarded-message searches and groups likely copies using five-word sequences. The distinct domain count excludes probable copies. Domain labels do not establish editorial independence. Publication dates are shown in UTC when parseable. The headline comparison uses only the submitted body and is separate from external evidence. Some paraphrases, direct opposites, dates and totals are recognised. English, Bengali and Hindi equivalence rules cover selected school and transport examples. Broad translation and image provenance still require review.

The browser streams initial links and the completed report from POST /detect/stream. Standard POST /detect and JSON /api/detect remain available. Coverage counts sampled supported claims only. Save a query explicitly to keep it in this tab. Prepare follow-up adds prior topic keywords for review. Print or save PDF expands source passages. Use the browser print dialog to select a PDF destination.

## Media and extension

On Check sources, choose Image, PDF, Audio, Video or Dictate. You can also paste an image directly into the question box. Media files stay in the browser. The first file opens the consent dialog if needed. Review the text before pressing Search sources or Ctrl/Command + Enter.

Image recognition supports English, Bengali and Hindi. It removes decorative borders, symbol-only lines and some low-confidence repeated letters. Review original image text shows the unfiltered reading when it differs. An empty reading leaves the current query in place. Use PNG, JPEG or WebP files up to 8 MB and 16 million pixels.

PDF.js reads up to 30 text pages. For scanned pages upload screenshots. Audio and video files support transcription of the first 60 seconds. Select the speech language before transcribing. Videos also provide five sampled frames. PDFs, audio and video are limited to 60 MB. Use short clips to keep browser memory usage low. PDF, OCR and speech downloads require internet access and supported codecs. Dictation depends on the browser speech service. Image comparisons use brightness differences. A manual reverse search can help find earlier appearances. No automated authenticity verdict is provided.

The optional Manifest V3 extension is in extension/. Load it as an unpacked extension in Chrome or Edge and select text on a page. The context menu opens a draft on localhost port 5050. Only submit after review.

## Optional configuration

The default passage index uses weighted term overlap and requires no model download. To use multilingual embeddings install requirements-models.txt in a dedicated virtual environment. Set NEWSGUARD_EMBEDDINGS to an existing local Sentence Transformers model folder. Optionally set NEWSGUARD_NLI to a local safetensors sequence classifier whose labels include entailment and contradiction. Models must be trusted, pre-downloaded and compatible with Transformers. Related passages can influence summary ranking. Model hints never set evidence labels. No neural model files ship with this build.

Set NEWSGUARD_DISK_CACHE=1 to cache up to 48 direct publisher reads in instance/pages.sqlite across restarts. Expired entries are purged on subsequent use. Default is off. The server accepts loopback hosts, checks POST origins and limits checker submissions to 60 per minute per process with three simultaneous streamed jobs. Keep this development mode local. The separate production entry point requires the HTTPS gateway described in DEPLOYMENT.md.

Run python -m unittest discover -s tests, node tests/browser-tools.cjs and python benchmark.py from this folder in the activated environment. Benchmark cases are synthetic and cannot measure live news accuracy. The Node smoke test uses simulated controls and network responses.


NewsGuard is a local Flask application for reading Indian news and checking what published reports say about a question or claim. Users can inspect the passages behind a summary and open the original articles.

**How to read a result**  
A search match means the checker found related coverage. The claim indicator counts statements supported by the comparison rules. A generated answer has its own evidence checks. None of these measures is a probability that a story is true.

[Setup](#setup) · [Workflow](#workflow) · [Results](#understanding-results) · [API](#routes-and-api) · [Troubleshooting](#troubleshooting)

## Technology and architecture

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Browser | HTML, CSS, JavaScript, Tesseract.js 6.0.1 | Display stories, extract editable English and Bengali text from screenshots |
| Web application | Python 3.12, Flask, Jinja | Serve pages, accept form submissions and return JSON |
| HTTP and parsing | Requests, urllib3, Beautiful Soup, ElementTree | Call providers, read public HTML and parse RSS XML |
| Homepage feeds | Google News RSS, publisher RSS, GNews, NewsData.io | Combine public headlines, remove duplicates and select photos |
| Search and verification | GNews, Google News RSS, Tavily, optional publisher RSS | Retrieve candidate stories for the appropriate workflow |
| Evidence | Python regular expressions and text normalization | Compare statements with directly read passages |
| Writing | Optional Gemini 3.5 Flash-Lite via REST | Compose an answer from selected passages |
| Runtime | python-dotenv, in-memory caches, ThreadPoolExecutor | Load configuration, reuse results and overlap network calls |
| Testing | unittest, GitHub Actions, Playwright, Chromium | Exercise services, routes and browser behaviour |

The default checker needs no database, login or trained classifier. Optional SQLite caching and local semantic models are described in the configuration section. The older training scripts, saved classifier in `ml/` and root-level `gemini_verifier.py` are outside the current request path. See [runtime dependencies](requirements.txt).

## Setup

### Windows PowerShell

Install Git and Python 3.12 or later. For a fresh checkout run

```powershell
git clone https://github.com/chinmoy269/NEWSGUARD.git
Set-Location NEWSGUARD
```

If you already have a checkout, open its project folder and skip cloning.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create a plain text file named `.env` beside `app.py`. Fill in only the settings you need. Empty values below are placeholders.

```dotenv
GNEWS_API_KEY=
NEWSDATA_API_KEY=
NEWSGUARD_HOME_RSS=
TAVILY_API_KEY=
NEWSGUARD_GEMINI_KEY=
NEWSGUARD_RSS=
```

| Setting | Where to get it | Behaviour without it |
| --- | --- | --- |
| GNEWS_API_KEY | [GNews](https://gnews.io/) | Home feeds can still use RSS and NewsData.io. |
| NEWSDATA_API_KEY | [NewsData.io free account](https://newsdata.io/documentation/get-api-key) | Home feeds can still use RSS and GNews. |
| NEWSGUARD_HOME_RSS | Up to three comma-separated trusted HTTPS publisher RSS 2.0 URLs | Top stories will use the built-in feeds only. |
| TAVILY_API_KEY | [Tavily](https://app.tavily.com/home) | The checker can fall back to Google News RSS with limited article text. |
| NEWSGUARD_GEMINI_KEY | [Google AI Studio](https://aistudio.google.com/apikey) | Limited local topic summaries and evidence assessments remain available. |
| NEWSGUARD_RSS | Optional publisher feed URLs | No custom feeds are queried. |

Set `NEWSGUARD_RSS` in .env to a space-separated list of up to four trusted HTTPS RSS 2.0 feed URLs you have permission to use. Only recent feed items are searched. This setting supplements searches and is independent of the built-in homepage feeds. Use `NEWSGUARD_HOME_RSS` for extra homepage publishers. No paid model or search subscription is required.

### Start the application

```powershell
.\venv\Scripts\python.exe app.py
```

Open [NewsGuard](http://127.0.0.1:5050). The app runs locally and needs internet access for external news and OCR resources.

Restart Flask after editing settings. Press Ctrl+C to stop it. On macOS or Linux, use `python3 -m venv venv` and replace the Windows Python path with `./venv/bin/python`.

### Tavily setup for Check Sources

Sign up for a free Researcher account at [Tavily](https://app.tavily.com/home). Leave pay-as-you-go off and do not add payment details. Copy a private API key into the local `.env` beside `app.py` as `TAVILY_API_KEY=your_key`. Keep `GNEWS_API_KEY` for the homepage. Restart Flask. Never commit or share keys.

For a live smoke check run `.\venv\Scripts\python.exe -m services.tavily_check`. A successful basic search uses one credit. The command reports provider diagnostics without printing the key.

Create a free-tier key in [Google AI Studio](https://aistudio.google.com/apikey) with billing disabled. Add NEWSGUARD_GEMINI_KEY=your_key to the local .env and restart Flask. With consent, the checker can send questions and excerpts to Google. Free quotas apply. NewsGuard cannot verify Google billing status. Never use a billed project if you require zero cost. Gemini 3.5 Flash-Lite is the sole generator. No paid fallback or Google Search grounding is enabled. Missing keys and provider failures can limit summaries.

## Workflow

```mermaid
flowchart TD
    A[Browser] --> B[Homepage and category feeds]
    B --> H[Combine headlines and select article photos]
    H --> C[Feed results]
    A --> Q[Search headlines]
    Q --> C
    C --> D[Article preview]
    A --> E[Check sources]
    E --> F[Validate input and extract text]
    F --> I[Discover and rank reports]
    I --> J[Read publisher pages]
    J --> K[Compare individual claims]
    J --> L[Select summary passages]
    L --> M{Usable generated answer?}
    M -->|Yes| N[Summary with separate evidence]
    M -->|No| O[Local brief or evidence warning]
    K --> P[Result page or JSON]
    N --> P
    O --> P
```

## Browse and read

### Homepage and categories

Top stories combines Indian, world and West Bengal coverage from Google News RSS, The Indian Express, The Hindu, The Times of India and any configured APIs. Seven topic tabs use category-specific feeds. NewsGuard removes duplicate URLs and normalized titles and shows up to 150 stories. **Load more stories** reveals up to 12 more from the same page without another provider request.

The first 16 cards prioritize articles with photos. NewsGuard reads full images, thumbnails and image enclosures from publisher feeds. If a photo fails, the browser tries a different thumbnail from the same item when available. A story can still appear without a photo if the publisher omits or blocks it.

### Homepage API setup and limits

The built-in RSS feeds work without API keys. To add NewsData.io, put a dedicated free-plan key in `NEWSDATA_API_KEY` in the project-root `.env` and restart NewsGuard. Production uses `/etc/newsguard.env`. Only homepage and topic requests use this key. Check Sources and headline searches do not send queries to NewsData.io.

| Provider | Refresh on demand | Limit per rolling 15 minutes | Limit per rolling 24 hours |
|---|---|---:|---:|
| Google News and publisher RSS | 10 minutes | No metered API calls | No metered API calls |
| NewsData.io | 75 minutes | 25 requests | 180 requests |
| GNews homepage | 8 hours | 12 requests | 72 requests |

Each metered page counts before the request goes out, even if it times out. These limits apply to workers sharing the same ledger. They cannot account for usage by other apps, servers or standalone searches. Keep billing disabled and check each provider's terms before publishing.

Public metered feed snapshots and reservation timestamps are shared across workers in `instance/home-feed.sqlite` or the systemd state directory. The feed can reuse a previous snapshot for up to 24 hours if a refresh fails. Each snapshot is replaced on success. No API keys or user searches are stored there. If the ledger is unavailable, metered feed requests stop. Deleting it resets local counters.

### Headline search and previews

Search combines Google News RSS, optional English/Bengali GNews and configured publisher feeds. Aliases include Kolkata and Bigg Boss Bangla. Open a story to see its publisher, date and preview. If the feed excerpt is short, the reader tries to show up to three paragraphs and 1,400 characters from the public publisher page. The feed excerpt serves as a fallback.
- The original article link opens the publisher's story. Reading an article does not trigger source checking.

## Check sources

Select Check sources in the header. Enter a headline, keywords, a question, article text or a public article URL. Alternatively, upload a screenshot and review the extracted text before submitting. Tesseract.js reads English, Hindi and Bengali in the browser.

The browser accepts PNG, JPEG and WebP images up to 8 MiB and 16 million pixels. The OCR worker runs in the browser. Correct names, dates and punctuation before submitting the extracted text. The checker receives the submitted text.

NewsGuard scans the submission for statement-like sentences using English and Bengali verb rules. It samples up to six across long inputs and reports omissions. Keywords and questions can retrieve links without a chart. URL input uses the heading and readable article paragraphs (20,000 characters maximum).

### Discovery and ranking

All subjects use the shared search and evidence pipeline. Results come from the configured sources. The checker does not insert a predetermined article, team roster or answer based on the subject.

Both checker routes use Tavily instead of GNews. A lookup sends at most two basic general-web queries, prioritizing distinct statements or regional name variants. Each query costs one credit and requests up to eight pages with extracted text. Local responses are reused within ten-minute windows. Each server process checks the free plan and available credits before the first new search and rechecks after ten minutes or a key change. It reserves one credit per outgoing basic search, even on timeout. Reusing a result consumes no credit. The checker stops on unverified or expired allowances, reported pay-as-you-go allowances, or exhausted account or key credits. A rate limit pauses new requests until the retry interval passes. Keep billing disabled at the provider. Other processes and apps sharing the account can use credits between checks, so the displayed usage is an estimate.

Checker ranking allows common plural and joined-word variants, prioritizes dates and explanations, and separates some related events such as trailer premieres. Explicit release or launch date queries can use the second basic Tavily search for official announcements. Search terms do not establish source authority. These heuristics may miss alternative wording and regional dates. When the model abstains, cited passages remain labelled unconfirmed.

Detailed undated searches and requests for recent news can also consult public news sitemaps from The Indian Express, The New Indian Express, The Statesman and The Hindu. These indexes receive no query text. Their headlines are matched locally and are never treated as proof.


The checker lists up to 40 links, removes repeated URLs, flags identical headlines and can attempt eight direct (up to sixteen when fewer than three yield relevant passages) publisher article pages (100 paragraphs each). Google News wrapper links and links on the submitted hostname are headline only. Without direct links, claims may all remain unresolved.

When a direct page cannot be read, feed descriptions may appear as labelled excerpts. They never count toward claim support.

### Which evidence counts?

Tavily scores, snippets and generated answers are excluded from verification. Extracted page text can inform the summary, with numbered sources. Only directly read publisher passages count toward the claim indicator. Extracted text can omit context or contain unrelated material. Viral and fact-check queries can also search publisher-specific Google News RSS results. If Tavily is missing, unavailable or returns no usable links, the checker can use Google News RSS, which often yields only headlines. No GNews calls are made by the checker. Homepage search is unchanged.

| Evidence | May inform generated answers | Counts towards claim labels |
| --- | --- | --- |
| Relevant passage read directly from a publisher | Yes | Yes, when a comparison rule matches |
| Extracted Tavily page text | Yes | No |
| Feed preview | No, may appear as an excerpt | No |
| Related headline alone | No | No |

When external reports are unreadable, the checker explains the evidence gap.

## Understanding results

News summary appears above Verification. **Read supporting passages** expands the source lines or table entries separately from the paragraph. The shared consent dialog covers AI summaries. The checker can request one rewrite for a copied or unsupported draft. A self-contained first sentence can survive a rejected background detail if its own citations pass validation. A disagreement or a qualification must be preserved.

Short, explicit relationships can be answered locally using shared question forms and the words of the source. Questions needing more interpretation depend on the optional AI service. A report about the original event alone may not establish a later development. Insufficient evidence does not establish that the premise is false.

To measure passage retrieval offline, download the [Stanford SQuAD 2.0 development set](https://rajpurkar.github.io/SQuAD-explorer/) and run `python benchmark_passages.py path/to/dev-v2.0.json`. This checks whether the selected passages contain a reference answer when nearby paragraphs are included. It reports questions without a reference answer separately. The benchmark does not call a search or summary provider or measure the factual accuracy of a generated paragraph.

The checker preserves the context of a follow-up question. It does not silently replace an ambiguous place name with a specific location. When the question asks for a fact, coverage indicates which articles were relevant. Explicit claim checks are scored separately.

The API returns a search_type, verdict, assessment and verdict_sources alongside the individual claim labels. The legacy status field only indicates whether links were found. Topic searches can show Relevant coverage found without assigning a truth rating. The checker ranks related wording and filters passages by subject and available place and time information. Short relative dates use Indian Standard Time.

| Verification verdict | Basis |
| --- | --- |
| Supported / Contradicted | Direct evidence supports / contradicts all sampled statements. |
| False / Misleading | A recognized fact-check publisher explicitly rejects or calls the exact single claim misleading under a supported wording pattern. |
| Partially true | Different statements are supported and contradicted. |
| Mixed evidence | Reports disagree about the same statement or detail. |
| Unverified | Evidence is incomplete. |
| No evidence found | No relevant links were returned. This does not establish falsehood. |
| Search unavailable | A technical error prevented a completed check. |

### Individual claim labels and link status

| Result | Meaning |
| --- | --- |
| MATCH FOUND / NO MATCH FOUND | The ordinary discovery path returned at least one source / no sources. |
| Supported | A directly read sentence matches the normalized statement under the rules. |
| Contradicted | A limited denial or opposite wording rule matched. |
| Mixed | Both supporting and contradicting passages matched. |
| Unresolved | Neither type of passage matched. |

The ring counts supported claims among the sampled claims. Questions and keywords can return links without a ring. The comparison skips targets longer than 500 characters and certain relative expressions. Caution terms in the headline or neighbouring paragraphs can suppress a match.

Exact wording checks miss paraphrases and translations, and can misread quotations, dates, copied stories and missing context. Search aliases cover selected regional terms only. Results cannot establish truth or publisher independence.

### Worked example

Suppose a user asks “When does the city book fair open?” Two articles mention the fair, but both give only the ticket price. The API can return **MATCH FOUND** while the opening date remains unknown. Open the numbered references to see the evidence. A related headline alone cannot supply the date.

If a user instead submits three statements and two are supported, the ring represents two supported statements out of three. The remaining statement may be unresolved, mixed or contradicted. It does not follow that the story has a 67% chance of being true.

### Summary generation and validation

The summary service pools up to four relevant sentences per readable report. It selects up to 16 ranked passages and sends up to 800 characters of the user's input to the model. Publisher metadata can inform generation. Summary citation links display numbers. The separate sources section identifies publishers.

Summary selection filters conflicting explicit years and caps selected passage records at approximately 4,200 characters. Generation checks common English and Bengali day/month pairs, explicit negation, literal opposites and some Latin-script names. Gemini uses a constrained output schema. These heuristic checks can reject valid paraphrases or miss semantic conflicts. Rejected answers are withheld. In local mode up to 32 successful answers are cached in memory by prompt and evidence in ten-minute windows.

The checker prioritizes different publishers, attempts a second batch when evidence is sparse, and filters common explicit season, date and place mismatches. Ambiguity is explained without asking for a date. Literal opposing reports or competing dates in otherwise identical wording are shown together. The Gemini model can indicate missing evidence, ambiguity or conflict. Generation uses a smaller context and a 45-second read timeout. These are limited language rules and can miss context. Neither the model nor the claim count guarantees truth.

The 500-word ceiling applies to the combined summary, excluding citation labels. Simple answers stay short. Longer drafts can hit the model token or timeout limit before reaching 500 words.

The structured response supports an answer, insufficient evidence or conflict. Validation rejects unknown passage IDs, unsupported digit strings, copied passages and overlong answers. Claim labels are calculated independently from the summary.

## Routes and API

`/` and `/search` display feeds. `/news` displays the article preview. `/detect` opens the checker. Footer links open `/privacy` and `/terms`.

| Method | Path | Use |
| --- | --- | --- |
| GET | `/?category=sports` | Read a category. The default is general. |
| GET | `/search?q=Kolkata` | Search the news feed |
| GET | `/news` | Open a preview through a story link |
| GET, POST | `/detect` | Display or submit the browser form |
| POST | `/api/detect` | Submit JSON to the same checking service |
| GET | `/privacy`, `/terms` | Read the site policies |

Send JSON to `POST /api/detect`, for example `{"query":"Kolkata Metro timetable"}`. Supply `query`, or `title` and `text` together, or `article_url`, in that order of precedence. Responses include `success`, `status`, `claim`, `query`, `sources`, `claims`, `summary`, `summary_basis`, `summary_source`, `summary_sources`, `summary_parts`, `supported` and `notices`. Invalid input returns HTTP 400 and unavailable lookups return HTTP 503.

With Flask running, try this in a second PowerShell terminal. This can consume provider quota.

```powershell
$body = @{ query = "When does the Kolkata book fair open in 2026?" } | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:5050/api/detect' -ContentType 'application/json' -Body $body
$result | Select-Object success, status, supported, summary
$result.sources
```

Send a JSON object with string fields. Blank input, a non-string input field or a query over 20,000 characters fails validation. For example, posting `[]` returns HTTP 400 with `{"success":false,"error":"Send a JSON object."}`. A successful request can still have zero matches.

## Credentials and privacy

- Flask reads local environment settings through python-dotenv. NewsData.io uses the X-ACCESS-KEY header, GNews uses the apikey query parameter, Tavily uses an Authorization bearer header and Gemini uses the x-goog-api-key header. Keep keys out of commits, screenshots and logs, including full request URLs.
- The local routes have no user authentication. Keep the development server on localhost. Production supports anonymous visitors. Add an identity gateway for a members-only deployment.
- The article reader limits schemes and ports, rejects embedded credentials and non-public destinations, and connects to a checked IP. It checks redirect destinations again and verifies the original HTTPS hostname.
- Searches send terms to external providers. Opening articles contacts publishers. OCR downloads external resources. Gemini receives selected text when enabled. Remove sensitive details before submission.
- Cached results are process-local. Restarting clears in-memory entries. Optional SQLite entries and saved browser queries persist. A local restart cannot remove data already sent to providers.

## Code and checks

- `app.py` handles Flask routes. `templates/` and `static/` provide the interface.
- `services/news_api.py` handles news providers and caching. `services/article_reader.py` reads public pages. `services/detector_service.py` checks passages. `services/discovery.py` combines and ranks search results.
- `static/js/detector-ocr.js` extracts editable screenshot text.

- [Discovery](services/discovery.py), [Tavily client](services/tavily_search.py) and [diagnostics](services/tavily_check.py) handle retrieval and provider checks.
- [Story summary](services/story_summary.py) selects evidence and validates answers. [Direct answers](services/direct_answers.py) handles simple grammatical relationships without contacting the summary provider.
- [Checker template](templates/detect.html) renders the results. [Tests](tests/) and [CI workflow](.github/workflows/detector-checks.yml) document expected behaviour.

Run `python -m unittest discover -s tests -v` in the activated environment. The pull-request workflow also checks JavaScript syntax, Chromium navigation, mobile and desktop widths, bilingual OCR and error handling. It records a live RSS lookup and uploads screenshots and a report. Feed tests use sample data.

Model tests simulate responses. Passing CI does not establish live accuracy or available provider quota. For a manual check, try a category, a regional search, a screenshot, a dated question and a multi-statement article. Compare the output with each cited passage. Repeat with generation disabled to check the fallback.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Empty homepage | Check RSS connectivity and the selected category. For metered feeds, check the keys, available quota and write access to the feed ledger. |
| Missing photo | Check whether the feed includes an image or thumbnail and whether the publisher allows the browser to load it. |
| Only headline links | Run the Tavily diagnostic and check publisher accessibility. |
| Slow response | Separate search, article fetch and generation delays. The 45-second read timeout applies to Gemini alone. |
| No generated answer | Check the dedicated Gemini setting, quota, passage quality and validation outcome. Never assume a draft was rejected from the label alone. |
| Wrong season or event | Include the city, year, edition and exact event. Inspect the cited passages. |
| OCR failure | Crop the image, check its format and dimensions, or enter text manually. |
| Missing Python module | Use the same virtual environment for installation and startup. |
