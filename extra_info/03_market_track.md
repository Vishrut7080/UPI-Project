# 03 · Market track

## 1. District opportunities: `src/upi/market/district.py`, `src/upi/metrics_shared.py`
**What:** each PhonePe district's latest quarter (2026-Q3) is compared with the same quarter a year earlier, on `(state, district)` only. Four measures are computed:

| Measure | Meaning |
|---|---|
| ATV | Average transaction value: rupees per payment |
| TPM | Payments per merchant |
| UPM | Registered users per merchant |
| YoY growth | Growth in payments and in merchants against the same quarter a year earlier |

**The two flags** (simple rules, no hidden weights):

| Flag | Rule | Plain meaning |
|---|---|---|
| Acquisition gap | Payments growing (> 0) faster than merchant registrations | Demand is outpacing merchant sign-ups |
| Activation gap | Users per merchant above the median, payments per merchant below it | Merchants are signed up but little used |

**Why rules, not a model:** a merchant or an examiner can check each flag by hand. With no labelled "good district" data, a learned score would only hide its assumptions.

**Scale filter:** districts with fewer than 1,000 registered merchants are flagged but ranked after larger ones, because small bases produce extreme growth rates.

**Shared metrics:** the same functions in `metrics_shared.py` compute these for the batch reports and the API. Gate check SKEW-01 confirms the API matches them.

## 2. Merchant categories: `categories.py`
- **What:** NPCI merchant category (MCC) volume, value, average payment, share of P2M payments and YoY growth, all-India.
- **Scope rule:** NPCI does not break categories down by district. The explainer refuses questions like "how much did MCC 5411 grow in Pune?", and the dashboard states the scope above the table.

## 3. National benchmark and checks: `national.py`, `checks.py`
- **National benchmark:** monthly volume, value and average ticket (INR 1,259.53 in the latest month), plus a seasonal index.
- **Drift check:** PhonePe quarter on quarter (2026-Q2 to 2026-Q3: 782 districts matched, 36 states). Gate check DRIFT-01.
- **State subgroups:** gap rates per state, so one state cannot silently dominate the findings.

## 4. National volume forecast: `forecast.py` (the main improvement story)
### The problem
The first forecast fitted one log-linear trend plus month-of-year effects to all months from 2020 to 2026. Tested honestly on 12 later origins, it **lost to both simple baselines**. It missed by 39-45% at 1-3 months ahead (42.1% on average), against about 4% for "last value carried forward". The cause: UPI growth has slowed, and one fixed growth rate fitted over 2020-2026 overshoots badly.

That result was recorded honestly rather than hidden. The gate only requires reports to be truthful, not to win.

### What we changed, and why this way
**Why "approaches", not "models":** most candidates are fixed forecasting rules (grow the last value by last year's growth, carry the trend forward), not learned models, so the code, reports and text call them approaches. The customer track's classifiers are learned models and keep that name.

**Rule:** choose the approach on earlier months, then test it on later months it never saw. Picking the approach with the best test score would be fitting to the test.

**8 candidates:**
1. trend + season, all months (the first approach);
2. trend + season, last 24 months;
3. drift (average growth) over the last 12 months;
4. seasonal growth over 1 year: last value grown by each calendar month's growth a year earlier;
5. seasonal growth over 2 years;
6. seasonal growth over 3 years;
7. Holt's damped trend (a small grid of smoothing settings);
8. autoregression on monthly growth (AR).

**Two windows:**
- **Validation (chooses the approach):** 12 origins, 2024-07 to 2025-06. Their targets all end before the test window.
- **Test (never used for choosing):** 12 backtest origins, 2025-09 to 2026-08, forecasting 1, 2 and 3 months ahead.

**Choice:** the lowest mean validation error (MAPE). The code validates that `chosen` really is that minimum and that the report's approach equals `chosen`.

**Leak check:** every candidate, at every origin, is checked to use only months up to its origin (gate check FCST-01, 36 forecasts).

### Result
| Candidate | Validation MAPE | Test MAPE |
|---|---|---|
| trend + season, all months (first approach) | 30.7% | 42.1% |
| trend + season, last 24 months | 4.6% | 3.2% |
| drift, last 12 months | 4.1% | 3.0% |
| **seasonal growth, 1 year (chosen)** | **2.1%** | **1.8%** |
| seasonal growth, 2 years | 2.4% | 2.0% |
| seasonal growth, 3 years | 3.4% | 2.6% |
| Holt's damped trend | 3.2% | 2.5% |
| autoregression on monthly growth (AR) | 3.3% | 2.7% |

By horizon, the chosen approach missed by 1.8 / 1.7 / 2.0% at 1 / 2 / 3 months ahead. The baselines missed by:
- last value: 3.7 / 4.3 / 4.9%;
- same month last year: 20.2 / 20.1 / 19.5%.

It beats both baselines at every horizon. Refitting from 2021-01 instead chooses the same approach.

### Walk-forward check
**Why:** one select-then-test split could be lucky.

**How:** the whole procedure was repeated as if run in each month from 2026-06 to 2026-11 (6 runs).

**Result:** the chosen approach beat both baselines in all 6 runs (1.8-2.5% against 4.3-4.5% for last value). Seasonal growth was chosen 5 times and Holt's damped trend once.

### Effect on the recommendation
The forecast row changed:
- **Before:** "do not plan on it", low confidence.
- **After:** "plan on the range", medium confidence.

The forecast for 2026-12 is 26,125 mn transactions (range 25,527-26,370).

### Limits
- It rests on one national series of 78 months and 12 test origins.
- It covers only 1-3 months ahead.
- It extends recent growth and season; it does not explain why volume moves.
- It gives no state, district or category forecasts.
