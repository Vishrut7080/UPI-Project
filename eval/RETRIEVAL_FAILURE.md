# Retrieval failure: diagnosed and fixed

**Question:** "Which customers are most likely to buy again?"
**Expected:** rec:repeat_rate_90d_champions
**Before:** not in the top 6. Top 3 were def:cohort_retention (0.241), def:segments (0.226), rec:at_risk_revenue (0.158).

**Diagnosis:** after stop-word removal the query is only `customers, likely, buy`. The row says
"bought" (TF-IDF has no stemming) and no document contains "likely". Definitions containing the
literal word "buy" outranked the row. Root cause: rows use analyst wording, users ask in plain words.

**Tried and rejected:** mapping bought -> buy (row still outside the top 3); appending linked
definitions to rows (11/12 cases passed, this one still failed).

**Fix:** a plain-language alias per row (`ALIASES` in src/upi/rag/docs.py).
**After:** rank 1, score 0.23. Two paraphrases not used to write the alias also rank 1
("Which customers return most?" 0.16, "Who will come back and shop again?" 0.10).

**Remaining risk:** the second paraphrase sits exactly at MIN_RETRIEVAL_SCORE (0.10).
