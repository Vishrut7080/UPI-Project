# UPI Merchant Intelligence (AIP2 capstone)

Question: where should an Indian MSME focus growth, and which customers should it target?
Three separate evidence tracks (never joined): PhonePe Pulse + NPCI (India market), UCI Online Retail II (customers),
and a recommendation table that stores every finding with source, period, metric, action, confidence and KPI.

## Setup status
- [x] PhonePe Pulse downloaded and flattened -> `data/processed/phonepe_district_quarter.csv`
- [x] UCI Online Retail II in `data/raw/manual/online_retail_II.xlsx` (verified, see data/SOURCES.md)
- [x] NPCI national monthly UPI totals -> `data/processed/npci_upi_national_monthly.csv` (no categories)
- [ ] NPCI merchant-category (MCC) monthly: not obtainable here; download by hand into `data/raw/manual/`
- [ ] Dockerised run through the course container (uv lock, ports 18000-18099)

## Commands
    python3 scripts/check_data.py            # what is in place
    bash scripts/download_phonepe.sh         # re-download and re-flatten PhonePe

Folders: `src/upi/` code, `scripts/` runnable helpers, `data/SOURCES.md` source register,
`data/processed/` cleaned tables, `reports/` outputs.
