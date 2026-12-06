# UPI Merchant Intelligence (AIP2 capstone)

Question: where should an Indian MSME focus growth, which merchant categories are growing, and which customers should it target?
Three separate evidence tracks (never joined): PhonePe Pulse + NPCI (India market, macro benchmarks, P2P/P2M & MCC categories), UCI Online Retail II (customer method & upload demo), and a recommendation table that stores every finding with source, period, metric, action, confidence and KPI.

## Data status
- [x] PhonePe Pulse downloaded and flattened -> `data/processed/phonepe_district_quarter.csv` (`27,411` rows, `790` districts, `2018 Q1–2026 Q3`)
- [x] NPCI national monthly UPI totals -> `data/processed/npci_upi_national_monthly.csv` (`78` months, `2020-06` to `2026-11`)
- [x] NPCI Merchant Category (MCC) monthly -> `data/processed/npci_mcc_monthly.csv` (`59` months, `2022-01` to `2026-11`, `1,829` rows)
- [x] NPCI Other Prominent Categories monthly -> `data/processed/npci_other_categories_monthly.csv` (`32` months, `2024-04` to `2026-11`, `254` rows)
- [x] NPCI P2P vs P2M monthly split -> `data/processed/npci_p2p_p2m_monthly.csv` (`59` months, `2022-01` to `2026-11`, `59` rows)
- [x] NPCI Statewise Oct 2026 district snapshot -> `data/processed/npci_statewise_oct_2026.csv` (`817` rows)
- [x] UCI Online Retail II downloaded, verified (`47b49d0acea9`), and cleaned -> `data/raw/manual/online_retail_II.xlsx`, `data/processed/uci_clean.parquet` (`805,549` rows), `data/processed/uci_returns.parquet` (`18,744` rows), `data/processed/uci_data_quality.json`
- [x] Dockerised run through the course container (`uv.lock`, ports 18000-18099)

## Docker demo

Generate the cleaned UCI parquet before building the image. GitHub Actions already runs both preparation scripts before its Docker build.

    python scripts/download_uci.py
    python scripts/prepare_uci.py
    docker build -t upi-merchant-intelligence .
    docker run --rm -p 18000:18000 upi-merchant-intelligence

The dashboard uses cited template answers by default. To enable hosted Gemini generation,
set `GEMINI_API_KEY` in the server environment. In Docker, pass the existing environment
variable through with `docker run --rm -e GEMINI_API_KEY -p 18000:18000 upi-merchant-intelligence`.
Only the question and retrieved project evidence are sent to Gemini. The response `mode`
reports `llm`, `local`, or `template`. Set `GEMINI_MODEL` before starting the server to override
the default `gemini-3.5-flash-lite`. Pass `-e GEMINI_MODEL` to Docker to use that
override in a container. The cost metric estimates paid-tier text usage for Gemini
2.5, 3.1, and 3.5 Flash-Lite. Other models report zero estimated cost until their
rates are configured in the adapter.

## Answer engines: cloud, local or no AI
The merchant chooses how `/ask` answers, using the dropdown next to the Ask box (or `"engine"` in the `/ask` body):

| Engine | What answers | Data leaves the machine? |
|---|---|---|
| `auto` (default) | Gemini if `GEMINI_API_KEY` is set, else the local model if `OLLAMA_MODEL` is set, else template | only with Gemini |
| `cloud` | Gemini | yes (question + retrieved evidence) |
| `local` | a local [Ollama](https://ollama.com) model on this machine | no |
| `template` | cited template text built from the table, no model | no |

The response `mode` reports what actually answered: `llm`, `local` or `template`. Every model answer must cite
only retrieved IDs and use only numbers from the evidence. A rejected answer can get one repair attempt.
If repair fails, the API returns the cited template. If a model answer drops the caveat of a row it cites (for
example "UK online retailer ... not Indian UPI customer behaviour"), the caveat is appended in code and logged as
`caveat_enforced`, so no model answer can lose it.

**Cloud repair.** A Gemini response with a missing citation, an unknown citation ID,
or an unsupported number gets one repair attempt using the same evidence and
remaining request time. Both attempts share a request ID and their estimated
costs are added together. The prompt-comparison script still measures the first response from each prompt.

**Local model (data sovereignty).** Run locally, outside Docker (the image does not include Ollama):

    ollama pull llama3.2:3b
    $env:OLLAMA_MODEL = "llama3.2:3b"           # PowerShell; use export OLLAMA_MODEL=... in bash
    uv run uvicorn src.upi.api.app:app --port 18000

- Only a loopback `OLLAMA_HOST` (`127.0.0.1`, `localhost`, `::1`) is accepted; any other host is refused and logged.
- Each local answer logs `local_generation` with `"outbound_network": false`, and costs 0.
- **Bounded self-correction loop:** if a local draft fails a check (no citation, unknown citation, unknown number),
  the model gets one retry with feedback naming the failure (`local_retry`). After 2 attempts it falls back to the
  template (`local_fallback`). Connection errors are not retried.
- Use a non-"thinking" model such as `llama3.2:3b`; reasoning text fails the citation check.
- Sovereignty here means the data stays on the device. The model weights are not Indian-built and the prompts are
  English only; `OLLAMA_MODEL` accepts any model Ollama can run.

**Measuring the harness and the loop together.** `python eval/run_engine_eval.py` (or `make engine-eval`)
runs all 39 golden cases through each engine and writes `reports/engine_eval.json`. Models are not perfectly
consistent, so `--runs N` repeats each engine N times and every cell shows the min-max across runs
(`--out PATH` writes the report elsewhere):

| Column | Meaning |
|---|---|
| `refusal` / `wrong_ref` | refusal and injection cases refused / answerable cases wrongly refused: the harness must hold for every engine |
| `model_ans` | answers where the model's own text passed the checks (the rest fell back to the template) |
| `retries` / `recovered` | second attempts used (local retry or Gemini repair) / answers that passed only after one (the loop's measured benefit) |
| `cited` | final answers that cite an expected source |
| `caveats` | model answers whose dropped caveat was appended in code |
| `ans_p50` / `ans_p95` / `cost_usd` | latency of answered questions (refused ones never reach a model) and cost per engine |

Engines that are not configured are reported as skipped with the reason, never scored. The cloud engine makes
one paid Gemini call per answerable case (two when a repair is needed). Every engine runs with repair on, as `/ask`
does. Set `OLLAMA_MODEL` and/or `GEMINI_API_KEY` to measure the local and cloud engines; rerun after any change
to the answer code, because the committed report reflects the code it was run on.
The script exits 1 if any engine that ran broke a refusal or wrongly refused.

`make gate` runs the API/data evaluation (19 checks) and the retrieval evaluation. It reads
`reports/customer_model.json`, `reports/model_comparison.json` and `reports/volume_forecast.json`,
so run the three model commands below first in a fresh clone. Run it without
`GEMINI_API_KEY` or `OLLAMA_MODEL` for a deterministic check.

## Run locally (without Docker)
Python 3.12 and [uv](https://docs.astral.sh/uv/) are required.

    uv sync                                          # install the locked environment
    uv run python scripts/download_uci.py            # download & verify UCI Online Retail II
    uv run python scripts/prepare_uci.py             # build data/processed/uci_clean.parquet
    make reports PYTHON="uv run python"              # customer model, market + forecast, model comparison
    uv run uvicorn src.upi.api.app:app --port 18000  # dashboard at http://localhost:18000

Without `make` (e.g. on Windows), run `uv run python scripts/run_customer.py`,
`uv run python scripts/run_market.py` and `uv run python eval/run_model_eval.py` instead of `make reports`.

The dashboard was revised against Nielsen's 10 usability heuristics: every table shows loading and error states with
a retry, AI options not set up on the server are disabled (`/health` reports `engines`), the answer says when cited
facts replaced an AI answer and why, flags and abbreviations use plain names with tooltips, tables sort, search and
download as CSV, the open tab is kept in the URL, "How to read this" opens a glossary, a History button lists past
questions and answers (kept in the browser only, with "Clear all"), and request ids, latency and
raw checks sit in a collapsed Operator view.

For merchants: every recommendation leads with the action and gives the finding as the reason; a low-confidence
finding opens with a "treat this one with caution" warning. The upload screen offers a filled-in template
(`GET /sample.csv`, saved as `sales_template.csv`: a made-up shop with 40 customers over 11 months, built so all five
customer findings appear, which a test checks) and a column guide. `/upload` returns `data_quality_notes` (the
cleaning report as plain sentences: what was used, what was ignored and how to fix the file) and `missing_findings`
(each finding the file cannot support yet, and why). A product pair is suggested as a bundle only when its lift is
above 1, i.e. bought together more often than chance. A banner says the demo customer data is a UK
shop in GBP and that an upload is shown in INR. "Ask a question" is on the front page, says what is safe to ask,
and offers starter questions that a test checks are answered.

**Asking about your own file.** After a successful upload, "Ask a question" answers customer questions from the
merchant's file instead of the UCI demo: every demo-shop row leaves the table it answers from, so an answer never
mixes the UK shop's numbers with the merchant's own (a small file may produce only some findings), and market
answers are unchanged. A second upload replaces the first; a rejected upload keeps the previous one; `DELETE /upload`
(the page's "Remove my file") goes back to the demo. The explainer is rebuilt once per upload, never per question.
`/recommendations` stays the published 12-row table. The file is held in the server's memory only, one per running
server (see Limitations).

## API
| Route | What it returns |
|---|---|
| `GET /health` | service status, configured answer engines, and whether an upload is active |
| `GET /districts` | ranked PhonePe district opportunities (bad parameters return 422) |
| `GET /categories` | NPCI merchant-category (MCC) growth, all-India only |
| `GET /segments` | UCI customer segments, repeat rates, product pairs, and the number of cohort months |
| `GET /recommendations` | the 12-row recommendation table (6 market, 6 customer) |
| `POST /upload` | run the customer engine on a merchant's own sales CSV (10 MB cap; fewer than 5 customers returns 422) |
| `POST /ask` | cited answer from the explainer, or a refusal with a reason (customer answers use the uploaded file, if any) |
| `DELETE /upload` | forget the uploaded file; customer answers go back to the demo |
| `GET /sample.csv` | the filled-in template file (synthetic; shows every customer finding) |
| `GET /checks` | PhonePe quarter-over-quarter drift and state subgroup checks |
| `GET /metrics` | overall request latency, plus request counts, errors, and estimated model cost by route |

Invalid input returns a 4xx. Unexpected server errors return 500. Every response carries an `X-Request-ID` that also appears in the JSON logs.

## Evaluation gate and deliberate failure
    make test                     # pytest
    make lint                     # ruff
    make gate                     # 19 gate checks + retrieval/refusal/injection eval; exits 1 on any failure
    make gate-break               # injects two different deliberate failures and exits nonzero

`make gate-break` runs `python -m eval.run_gate --break-gate all`, which injects two different kinds of failure,
and the gate must catch each with the check meant for it:

| Mode | Deliberate failure | Check that must fail |
|---|---|---|
| `currency` | a GBP unit leaks onto a market row (data rule: the tracks never mix) | RULE-01 |
| `overclaim` | the forecast report's `beats_baseline` claim is flipped so it contradicts its own MAPEs (honest forecast claims) | FCST-01 |

`--break-gate` alone (or `GATE_BREAK=1`) is the original `currency` demo; `--break-gate overclaim` runs the second
one alone. The underlying Python command exits with status 1 whenever it detects an injected violation.

## Commands
    python scripts/check_data.py             # verify all datasets in place
    python scripts/download_uci.py           # download & verify UCI Online Retail II
    python scripts/prepare_uci.py            # clean UCI into parquet + data-quality JSON
    python scripts/build_npci_datasets.py    # rebuild processed NPCI CSVs from raw snapshots
    bash scripts/download_phonepe.sh         # re-download and re-flatten PhonePe

Folders: `src/upi/` code, `scripts/` runnable helpers, `data/SOURCES.md` source register, `data/processed/` cleaned tables, `reports/` outputs.

## Models and forecasting approaches (method demos, each against simple baselines)
    python scripts/run_customer.py      # customer tables + reports/customer_model.json
    python scripts/run_market.py        # market reports + reports/volume_forecast.json
    make model-eval                     # model comparison -> reports/model_comparison.json
                                        # (without make: python eval/run_model_eval.py)
    make plots PYTHON="uv run python"   # graphs comparing the models -> plots/ (git-ignored; needs uv sync)

- **Repeat-purchase model** (UCI UK retailer, GBP: method demo, not Indian customer behaviour): on a later 90 days it never saw, logistic regression on RFM ranked customers with AUC 0.793 (95% CI 0.784-0.807), ahead of recency alone (0.763) and the Champions rule (0.679); 90.9% of its top 10% bought again, against a 43.4% base rate. It ranks customers; it does not show what a campaign causes.
- **Model comparison:** 5 models on 12 monthly test cutoffs (2010-10-15 to 2011-09-10); random forest and gradient boosting run with 5 seeds each (seed spread at most 0.001 AUC). A challenger replaces logistic regression only if it wins by at least 0.01 AUC on every cutoff, so the harness keeps logistic regression:

  | Model | AUC range (mean) | Precision top 10% (mean) | Brier (mean) | Logistic regression higher on |
  |---|---|---|---|---|
  | **logistic regression (kept)** | 0.726-0.821 (0.787) | 0.867 | 0.189 | - |
  | Gaussian naive Bayes | 0.722-0.818 (0.786) | 0.862 | 0.207 | 9 of 12 |
  | random forest | 0.721-0.818 (0.783) | 0.870 | 0.190 | 11 of 12 |
  | k-nearest neighbours | 0.725-0.816 (0.782) | 0.866 | 0.191 | 12 of 12 |
  | gradient boosting | 0.699-0.798 (0.764) | 0.850 | 0.200 | 12 of 12 |
  | baseline: recency only | 0.646-0.777 (0.735) | 0.672 | - | 12 of 12 |
  | baseline: Champions rule | 0.625-0.713 (0.684) | 0.715 | - | 12 of 12 |

  The four learned models are within about 0.005 AUC of each other on average: with three features (recency, frequency, spend), the simplest model is as good as the flexible ones.
- **National volume forecast** (NPCI all-India monthly only). The first approach, one log trend plus month-of-year over 2020-2026, did **not** beat the baselines: it missed by 39-45% 1 to 3 months ahead, because UPI growth has slowed and one fixed growth rate overshoots. The forecast now **chooses among 8 forecasting approaches on earlier months only** (12 validation origins, 2024-07 to 2025-06, whose targets end before the test window), then tests the winner on the 12 later backtest origins (2025-09 to 2026-08) it never saw. The winner, last value grown by each calendar month's growth a year earlier, missed by 1.7-2.0% 1 to 3 months ahead, against 3.7-4.9% for last value carried forward and 19-20% for same month last year, so it beats both baselines at every horizon; refitting from 2021-01 chooses the same approach. Every candidate's validation and test error is in `reports/volume_forecast.json`:

  | Candidate | Validation MAPE (chooses) | Test MAPE |
  |---|---|---|
  | trend + season, all months (first approach) | 30.7% | 42.1% |
  | trend + season, last 24 months | 4.6% | 3.2% |
  | drift, last 12 months | 4.1% | 3.0% |
  | **seasonal growth, 1 year (chosen)** | **2.1%** | **1.8%** |
  | seasonal growth, 2 years | 2.4% | 2.0% |
  | seasonal growth, 3 years | 3.4% | 2.6% |
  | Holt's damped trend | 3.2% | 2.5% |
  | autoregression on monthly growth (AR) | 3.3% | 2.7% |

  **Walk-forward (6 runs):** repeating select-then-test as if run in each month from 2026-06 to 2026-11, the chosen approach beat both baselines every time (1.8-2.5% against 4.3-4.5% for last value); seasonal growth was chosen 5 times, Holt's damped trend once. The gate rejects a report whose approach is not its own validation winner. One national series of 78 months is small; the forecast extends recent growth and season and does not explain why volume moves.

The recommendation table holds 12 rows: 6 market (including the forecast result) and 6 customer (including the repeat model). The gate checks that these reports are truthful (MODEL-01, MODEL-02, FCST-01); it does not require a model or forecasting approach to win, so an honest negative result would still pass.

## Evaluation
- `python -m pytest -q`: 149 tests. Ollama and Gemini are faked in the tests for the engine choice, the local model and its retry loop, Gemini repair, caveat enforcement, the injection guard, both gate-break modes, repeated runs, forecast approach selection, the comparison graphs, the dashboard page, and answering from an uploaded file.
- `python eval/run_engine_eval.py --runs 3`: harness and retry loop measured per engine, as min-max across runs (refusals, model answers, retries, citations, caveats appended, p50/p95 latency of answered questions, cost) -> `reports/engine_eval.json`.
- `python -m eval.run_gate`: 19 checks (data facts, contract and no-join rule, skew, drift, API errors, upload attacks, refusals, and the three model checks).
- `python eval/run_rag_eval.py`: 39 golden cases (18 retrieval, 6 refusal, 15 injection); recall@3 1.0, refusal accuracy 1.0, injection refusal accuracy 1.0. Retrieval is TF-IDF with no model, so repeated runs give identical numbers; ranges matter only for the model-backed evals.
- `eval/prompt_comparison.md`: the first live Gemini prompt comparison, one run (explicit-citation prompt 14/14 grounded, loose prompt 0/14). `python eval/prompt_comparison.py --runs 3` repeats it on all 18 retrieval questions and writes min-max ranges to `eval/prompt_comparison_repeated.md` (needs a working `GEMINI_API_KEY`).
- `eval/INJECTION_REVIEW.md`: why the injection cases were widened from 6 to 15 varied tricks, and the stronger guard.
- `eval/RETRIEVAL_FAILURE.md`: two retrieval failures, diagnosed and fixed without lowering the 0.10 score floor.

## Limitations
- **No customer-level Indian UPI data is public.** The customer track runs on UCI Online Retail II, a UK online retailer (2009-2011, GBP). It demonstrates the method; a merchant's own sales file replaces it in real use.
- **The tracks are never joined.** PhonePe, NPCI and UCI share no customer, geography or category key. They meet only as finished summary rows in the recommendation table.
- **PhonePe is one payment app, not all UPI.** Registered users and merchants are cumulative registrations, not active counts. Blanks stay blank, never zero-filled.
- **NPCI categories are all-India only,** and NPCI's statewise file leaves 44.35% of volume unclassified.
- **The template explainer is not generation.** Without `GEMINI_API_KEY` it returns cited template text built from the table. With a key, Gemini answers are accepted only if every citation and number is grounded, and any dropped caveat of a cited row is appended in code. The caveat check is a text match, so a model that paraphrases a caveat gets the exact caveat appended as well.
- **The first volume forecast lost to simple baselines.** Its replacement was chosen on earlier months and beats them on later ones, but it rests on one national series and 12 test origins, and covers only 1 to 3 months ahead.
- **One uploaded file per running server, in memory only.** Two merchants on the same instance would replace each
  other's file; this suits the single-merchant demo, not multi-merchant production. The file is gone on restart.
- **"Ask a question" knows only the top product pair.** The top-5 list is on the Customer analysis tab, not in the explainer's evidence, so "top 3 pairs" gets one pair. Wording far from "bought together" (e.g. "pairs that appear together") can score under the 0.10 match floor and return only the definition of lift.
- **NPCI reuse terms are unverified** (see `data/SOURCES.md`): attribute the figures and do not republish bulk copies of the NPCI tables.

## Should not be used for
- Predicting Indian customer behaviour from the UCI results, or applying UCI-trained weights to any other data.
- Claiming that a campaign, offer or discount caused a change in sales: the repeat model ranks customers, it does not measure effects.
- Forecasting UPI volume beyond 3 months ahead, or any state, district or category forecast.
- Category growth inside a district, competitor market share, margins or investment advice (the explainer refuses these).
- Decisions about individual customers without the merchant's consent, or uploading real customer data to a public demo.
