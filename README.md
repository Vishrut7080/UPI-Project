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

`make gate` runs the API/data evaluation and the retrieval evaluation. Run it without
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

- **Repeat-purchase model** (UCI UK retailer, GBP: method demo, not Indian customer behaviour): on a later 90 days it never saw, logistic regression on RFM ranked customers with AUC 0.793 (95% CI 0.784-0.807), ahead of recency alone (0.763) and the Champions rule (0.679). It ranks customers; it does not show what a campaign causes.
- **Model comparison:** TODO after `make model-eval`.
- **National volume forecast** (NPCI all-India monthly only): TODO after `run_market.py`. It extends past trend and season and does not explain why volume moves.