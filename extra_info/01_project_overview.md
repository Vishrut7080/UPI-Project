# 01 · Project overview

## What
UPI Merchant Intelligence answers three questions for an Indian MSME (micro, small or medium business):
1. **Where** should it focus growth? (Indian districts)
2. **Which** merchant categories are growing? (all-India)
3. **Which** of its own customers should it target? (its own sales data)

## The three evidence tracks
| Track | Data | What it gives | What it cannot give |
|---|---|---|---|
| India market | PhonePe Pulse, district by quarter (27,411 rows, 790 districts, 2018 Q1 to 2026 Q3) | District payment growth, merchants, users | All of UPI: it is one app; registrations are cumulative, not active |
| India benchmarks | NPCI monthly totals (2020-06 to 2026-11), MCC categories (2022-01 to 2026-11), P2P/P2M split, statewise snapshot | National volume, ticket size, category growth | Any district breakdown of categories |
| Customer method | UCI Online Retail II, a UK online shop (2009-2011, GBP, 805,549 clean rows) | A worked example of customer analytics | Indian customer behaviour |

All three meet in one **recommendation table**: 12 rows, each with source, track, period, metric, value, unit, action,
confidence, KPI and caveat (`src/upi/schema.py`, a shared Pydantic model).

## Why it is built this way
- **No public customer-level Indian UPI data exists.** So the customer method is shown on UK data and made reusable
  on a merchant's own file through `/upload`, rather than pretending the UK numbers describe India.
- **The sources share no key** (no customer, geography or category in common). Joining them would invent
  relationships. They meet only as finished summary rows, and a gate check (RULE-01) enforces that.
- **Every finding carries its own caveat and confidence,** so the dashboard, the API and the question-answering box
  cannot show a number without its limits.

## Data rules held throughout
- PhonePe, NPCI and UCI are never joined.
- UCI is a method demo, never described as Indian behaviour. Its currency (GBP) never appears on a market row.
- Blanks stay blank (never filled with zero). Gate check RULE-02 verifies this.
- No causal claims: the customer models rank and the forecasting approaches extend trends; neither says what a campaign causes.

## How the code is laid out
| Folder | Contents |
|---|---|
| `src/upi/clean/` | UCI cleaning (`clean_transactions`), shared by the batch pipeline and `/upload`; plain-language cleaning notes |
| `src/upi/customer/` | RFM, segments, repeat check, cohorts, product pairs, repeat model, pipeline |
| `src/upi/market/` | District scores, MCC categories, national benchmark, drift checks, volume forecast |
| `src/upi/rag/` | Explainer: corpus, TF-IDF retrieval, exact lookup, guard, Gemini adapter, local model |
| `src/upi/api/` | FastAPI app and the static dashboard (`static/index.html`) |
| `scripts/` | Download, prepare and run scripts; `make_plots.py` |
| `eval/` | Gate, retrieval eval, engine eval, model eval, prompt comparison, failure write-ups |
| `reports/` | Generated JSON and CSV outputs the API and gate read |
| `tests/` | pytest suite (135 tests) |

## Tooling
- **Environment:** Python 3.12 with uv; `uv.lock` pins every dependency.
- **Quality checks:** ruff for linting; GitHub Actions CI.
- **Deployment:** a Docker image serving the API on port 18000.
- **Plots:** matplotlib is a dev-only dependency, so the Docker image (`uv sync --frozen --no-dev`) stays small.
