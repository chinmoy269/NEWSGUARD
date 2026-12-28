# NewsGuard shared-engine test report

## Tavily balance check retest

After the ten-minute balance cache was enabled, the local app returned cited answers for seven distinct questions and one repeat. This included the five searches previously affected by HTTP 429. All eight responses shared one balance check timestamp. The local estimate rose from 18 to 26 credits because one question triggered two searches. Repeating the first question left the estimate at 26. There were no rate-limit errors or RSS fallbacks during this run.

Simulated checks covered four simultaneous searches with one credit remaining, key changes, per-key limits, failed renewals, timeouts and provider cooldowns. Only one of the four simultaneous searches could spend the final credit. Other apps may use account credits between balance checks.

## Shared validation retest

The validator now checks which part of a passage a prediction or allegation qualifies. A single matching year in a relevant title can identify the period the question asks about. The article body still has to establish the fact. A publication date alone cannot supply the event year. The checker also distinguishes a zero count from a denial, keeps explicitly supported corrections and can shorten some repetitive answers while retaining their citations.

The original failed question and the different year from the screenshot both returned cited answers on the local server after the update. The page displayed the same answer as the API for the original case with one separate supporting passage. The answers agree with [the 2020 team lists](https://news.abplive.com/sports/cricket/ipl-2020-a-look-at-full-8-team-squads-after-player-auction-1226038) and [the 2027 auction results](https://www.iplt20.com/auction/2027/sold). No team, year, publisher, URL or answer was added to the summary rules.

Tavily returned HTTP 429 on the next five live searches, including the literature, history, location, cause and quantity questions. Their fallback results contained only headlines. NewsGuard withheld those answers. A slower retry of the literature question hit the same limit. The app still checks the free allowance before it requests a search.

With previously retrieved article text and fresh generation, nine of eleven page checks produced answers with supporting quotes. One set of older articles yielded insufficient evidence. A zero count failed validation. After correcting the count check, a replay of the ten drafts that contained answers rendered all ten with their supporting passages. The remaining set had no draft to validate. These replays test the summary and page separately from search availability.

In a separate run on 18 public reading samples from different articles, the generated answers contained the expected central fact for 11 of the 12 answerable questions. The engine withheld all six answers that the passages did not establish. The missed question concerned a historical state followed by a change in the present. After the fix, all 18 saved responses gave the expected result on replay. A fresh run of the missed question also returned the correct decade. This is a small development sample, not an estimate of overall accuracy.

## Earlier changes

The standalone auction, captain, road-incident and event-category handlers have been removed. The checker no longer inserts a fixed article or season page. Subject-specific examples remain in the regression tests. The checker uses shared search, article reading, ranking and citation checks. Simple grammatical relationships and date calculations can be answered locally. Other questions depend on readable sources and the optional summary service.

Questions about a reported event now follow the same factual coverage policy as other questions. A question can have relevant reporting without receiving a scored claim. Explicit claim checks still use the separate verification rules. Ambiguous place names are no longer silently replaced with a chosen district.

## Earlier local checks before the validation update

I restarted the local app and submitted questions to its HTTP endpoints. In the last run the West Bengal follow-up returned a cited answer about the protests, with the evidence displayed separately on the rendered Check sources page. The excerpt came from [The Hindu](https://www.thehindu.com/news/national/west-bengal/truck-bus-drivers-protest-in-bengal-over-encounter-death-of-accused-lorry-driver/article71858526.ece). The summary and verification area had no source-number links.

Tavily repeatedly returned HTTP 429 for its usage check. The app kept its free-plan guard and used the existing news feed fallback. That fallback often found only headlines. The final live requests about the author of Pride and Prejudice and the 2027 auction both withheld a summary. Other searches affected by missing article text included art, historical dates, astronomy, politics and science. These failures prevent a claim of universal coverage.

## Earlier article replays and model checks

I reran the summarizer on previously retrieved public passages. The old preselected auction and team pages were excluded. Questions about the chemistry Nobel Prize, differences between weather and climate, the lunar landing date and the cause of the Titanic disaster returned cited answers. The 2020 auction question returned the competing retention fact. The 2027 question produced the purchase and price in one run and failed the verbatim-copy check on a later run. The model can still produce inconsistent results.

I separately sampled 18 questions from 18 different [SQuAD 2.0](https://rajpurkar.github.io/SQuAD-explorer/) articles, including six without an answer in the supplied paragraph. Only the question, article title and selected passages were available to the model. In the complete rerun, 10 of 12 answerable questions returned the expected central fact. Five of six unanswerable questions produced an evidence-gap response. Two temporary service failures and one rejected copied draft accounted for the remaining three cases. Subsequent targeted checks recovered the percentage answer and rejected a negative premise without evidence. A saved historical-name draft passed validation after removing its redundant inline reference. The targeted checks were separate from the complete run. This small sample was used for development and cannot predict general accuracy.

## Repeatable local checks

| Check | Result | How to repeat |
| --- | --- | --- |
| Project tests | 135 passed | `python -m unittest discover -s tests` |
| Browser controls | Passed | `node tests/browser-tools.cjs` |
| Verification examples | 16 passed | `python benchmark.py` |
| Generated variations | 1,600 expected answers and 400 expected abstentions passed | `python benchmark_questions.py` |
| Draft validation | 500 expected acceptances and 700 expected rejections passed | `python benchmark_questions.py` |
| Passage retrieval | 5,494 of 5,928 answerable questions contained a reference answer in the selected passages (92.7%) | `python benchmark_passages.py instance/squad-dev-v2.0.json` |

The offline cases use 20 question patterns and 12 draft validation patterns, each with 100 variations. They use invented facts and do not call a provider. The retrieval benchmark uses the public Stanford development set and nearby paragraphs as distractors. It processed 11,873 questions and excluded the 5,945 questions with no reference answer from the recall denominator. Requiring closer year matches reduced retrieval by four answers from 5,498. A matching answer string alone does not establish that a summary is factually correct.
