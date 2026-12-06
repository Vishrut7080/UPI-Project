# 07 · Changelog by pull request

In merge order. The "why" column explains the reason, not just what changed.

| PR | Branch | What | Why |
|---|---|---|---|
| #1 | garima/complete-datasets | NPCI MCC, P2P/P2M, statewise, Oct-Nov totals; reproducible UCI download and prepare scripts | All data had to be rebuildable from source, with a source register (`data/SOURCES.md`) |
| #2 | vishrut/customer | Shared UCI cleaning, RFM, 5 segments, 90-day repeat check, cohorts, product pairs, `run_customer_pipeline` returning schema rows | The customer method, built so `/upload` reuses exactly the same steps |
| #3 | vishrut/rag | (closed) first explainer branch | Its work was carried into later PRs |
| #4 | garima/market-and-api | Market cleaning, shared metrics, district/MCC pipeline, FastAPI, `/upload`, telemetry, drift checks, eval gate, Docker, CI, dashboard | The serving side and the first version of the gate |
| #5 | vishrut/score-floor | Retrieval score floor on every hit, not just the top | Weak extra hits were being cited |
| #6 | vishrut/prompt-comparison | Explicit citation format for Gemini; a 3-prompt comparison | The first live run returned uncited answers |
| #7 | vishrut/repeat-model | Repeat-purchase model, comparison harness, volume forecast backtest | Turn descriptive findings into tested predictions, each against baselines |
| #8 | garima/npci-source-terms | NPCI provenance and reuse terms documented | Reuse terms are unverified, so attribute and do not republish |
| #9 | garima/model-api-integration | All 12 recommendations served; model rows in the API | The API showed only part of the table |
| #10 | vishrut/readme-handover | README handover: run locally, API, gate-break, limitations, "should not be used for"; Makefile `reports` | Someone new must be able to run and judge the project |
| #11 | vishrut/answer-engine | Engine choice (auto, cloud, local, template); loopback-only Ollama; bounded retry loop | Data sovereignty: let the merchant keep data on the device |
| #12, #13 | garima/answer-engine-review, garima/combined-answer-engines | Review fixes; Gemini repair (one retry with the same evidence); clearer API responses and gate-break exit status | Many Gemini rejections are fixable slips |
| #14 | vishrut/engine-eval | Engine eval per engine; answered-only latency; caveat enforcement; injection hardening (6 to 15 cases); second gate-break mode (overclaim); repeated runs as min-max | Measure the harness and retry loop; close the caveat gap; prove the guard is broad; show the gate catches two kinds of failure |
| #15 | vishrut/forecast-model-selection | Forecast chosen among 8 forecasting approaches on earlier months; walk-forward over 6 runs; customer comparison with 5 models, 12 cutoffs, 5 seeds; plots | The first forecast lost to baselines; one test split could be luck |
| #16 | vishrut/ui-heuristics | Dashboard fixes from a 10-heuristic review; `/health` engines; question history with Clear all | Silent failures, jargon and hidden fallbacks made the page hard to trust |
| #17 | vishrut/merchant-friendly | Upload template, plain cleaning notes, low-confidence warning, Ask a question, action-first cards, currency banner, starter questions | Make the page usable by a shop owner without help |
| #18 | vishrut/upload-rag | "Ask a question" answers from the uploaded file (replacing the demo, never mixing); `DELETE /upload`; forecast candidates renamed from models to approaches | Merchants asked about their own customers; the forecasting methods are rules, not learned models |
| #19 | vishrut/better-template | Template that shows all five findings (`/sample.csv`); bundle only when lift > 1; `missing_findings` explains gaps | The old template showed 2 of 5 findings, one a meaningless 1.0× bundle |
| #20 | vishrut/docker-checked-2 | README: Docker run from a clean clone checked | Proves the course container builds and runs from scratch |

## Numbers over time
| Measure | Before | After |
|---|---|---|
| Volume forecast test MAPE | 42.1% (lost to baselines) | 1.8% (beats both at every horizon) |
| Injection cases / refused | 6 / 6, all one style | 15 / 15, varied tricks |
| Customer models compared | 1 model, 1 cutoff | 5 models, 12 cutoffs, 5 seeds |
| Gate-break modes | 1 (currency) | 2 (currency, overclaim) |
| Dashboard | Silent failures, raw codes, no help | Loading/error states, plain labels, glossary, history, upload template |
