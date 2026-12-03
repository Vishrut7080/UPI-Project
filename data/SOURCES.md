# Source register (fill in as you go)

| Dataset | Source | Licence | Grain | Period covered | Downloaded | Status |
|---|---|---|---|---|---|---|
| PhonePe Pulse (district map data) | https://github.com/PhonePe/pulse | CDLA-Permissive-2.0 | state/district x quarter | 2018 Q1 to 2026 Q3 | 2026-12-03 | Verified, flattened: 27,411 rows, 790 districts |
| UCI Online Retail II | https://archive.ics.uci.edu/dataset/502/online+retail+ii (UCI site blocked here; file taken from a GitHub mirror) | CC BY 4.0 | invoice line | 2009-12-01 to 2011-12-09 | 2026-12-03 | Verified: 1,067,371 rows, 2 sheets, 8 columns, 5,942 customer IDs, 243,007 rows with no customer ID. Same git hash (47b49d0) in 3 unrelated repos. Not compared against UCI's own checksum. |
| NPCI MCC monthly | Dataful / NPCI | check on download | all-India x month x MCC | | | NOT obtained: Dataful and npci.org.in blocked here and no GitHub mirror found. Manual download needed. |
| NPCI national UPI totals | NPCI product statistics, via DevashishK-cloud/upi-npci-analysis (MIT) and tyler-turnpike/upi-cap-analysis | MIT mirror of NPCI public stats | all-India x month, all UPI (no categories) | 2020-06 to 2026-09 (full series from 2016-04 in raw) | 2026-12-03 | Verified: 76 months match across two sources exactly; 9 months of a third source differ by <=0.02%. Processed: data/processed/npci_upi_national_monthly.csv |

Caveats: PhonePe is one payment app, not all UPI. registered_users and registered_merchants are cumulative,
not active counts. UCI is a UK retailer (2009-2011); it shows method, not Indian customer behaviour.
Never join the three sources into one table: they share no customer, geography or time key.
