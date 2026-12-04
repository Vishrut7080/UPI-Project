# Manual / Raw Downloads (`data/raw/manual/`)

Raw source files in this directory are excluded from Git (see `.gitignore`).

## 1. UCI Online Retail II (`online_retail_II.xlsx`)
- **Source**: https://archive.ics.uci.edu/dataset/502/online+retail+ii (CC BY 4.0)
- **Automated download & hash check**:
  ```bash
  python scripts/download_uci.py
  ```
- **Expected git blob SHA-1**: `47b49d0acea9a5b1895997e9df1fc435c42addc9`
- **Role**: UK retailer transaction dataset (2009-12-01 to 2011-12-09, 1,067,371 rows) used strictly to demonstrate the customer RFM/cohort/bundle pipeline and upload mode.

## 2. NPCI UPI Ecosystem & Product Statistics
- **Official portal**:
  - https://www.npci.org.in/product/ecosystem-statistics/upi
  - https://www.npci.org.in/product/upi/product-statistics
- **Files stored here**:
  - `npci_mcc_nov_2026.xlsx`: Official Nov 2026 MCC download (`MCC_NOV_26_7632836337.xlsx`)
  - `npci_other_categories_nov_2026.xlsx`: Official Nov 2026 Other Prominent Categories (`Nov_26_9664abafc2.xlsx`)
  - `npci_statewise_oct_2026.xlsx`: Official Oct 2026 State/District-wise UPI Product Statistics (`upi_statewise_new_October_26_f8d6b6fe09.xlsx`)
  - `npci_*_raw.json`: Raw monthly JSON snapshots extracted from NPCI's public ecosystem & product statistics endpoints (`2021-05` to `2026-11`).
- **Rebuild processed NPCI CSVs**:
  ```bash
  python scripts/build_npci_datasets.py
  ```
