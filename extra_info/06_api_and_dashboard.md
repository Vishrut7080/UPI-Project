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
| `POST /ask` | Cited answer or refusal, with `mode`, cost and latency |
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
- **The Ask box answers from the demo shop and market data, not from an uploaded file.** So it is labelled "Ask a question", not "Ask about your customers", and the page says so.
- **Two proposed starter questions were replaced.** "What sells well together?" was refused, and "Which customers should I target this week?" only returned a definition.
- **No current finding is low confidence** (6 high, 6 medium), so the caution box appears only if a model stops beating its baseline.
