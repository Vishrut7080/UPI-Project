# extra_info: what was built, changed and improved, and why

This folder explains the project's history and reasoning. The main `README.md` says how to run things; these files
say **what** was done, **why** it was done that way, **how** it works, and **what changed** along the way.

| File | Covers |
|---|---|
| [01_project_overview.md](01_project_overview.md) | The question, the three evidence tracks, the data rules, the architecture and folders |
| [02_customer_track.md](02_customer_track.md) | Cleaning, RFM segments, 90-day repeat check, cohorts, product pairs, the repeat-purchase model and the 5-model comparison |
| [03_market_track.md](03_market_track.md) | PhonePe district scores and gap flags, NPCI categories, drift checks, and the volume forecast (first approach lost, replacement chosen and tested) |
| [04_explainer_and_answer_engines.md](04_explainer_and_answer_engines.md) | Retrieval, exact lookup, citations, refusals, Gemini, the local model, repair and retry, caveat enforcement, injection hardening |
| [05_evaluation_and_gate.md](05_evaluation_and_gate.md) | Tests, the 19-check gate, the two deliberate gate breaks, the retrieval eval, the engine eval, the prompt comparison, plots |
| [06_api_and_dashboard.md](06_api_and_dashboard.md) | API routes, the heuristic review of the dashboard, question history, merchant-friendly changes |
| [07_changelog_by_pr.md](07_changelog_by_pr.md) | Every pull request in order, with the reason for it |
| [08_limitations_and_next_steps.md](08_limitations_and_next_steps.md) | What the project cannot claim, what it should not be used for, and open work |

## The short version
- **Question:** where should an Indian small merchant focus growth, which merchant categories are growing, and which customers should it target?
- **Answer shape:** a 12-row recommendation table (6 market, 6 customer). Each row has a source, period, metric, value, action, confidence, KPI and caveat. It is served by a FastAPI app with a dashboard and a cited question-answering box.
- **Honesty rules held throughout:**
  - the three data sources are never joined;
  - UK demo data is never presented as Indian behaviour;
  - blanks stay blank;
  - no causal claims;
  - every model is compared against simple baselines.
- **Where it ended up** (as of 2026-12-06):
  - 149 tests passing;
  - all 19 gate checks passing, and both deliberate gate breaks caught;
  - retrieval recall@3 1.0;
  - customer model AUC 0.787 on average over 12 cutoffs, against 0.735 for the best simple baseline;
  - volume forecast error 1.8% against 4.3% for the best simple baseline.

## Who did what
- **Vishrut:** customer track, explainer (retrieval, lookup, refusals), Gemini prompt work, local model and engine choice, engine eval, caveat enforcement, injection hardening, repeat model and model comparison, forecast model selection, plots, dashboard usability and merchant-facing changes.
- **Garima:** datasets (NPCI, PhonePe, reproducible UCI scripts), market cleaning and district/MCC pipeline, FastAPI service, telemetry, drift checks, the evaluation gate, Docker and CI, the original dashboard, Gemini integration and the Gemini repair attempt.
