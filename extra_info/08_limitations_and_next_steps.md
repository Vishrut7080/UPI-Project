# 08 · Limitations and next steps

## What the project cannot claim
- **No customer-level Indian UPI data is public.** Customer findings come from a UK online shop (2009-2011, GBP) and show the method only. A merchant's own upload replaces them in real use.
- **The tracks are never joined.** PhonePe, NPCI and UCI share no key; they meet only as finished summary rows.
- **PhonePe is one app, not all of UPI.** Users and merchants are cumulative registrations, not active counts.
- **NPCI categories are all-India only,** and NPCI's statewise file leaves 44.35% of volume unclassified.
- **The forecast** rests on one national series (78 months) and 12 test origins, covers 1-3 months ahead only, and does not explain why volume moves.
- **The repeat model ranks customers.** It does not show what a campaign or discount causes.
- **The caveat check is a text match.** A model that paraphrases a caveat still gets the exact caveat appended.
- **One uploaded file per running server, in memory only.** Two merchants on the same instance would replace each other's file; this suits the single-merchant demo, not multi-merchant production.
- **"Ask a question" knows only the top product pair.** The top-5 list is on the Customer analysis tab, not in the explainer's evidence, so "top 3 pairs" gets one pair. Wording far from "bought together" (e.g. "pairs that appear together") can score under the 0.10 match floor and return only the definition of lift.
- **Question history is per browser.** A different browser or private window starts empty.
- **NPCI reuse terms are unverified.** Attribute the figures and do not republish bulk copies.

## Should not be used for
- Predicting Indian customer behaviour from the UCI results.
- Claiming a campaign, offer or discount caused a change in sales.
- Forecasting UPI volume beyond 3 months ahead, or any state, district or category forecast.
- Category growth inside a district, competitor market share, margins or investment advice (the explainer refuses these).
- Decisions about individual customers without consent, or uploading real customer data to a public demo.

## Open work
| Item | Why it matters | Rough size |
|---|---|---|
| Per-merchant uploads | One shared upload per server is fine for the demo; real use needs a file per merchant session | Medium |
| Structured JSON output from Gemini and Ollama | Parse citations and numbers from fields instead of text, so fewer answers fail on format | Small to medium |
| Context recall, precision and faithfulness in the engine eval | Measures how much of the retrieved evidence the answer actually used | Small |
| Clean-clone and Docker rehearsal | Prove a fresh machine can build and run everything from the README | Small, but needed before the demo |
| Merge `vishrut/merchant-friendly` | After Garima reviews the `index.html` changes | – |
