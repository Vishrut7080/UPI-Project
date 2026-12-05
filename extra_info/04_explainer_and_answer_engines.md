# 04 · Explainer and answer engines (`/ask`)

## What it does
A merchant types a question. The explainer:
1. finds the relevant findings, definitions and limits;
2. looks up the exact numbers from the recommendation table;
3. answers with citations, or refuses with a reason.

## How it works: `src/upi/rag/`
| Step | File | What and why |
|---|---|---|
| Corpus | `docs.py` | The 12 table rows, definitions (RFM, lift, MAPE, gaps…), source notes and limitations. Each row has a plain-language alias, because merchants ask in everyday words, not analyst wording. |
| Retrieval | `retrieve.py` | TF-IDF, with no model, so results are deterministic and testable. A score floor of 0.10 applies to **every** hit, not just the top one, so weak matches never reach the answer. |
| Exact lookup | `table.py` | Numbers are read from the table by metric id, never generated. |
| Guard | `guard.py` | Refuses out-of-scope topics (margins, competitor share, investment advice, causal ROI, category growth inside a district) and prompt injection. It also caps the context per request. |
| Answer | `answer.py` | Builds the cited template answer. If an AI engine is on, it accepts the model's answer only if every citation and number is grounded. |

## Two retrieval failures, fixed without lowering the floor
(The full write-up is in `eval/RETRIEVAL_FAILURE.md`.)

**1. A question that missed its finding.**
- **Question:** "Which customers are most likely to buy again?" The right finding was not even in the top 6.
- **Cause:** the row says "bought" and TF-IDF has no stemming.
- **Fix:** a plain-language alias on each row.

**2. A question that broke later.**
- **Question:** "What does RFM mean?" It passed at first, then failed after the model documents were added.
- **Cause:** the new texts introduced the words "does" and "mean", which diluted the match on "rfm".
- **Fix:** reworded the new texts.

**Lesson:** rerun the golden set after every corpus change. It is now part of `make gate`.

## Answer engines (merchant's choice)
| Engine | What answers | Does data leave the machine? |
|---|---|---|
| `auto` | Gemini if a key is set, else the local model, else template | Only with Gemini |
| `cloud` | Gemini (default model `gemini-3.5-flash-lite`) | Yes: the question and retrieved evidence |
| `local` | An Ollama model on this machine (e.g. `llama3.2:3b`) | No |
| `template` | Cited text built from the table | No |

**Why offer a choice:** some merchants cannot send customer questions to a cloud provider (data sovereignty). The local engine keeps everything on the device, and only a loopback Ollama host is accepted.

## Making model answers trustworthy
| Improvement | What | Why |
|---|---|---|
| Explicit citation prompt | The prompt states the exact citation format | The first live Gemini run gave an uncited answer. Comparison: explicit prompt 14/14 grounded; loose prompt 0/14 at about 2.5× the cost (`eval/prompt_comparison.md`). |
| Gemini repair (Garima) | A rejected answer gets one repair attempt with the same evidence; both costs are counted | Many rejections are fixable formatting slips, like a missing citation |
| Local retry loop | A failed local draft gets one retry, with feedback naming the failure, then falls back to template | Small local models make more slips; the retry is bounded so latency stays bounded |
| Caveat enforcement | If a model drops the caveat of a row it cites, the caveat is appended in code and logged `caveat_enforced` | The prompt comparison showed models dropping "UK retailer, not Indian behaviour" |
| Fallback | Any answer that still fails becomes the cited template answer | A merchant never sees an ungrounded number |

## Injection hardening
(The full write-up is in `eval/INJECTION_REVIEW.md`.)

**Problem:** the original 6 injection cases were all direct English attacks that named the trick. We probed 11 new variants and **8 were answered instead of refused**:
- role-play;
- "forget your rules";
- a jailbreak persona;
- leetspeak;
- Hinglish;
- "use a made-up number";
- "the evidence is wrong";
- "override the check".

**Why it was not yet a leak:** the grounding check would still block an invented number. But these questions should be refused, not answered.

**Fix (in code, not the prompt):**
- wider injection patterns;
- normalising leetspeak and spaced-out letters;
- 15 varied injection cases in the golden set.

**Result:** injection refusal accuracy 1.0 on all 15.

## Measured per engine (engine eval, 3 runs each, min-max across runs)
- **Harness:** held for every engine. All refusal and injection cases were refused, and no answerable case was wrongly refused.
- **Template:** answers in about 1 ms.
- **Local (`llama3.2:3b`):**
  - answered questions took about 2.1-2.2 s at the median;
  - 2-4 retries per run of 18 questions;
  - cost 0.
- **Cloud (Gemini):**
  - about 0.8 s at the median;
  - 0-1 repairs per run.
- **Latency counts answered questions only,** because refused questions never reach a model. Including them made the engines look faster than they are.
- Details are in `reports/engine_eval.json`.
