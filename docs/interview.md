# NewsGuard interview guide

[Project README](../README.md) · [Flask routes](../app.py) · [Claim rules](../services/detector_service.py) · [Summary code](../services/story_summary.py)

Use these as practice answers. Describe your own contributions accurately and distinguish implemented features from proposed improvements.

## Project and decisions

**1. Explain NewsGuard in 30 seconds.**

NewsGuard is a Flask news reader and source checker. A user can enter a question, article, URL or screenshot. It finds reports, compares statements with passages and can generate a cited summary. The reader can inspect what each source actually says.

**2. What problem does it solve?**

It reduces the manual effort of finding relevant reports and checking which details they support.

**3. Who would use it?**

A reader checking a forwarded screenshot, a student researching an event or someone comparing regional coverage.

**4. What makes it different from a search engine?**

It collects candidate reports, selects passages and shows the evidence behind individual statements in one place.

**5. Why move away from a fake or real classifier?**

A model trained on old articles may learn writing style and miss new facts. Current claims need current evidence.

**6. Did you train Gemini?**

No. The application calls a hosted model. Retrieval, selection and validation are application logic.

**7. Is this a RAG application?**

The summary path uses retrieval-augmented generation. It retrieves web passages at request time and gives them to a model. It uses no persistent embedding index.

**8. What is your personal contribution?**

Explain the requirements you chose, code you wrote or reviewed, AI assistance you used and tests you personally ran. Demonstrate one decision using a real pull request.

**9. What was the hardest problem?**

A useful example is separating a topical match from a direct answer. Explain a case you observed and what the evidence actually established.

**10. What can you demonstrate in two minutes?**

Search a topic, open a story, submit a specific question in Check sources, then open one citation and explain any unresolved detail.

## Architecture and web development

**11. Walk through a request.**

Flask accepts input, check_news validates it, the services retrieve reports and compare passages, summarize builds a digest, and Flask returns HTML or JSON.

**12. Why Flask?**

It supports simple routing, server-rendered templates and JSON while keeping the Python services reusable.

**13. What is Jinja?**

Flask's template engine. It inserts data into HTML and supports loops and conditions for sources and results.

**14. What is the difference between GET and POST here?**

GET retrieves feeds and the checker form. POST submits checker input for processing.

**15. How do the two checker routes differ?**

The /detect form renders HTML. POST /api/detect returns JSON. Both use the same checking service.

**16. Why separate services from routes?**

A provider or rule can be tested independently and reused by both interfaces.

**17. Where is the database?**

The active workflow has no application database. It uses external sources and temporary in-memory caches.

**18. How do you avoid blocking on every article sequentially?**

ThreadPoolExecutor overlaps some network waits. The browser still waits for the overall request.

**19. Why use threads for this work?**

Most time is spent waiting for remote servers. Threads allow other requests to progress during those waits.

**20. Why keep the news reader separate?**

Opening an article should display a preview without spending checker credits or treating the story as verified.

## Feed, regional search and OCR

**21. Where do headlines come from?**

The homepage requests English headlines for India from GNews.

**22. How many articles appear per category?**

Up to three requests of ten stories each. Duplicate URLs, quota and availability can reduce the count.

**23. How does homepage search differ from the checker?**

Homepage search combines RSS and optional GNews. The checker prioritizes Tavily and has its own fallback.

**24. Why might a regional show be missed?**

Publishers use different spellings, languages and titles. Providers also index different sites and dates.

**25. How does NewsGuard improve regional recall?**

Selected aliases, English and Bengali search variants and optional local publisher feeds broaden discovery.

**26. Does it cover all Bengali news?**

No. Feed coverage, indexing, aliases and language rules are limited.

**27. How does article preview work?**

For a short feed excerpt, the reader tries to retrieve up to three paragraphs and 1,400 characters. It can fall back to the feed excerpt.

**28. What is OCR?**

Optical character recognition converts visible text in an image into editable text.

**29. Where does screenshot processing happen?**

Tesseract.js runs in the browser with English and Bengali language data. The user submits the reviewed text.

**30. Can OCR detect a manipulated photograph?**

No. It reads text. The checker does not authenticate pixels or the screenshot's origin.

## Retrieval and evidence

**31. Why use Tavily?**

It can return direct web links and extracted text for questions beyond a headline feed.

**32. How many Tavily queries can one check use?**

At most two basic searches, up to eight results each. Cached results or a direct listing can reduce usage.

**33. How can the result list reach 40 links?**

The overall list can include other discovery paths, including publisher feeds. The limit is a ceiling, not a promised result count.

**34. What happens if Tavily fails?**

The checker can try Google News RSS. Wrapper links often provide headlines without readable passages.

**35. Why read publisher pages separately?**

The rules compare statements with directly retrieved sentences. Search snippets can leave out qualifiers or important surrounding text.

**36. Why exclude the submitted hostname from direct evidence?**

It reduces self-confirmation. Other domains can still repeat the same wire report.

**37. How do you handle duplicates?**

Repeated URLs are removed and identical headlines can be flagged. Different URLs do not prove independent reporting.

**38. What happens when too few pages are readable?**

The checker can attempt another batch, increasing the maximum from eight to sixteen pages.

**39. How do you handle an IPL captain question?**

For a simple current English question without a season, the checker can read the official team listing directly. A missing result falls through to ordinary search.

**40. Does an official listing guarantee accuracy?**

No. It can lag a new announcement and may say nothing about a future season.

## Claim comparison

**41. How do you identify a claim?**

English and Bengali verb rules identify statement-like sentences. Some questions and keywords produce no scored claim.

**42. Why sample six statements?**

It bounds work on long articles. Important omitted statements may remain unchecked.

**43. What does MATCH FOUND mean?**

The ordinary lookup returned related sources. It says nothing by itself about truth.

**44. What counts as Supported?**

A normalized sentence matches the target in directly read text and passes the caution checks.

**45. What counts as Contradicted?**

A recognized denial pattern or a limited opposite form matches. Many natural-language denials will be missed.

**46. What do Mixed and Unresolved mean?**

Mixed has both types of evidence. Unresolved has neither recognized support nor contradiction.

**47. What does the circular indicator measure?**

The number of supported statements out of sampled statements. It is not a confidence score.

**48. Why might a correct claim remain unresolved?**

Different wording, translation, blocked pages, relative dates or cautious language can prevent an exact match.

**49. Why inspect nearby paragraphs?**

Surrounding text may say a quoted sentence is a rumour or a disputed allegation.

**50. Can an incorrect claim be marked Supported?**

Yes. A publisher may repeat a false statement and the rules can miss context. The label describes a passage match.

## Gemini and summaries

**51. What does Gemini receive?**

A shortened question or input and selected evidence with identifiers and metadata. The model does not receive every full article.

**52. Why limit the context?**

A smaller input reduces unrelated material and processing cost. It can also omit necessary facts.

**53. What are the key limits?**

Up to 800 input characters, 16 ranked passages within an approximate 4,200-character passage budget and 500 words of combined summary text.

**54. Does Gemini decide the claim score?**

No. The Python comparison rules compute the claim labels separately.

**55. Why request structured output?**

A predictable schema allows the application to check statuses, text and referenced passage identifiers.

**56. What is hallucination?**

A model can produce plausible details unsupported by the supplied evidence, such as an invented release date.

**57. How do you validate a draft?**

Check length, passage IDs, numbers and selected date, name, conflict and negation patterns. These checks are incomplete.

**58. Why can a valid draft fail?**

A paraphrase or date format can differ from the expected pattern. A rule can also mistake different contexts for disagreement.

**59. Why show No generated answer?**

A key may be absent, a request may fail, or a draft may fail validation. The label alone cannot distinguish those causes.

**60. How does a user verify a summary?**

Open the numbered passage links, inspect dates and qualifiers, then compare with the original reports in Sources.

## API, privacy and reliability

**61. What happens when multiple JSON fields are supplied?**

A nonblank query takes priority, followed by title and text together, then article_url.

**62. How would you explain HTTP 400 and 503?**

400 indicates invalid input. 503 indicates an unavailable lookup. An ordinary empty search can still succeed.

**63. How is authentication handled?**

There is no end-user login. The backend authenticates to external services using separate API keys.

**64. Where do the provider keys go?**

GNews uses a query parameter, Tavily a bearer header and Gemini the x-goog-api-key header. The values belong in local configuration.

**65. What if a key is accidentally committed?**

Revoke or rotate it promptly, check usage and remove the exposed value from shared code and history as appropriate.

**66. What is the risk of accepting URLs?**

A server could be induced to fetch internal resources. The reader checks schemes, ports, addresses and redirects before connecting.

**67. Is the application fully offline?**

No. It runs locally but contacts search providers, publishers, OCR resource hosts and optionally Google.

**68. How does caching help?**

Repeated lookups within a short window can reuse work and save quota. Results may be stale and separate processes have separate caches.

**69. Can you guarantee zero cost?**

No. Tavily checks usage and plan information but cannot reserve credits. Google billing status is outside the app. Use unbilled projects and monitor quotas.

**70. How would you prepare for public deployment?**

Add access controls, per-user limits, production hosting, shared quota management, privacy-aware logs and monitoring. These are proposed improvements.

## Testing, evaluation and difficult follow-ups

**71. How do you test without spending credits?**

Use fixtures and simulated provider responses for deterministic unit tests. Run a limited live check separately.

**72. What does CI test?**

Python tests and browser checks cover service behaviour, navigation, layout, OCR and failure handling. Inspect workflow logs for optional probes.

**73. Can you claim 95% accuracy?**

Only with a defined task and a representative labelled evaluation. Passing automated tests alone does not justify an accuracy figure.

**74. How would you evaluate retrieval?**

Label relevant reports for a question set. Measure how often a relevant report appears in the first k results and the fraction of returned results that are relevant.

**75. How would you evaluate claim labels?**

Compare predicted and human-reviewed labels with a confusion matrix, per-class precision, recall and F1. Report unresolved cases separately.

**76. How would you evaluate summaries?**

Break summaries into factual statements. Review whether the cited passage supports each fact, whether the answer addresses the question and whether key details are missing.

**77. What if a report says a player might become captain?**

A prediction or recommendation does not establish an appointment. Check the team, season, current listing and wording.

**78. What if a trailer date is mistaken for a film release date?**

Compare the event type, region and year in each cited passage. Abstain when the requested release date is absent.

**79. How would you investigate slow answers?**

Measure time for discovery, page fetching and generation separately. Compare cached and uncached requests and inspect errors before changing timeouts.

**80. What would you improve first?**

Build a labelled English and Bengali evaluation set covering dates, denials, rumours and ambiguous names. Use it to measure changes to retrieval and validation.
