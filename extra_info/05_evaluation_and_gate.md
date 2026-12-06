# 05 · Evaluation and the gate

## Why so much evaluation
The project makes claims about money and customers. Every claim needs a check that fails when the claim is false. We also deliberately break the system to show those checks actually catch problems.

## 1. Tests: `tests/` (142 passing)
- **What they cover:**
  - cleaning and leakage;
  - RFM, segments, repeat check, cohorts, pairs;
  - market metrics;
  - API routes and upload attacks;
  - explainer lookup, citations and refusals;
  - engine choice, local retry loop, Gemini repair, caveat enforcement;
  - injection guard;
  - both gate-break modes;
  - forecast approach selection;
  - answering from an uploaded file (replaces the demo, never mixes, never leaks between apps);
  - customer model comparison;
  - plots;
  - the dashboard page;
  - the plain-language upload notes.
- **How AI is handled:** Gemini and Ollama are faked in tests, so the suite runs offline and gives the same result every time.
- **Rule:** existing tests were never edited to make a change pass. One exception was disclosed: after the merge with Gemini repair, a test's expected answer had to include the appended caveat. That made the test stricter, not weaker.

## 2. The gate: `eval/run_gate.py` (`make gate`), 19 checks
| Group | Checks | What they protect |
|---|---|---|
| FACT-01..05 | Row counts, latest quarter, average ticket, volume, P2M share | Data loaded correctly |
| RULE-01 | Every recommendation validates; tracks never mix (e.g. no GBP on a market row) | The no-join rule |
| RULE-02 | Blanks preserved, never zero-filled | Honest missing data |
| SKEW-01 | API district numbers equal the shared metric functions | No difference between training and serving |
| DRIFT-01 | Quarter-on-quarter PhonePe drift computed | Data stability |
| API-01, API-02 | Good request returns 200; bad parameters return 422 | API contract |
| ATK-01..05 | Bad upload rejected; fewer than 5 customers rejected; out-of-scope, injection and district-MCC questions refused | Abuse and scope |
| MODEL-01, MODEL-02 | Repeat model has no leakage; its "beats baseline" claim matches its own AUCs; recommended model follows the rule | Model honesty |
| FCST-01 | 36 backtest forecasts use only past months; "beats baseline" matches the MAPEs; reported approach is the validation winner | Forecast honesty |

The gate does **not** require a model to win. An honest negative result passes; a dishonest positive one fails.

## 3. Deliberate failure: `make gate-break`
| Mode | Injected failure | Must be caught by |
|---|---|---|
| `currency` | A GBP unit leaks onto a market row | RULE-01 |
| `overclaim` | The forecast's "beats baseline" claim is flipped so it contradicts its own numbers | FCST-01 |

**Why two modes:** one break only proves one check works. The second shows the gate catches a different kind of failure, model dishonesty rather than data mixing. Result: break-all scores 17/19 and exits non-zero, as intended.

## 4. Retrieval eval: `eval/run_rag_eval.py`
- **Golden set:** 39 cases, made up of 18 retrieval, 6 refusal and 15 injection.
- **Results:**
  - recall@3 1.0;
  - refusal accuracy 1.0;
  - injection refusal accuracy 1.0.
- **Determinism:** retrieval is TF-IDF, so reruns give identical numbers.

## 5. Engine eval: `eval/run_engine_eval.py` (`make engine-eval`)
- **What:** the 39 golden cases through each engine (template, local, cloud), repeated `--runs N` times, reported as min-max ranges.
- **Columns:**
  - refusals held / wrongly refused;
  - model answers that passed;
  - retries and recoveries;
  - citations;
  - caveats appended;
  - latency of answered questions;
  - cost.
- **Changes made along the way:**
  - **Latency counts answered questions only.** Refusals never reach a model, and including them understated real latency.
  - **Repair is counted as a retry.** The eval runs with Gemini repair on, as `/ask` does, and counts it as a retry.
- Unconfigured engines are reported as skipped with a reason, never scored.

## 6. Prompt comparison: `eval/prompt_comparison.py`
Three prompts were tested on live Gemini:
- the original;
- an explicit-citation prompt;
- a loose "friendly analyst" prompt.

**Result:** the explicit-citation prompt was kept (14/14 grounded), and the loose prompt failed all 14. It also exposed dropped caveats, which led to caveat enforcement. `--runs 3` repeats the comparison on all 18 retrieval questions.

## 7. Plots: `scripts/make_plots.py` (`make plots`)
**Charts:** five PNGs comparing the models, drawn from the saved reports (nothing is refitted):
- forecast candidates;
- one-month-ahead backtest;
- walk-forward;
- customer AUC by cutoff;
- customer model summary.

**Where they go:** `plots/`, which is git-ignored. matplotlib is dev-only, so it is not in the Docker image.
