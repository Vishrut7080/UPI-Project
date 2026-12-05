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
- [ ] Dockerised run through the course container (`uv.lock`, ports 18000-18099)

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
reports `llm` or `template`. Set `GEMINI_MODEL` before starting the server to override
the default `gemini-3.5-flash-lite`. Pass `-e GEMINI_MODEL` to Docker to use that
override in a container. The cost metric estimates paid-tier text usage for Gemini
2.5, 3.1, and 3.5 Flash-Lite. Other models report zero estimated cost until their
rates are configured in the adapter.

`make gate` runs the API/data evaluation (19 checks) and the retrieval evaluation. It reads
`reports/customer_model.json`, `reports/model_comparison.json` and `reports/volume_forecast.json`,
so run the three model commands below first in a fresh clone. Run it without
`GEMINI_API_KEY` for a deterministic check.

## Commands
    python scripts/check_data.py             # verify all datasets in place
    python scripts/download_uci.py           # download & verify UCI Online Retail II
    python scripts/prepare_uci.py            # clean UCI into parquet + data-quality JSON
    python scripts/build_npci_datasets.py    # rebuild processed NPCI CSVs from raw snapshots
    bash scripts/download_phonepe.sh         # re-download and re-flatten PhonePe

Folders: `src/upi/` code, `scripts/` runnable helpers, `data/SOURCES.md` source register, `data/processed/` cleaned tables, `reports/` outputs.

## Models (method demos, each against simple baselines)
    python scripts/run_customer.py      # customer tables + reports/customer_model.json
    python scripts/run_market.py        # market reports + reports/volume_forecast.json
    make model-eval                     # model comparison -> reports/model_comparison.json
                                        # (without make: python eval/run_model_eval.py)

- **Repeat-purchase model** (UCI UK retailer, GBP: method demo, not Indian customer behaviour): on a later 90 days it never saw, logistic regression on RFM ranked customers with AUC 0.793 (95% CI 0.784-0.807), ahead of recency alone (0.763) and the Champions rule (0.679); 90.9% of its top 10% bought again, against a 43.4% base rate. It ranks customers; it does not show what a campaign causes.
- **Model comparison:** on 4 test cutoffs (2011-06-12 to 2011-09-10), logistic regression (AUC 0.793-0.821) beat gradient boosting (0.777-0.798) every time and beat both baselines every time, so the harness keeps logistic regression. The challenger is recommended only if it wins by at least 0.01 AUC on every cutoff.
- **National volume forecast** (NPCI all-India monthly only): a log trend plus month-of-year regression did **not** beat the baselines. Over 12 backtest origins (2025-09 to 2026-08) it missed by 39-45% 1 to 3 months ahead, against 4-5% for last value carried forward and 19-20% for same month last year; refitting from 2021-01 still missed by 30-35%. One straight trend over 2020-2026 overshoots because UPI growth has slowed, so we do not publish its forecast. It does not explain why volume moves.

The recommendation table holds 12 rows: 6 market (including the forecast result) and 6 customer (including the repeat model). The gate checks that these reports are truthful (MODEL-01, MODEL-02, FCST-01); it does not require a model to win, so an honest negative result still passes.

## Evaluation
- `python -m pytest -q`: 44 tests.
- `python -m eval.run_gate`: 19 checks (data facts, contract and no-join rule, skew, drift, API errors, upload attacks, refusals, and the three model checks).
- `python eval/run_rag_eval.py`: 30 golden cases; recall@3 1.0, refusal accuracy 1.0, injection refusal accuracy 1.0.
- `eval/prompt_comparison.md`: live Gemini prompt comparison (explicit-citation prompt 14/14 grounded, loose prompt 0/14).