# 06 · API and dashboard

## API: `src/upi/api/app.py` (Garima, with additions)
| Route | Returns |
|---|---|
| `GET /health` | Status, counts, and (added) `engines`: which answer engines are configured |
| `GET /districts` | Ranked district opportunities, with filters for state, flag and limit |
| `GET /categories` | NPCI category table, sorted by volume or growth |
| `GET /segments` | UCI demo segments, repeat rates, product pairs |
| `GET /recommendations` | The 12-row recommendation table |
| `POST /upload` | The customer engine on a merchant's CSV; (added) `data_quality_notes` in plain sentences |
| `POST /ask` | Cited answer or refusal, with `mode`, cost and latency; customer answers use the uploaded file if one is active |
| `DELETE /upload` | Forget the uploaded file; customer answers go back to the demo |
| `GET /checks` | Drift and state-subgroup checks |
| `GET /metrics` | Latency, request counts, errors, estimated model cost |

**Errors and tracing:**
- Invalid input returns 4xx and unexpected errors return 500.
- Every response carries an `X-Request-ID`, which also appears in the JSON logs.
- Question text is not logged.

## Dashboard round 1: usability review (PR #16)
**Why:** we reviewed the page against Nielsen's 10 usability heuristics. The worst problems (severity 3 of 4) were:
- tables failed silently, with no loading state;
- the page fell back from AI to cited facts without saying why;
- jargon and raw ratios (`acquisition_gap`, 0.7673);
- "Test validation" overwrote the merchant's pasted file;
- AI options could be picked when not set up;
- upload errors appeared as raw JSON;
- developer data was mixed into the merchant view;
- there was no help.

**What changed, by heuristic:**
| # | Heuristic | How it was fixed |
|---|---|---|
| 1 | Visibility of system status | Loading and error states with "Try again" on every table; buttons disabled while waiting; each answer names who answered and why cited facts replaced an AI answer |
| 2 | Match with the real world | Plain flag names ("Demand outpacing merchants", "Merchants signed up but little used"); %, ₹ and × instead of raw values; "Analysis ready" instead of "HTTP 200 Success" |
| 3 | User control and freedom | Open tab kept in the URL (refresh and Back work); confirm before replacing text; the bad-file test no longer touches the user's input; example questions fill the box instead of sending |
| 4 | Consistency and standards | Proper tabs with arrow keys; filters apply on change everywhere; one capitalisation style and one separator |
| 5 | Error prevention | AI options not set up on the server are disabled (from `/health` `engines`); CSV columns checked before upload |
| 6 | Recognition rather than recall | Tooltips on ATV, TPM, UPM, MCC, P2M, YoY; a legend for the two gaps |
| 7 | Flexibility and efficiency | Sort by column header, find a district by name, download tables as CSV |
| 8 | Minimalist design | request_id, latency and raw checks moved into a collapsed Operator view |
| 9 | Error recovery | Upload errors list what is wrong and how to fix it |
| 10 | Help and documentation | "How to read this" glossary |

**Question history (same PR):** a History button lists past questions with status, engine, time, the answer and "Ask again".
- **Storage:** up to 50 entries, kept in the browser only (localStorage) and never sent to the server.
- **Clearing:** "Clear all" asks before deleting.

## Dashboard round 2: merchant-friendly changes (branch `vishrut/merchant-friendly`)
**Why:** a shop owner, not an analyst, should be able to use the page without help. Seven gaps were identified:

| # | Gap | What changed | How |
|---|---|---|---|
| 1 | Merchants had to match 8 exact column names with no example | **Download the template**: a filled-in `sales_template.csv`, plus a column guide with an example per column | Generated in the browser; the same sample as "Load the example" |
| 2 | The cleaning report read like a log (`dropped_missing_customer_id_rows`) | `/upload` returns `data_quality_notes`, e.g. "We ignored 12 rows because they had no Customer ID… Next time, give every sale a customer number" | `src/upi/clean/report_text.py`; amounts in ₹ with Indian digit grouping; raw report under "Technical details" |
| 3 | A low-confidence finding was only a small coloured badge | Amber border and a "⚠ Treat this one with caution" box with the reason, shown first | In the shared card renderer |
| 4 | The Q&A box was hidden in the last tab | "Ask a question" on the front banner; a plain invitation and what is safe to ask | The safety line is true: question text is not logged; Cloud AI sends it to Google, which the page says |
| 5 | Cards led with the statistic | The action is the headline; the finding follows as "Why:" | Same card for recommendations and upload results |
| 6 | GBP demo and INR upload could confuse | A banner: "You're viewing demo data… in pounds (£). Upload your own sales file to see your numbers in rupees (₹)"; it changes after an upload | On the Recommendations and Customer analysis tabs |
| 7 | A blank box intimidates | Starter questions in two groups: "About customers" and "About the India market" | A test checks each customer starter question is answered with a cited finding |

**Decisions worth knowing:**
- **The Ask box now answers from an uploaded file** (branch `vishrut/upload-rag`, below).
- **Two proposed starter questions were replaced.** "What sells well together?" was refused, and "Which customers should I target this week?" only returned a definition.
- **No current finding is low confidence** (6 high, 6 medium), so the caution box appears only if a model stops beating its baseline.

## Ask from your own file (branch `vishrut/upload-rag`)
**Why:** merchants want to ask about their own customers, but `/ask` could only use the UK demo shop.

**Two gaps found in the code:**
1. `/upload` returned its findings and never stored them.
2. `/ask` always used one explainer built at startup (`@lru_cache`), so its evidence never changed.

**What changed and how:**
| Piece | Change |
|---|---|
| `rag/table.py` | `with_upload(base, rows)`: market rows stay, **every demo-shop row leaves**, the upload's rows join. At most 12 rows, one per metric |
| `rag/answer.py` | `answer(..., explainer=None)`: without an explainer it behaves exactly as before |
| `api/app.py` | A successful upload builds one explainer and keeps it on the app's state; `/ask` uses it; `DELETE /upload` forgets it; `/health` reports `merchant_upload` |
| `static/index.html` | The Ask tab says which data answers; a "Remove my file" button; the Cloud AI line says matching findings from your file (summaries, never the file) go to Google |

**Decisions:**
- **Replace, never stack.** The table allows at most 12 rows, and upload rows share metric names with the demo rows, so stacking would fail validation and make citations ambiguous. A second upload replaces the first; a rejected one keeps the previous file.
- **No mixing.** A small file can produce only some findings (an 8-customer sample gave 2 of 5). If the missing ones fell back to the demo, one answer could mix £ demo numbers with the merchant's ₹ numbers, and the merchant would read both as theirs. So all demo rows leave while a file is active.
- **Stored per app, not in a global.** Each running app (and each test) has its own upload, so nothing leaks between them.
- **`/recommendations` is unchanged.** The published table, the gate and the README keep their 12 rows.
- **The gate's track rule still holds.** RULE-01 separates rows by track and source, not by currency, so INR upload rows on the customer track pass.

## A template that shows every finding (branch `vishrut/better-template`)
**Problem found while checking the upload-to-Ask feature:** the downloadable template (8 customers, 2 products) produced only 2 of the 5 customer findings, and one of them was a "bundle" at lift 1.0×, which means nothing. Asked "How much do my best customers bring in?", the explainer answered with the nearest finding (at-risk revenue), with no explanation.

**What changed:**
| Change | Why | How |
|---|---|---|
| Bundle only when lift > 1 | Lift 1 means "together as often as chance"; below 1, less often. Recommending a bundle there is wrong for any file, not just the template | One filter in `customer/pipeline.py`. The UCI demo pair (5.35×) is unaffected, so the gate and reports are unchanged |
| `missing_findings` in `/upload` | A merchant should know why a question has no direct answer | `missing_finding_notes()` in `clean/report_text.py`, one plain sentence per finding; the page lists them under "What your file can't show yet" |
| A richer template, served by the API | Show every finding in the demo; keep one source of truth | `customer/sample.py` builds 40 synthetic customers in five behaviour groups (Champions, Loyal, At risk, New, Lost) over 11 months, 6 products, chai + biscuits as a real bundle; `GET /sample.csv` serves it and the page downloads or loads it from there |

**Result with the template:** all five findings. Champions bought again at 75% against 12% for Lost, Champions bring 38% of revenue, ₹19,180 at risk, 56% first-month return, and chai + biscuits together 2.7× more often than chance. "How much do my best customers bring in?" now cites the best-customer finding from the file.

