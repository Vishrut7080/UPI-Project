# 02 · Customer track

All numbers here come from UCI Online Retail II: a UK online shop, 2009-2011, in GBP. They show the method, not Indian customer behaviour.

## 1. Cleaning: `src/upi/clean/uci.py`
- **What:** renames source columns, drops rows with no customer or an unreadable date, separates cancellations
  (invoice starting with "C") as returns, and drops non-positive prices and quantities. It returns the clean table,
  the returns, and a data-quality report.
- **Why one function:** the batch pipeline and a merchant's `/upload` must clean data identically, or the upload
  would be judged by different rules than the demo. Commit 5378f52 moved the cleaning into `clean_transactions` for that reason.
- **How it is checked:** table-wide invariants (price > 0, quantity > 0, no cancelled invoices remain), plus Pydantic
  validation of sample rows.

## 2. RFM and segments: `metrics.py`, `segments.py`
- **What:** each customer is scored on Recency, Frequency and Monetary value, measured **before a cutoff date**. Customers are then grouped into five segments: Champions, Loyal, At risk, New and Lost.
- **Why a cutoff:** behaviour after the cutoff is used to check the segments. Computing RFM on the whole history would leak the answer into the features.

## 3. 90-day repeat check: `repeat.py`
- **What:** the share of each segment that bought again in the 90 days after the cutoff.
- **Why:** it tests whether the segments mean anything.
- **Result:** Champions bought again at 76.7%, against 17% for Lost customers. Champions are 1,388 customers bringing 71% of revenue.

## 4. Cohorts and product pairs: `cohorts.py`, `pairs.py`
- **Cohorts:** customers are grouped by the month of their first purchase, and the share returning in month 1, 2, and later is measured. This becomes the action "nudge a second purchase within 30 days".
- **Pairs:** how often two products share an invoice (support), and how much more often than chance (lift).
- **Result:** the top pair appears together on 1,155 invoices, 5.3× more often than chance. Action: bundle or cross-sell it.
- **Guard (added later):** a pair is suggested only when its lift is above 1. At or below 1 the two products are bought together no more often than chance, so "bundle this pair" would have nothing behind it; the finding is left out and the merchant is told why.
- **Known gap:** only the top pair reaches "Ask a question"; the full top-5 list is shown on the dashboard only.

## 5. Repeat-purchase model: `model.py`
- **What:** a logistic regression on recency, frequency and spend that ranks customers by their chance of buying again in the next 90 days.
- **Why logistic regression:** with three features it is simple, its scores are calibrated, and it is easy to explain.
- **How it avoids leakage:**
  - Training labels end exactly at the test cutoff, and features use only data before it.
  - Gate check MODEL-01 verifies both.
- **Result:**
  - AUC 0.793 (95% CI 0.784-0.807), against 0.763 for recency alone and 0.679 for the Champions rule.
  - 90.9% of its top 10% bought again, against a 43.4% base rate.
- **What it does not claim:** it ranks customers. It does not measure what an offer causes, so the action says to measure any offer against a held-out group.

## 6. Model comparison (added later)
**Why:** one test date and one model could be luck. We wanted to know whether a more flexible model would do better, and whether the result holds across time.

**How:**
- **5 models:**
  - logistic regression;
  - gradient boosting;
  - random forest;
  - Gaussian naive Bayes;
  - k-nearest neighbours.
- **2 baselines:** recency only, and the Champions rule.
- **12 monthly test cutoffs:** 2010-10-15 to 2011-09-10.
- **Seeds:** models with randomness (random forest, gradient boosting) run with 5 seeds each. Their seed spread was at most 0.001 AUC.
- **Rule written before looking at results:** a challenger replaces logistic regression only if it wins by at least 0.01 AUC on **every** cutoff. Baselines can never be recommended.

**Result:**

| Model | Mean AUC | Logistic regression higher on |
|---|---|---|
| **logistic regression (kept)** | 0.787 | – |
| Gaussian naive Bayes | 0.786 | 9 of 12 |
| random forest | 0.783 | 11 of 12 |
| k-nearest neighbours | 0.782 | 12 of 12 |
| gradient boosting | 0.764 | 12 of 12 |
| baseline: recency only | 0.735 | 12 of 12 |
| baseline: Champions rule | 0.684 | 12 of 12 |

**Conclusion:** the four learned models are within about 0.005 AUC of each other. With three features, the simplest model is as good as the flexible ones, so logistic regression stays. Gate check MODEL-02 verifies that the recommended model follows the stated rule.

## 7. The merchant's own file: `/upload`
- **What:** a merchant uploads a CSV with the same 8 columns. It is cleaned by the same function, and needs at least 5 customers.
- **Result:** the merchant gets their own segment, retention and pair recommendations, in INR.
- **Later improvement:** the cleaning report is also returned as plain sentences (`data_quality_notes`), for example "We ignored 12 rows because they had no Customer ID… Next time, give every sale a customer number". A filled-in template file is offered on the page. See [06_api_and_dashboard.md](06_api_and_dashboard.md).
