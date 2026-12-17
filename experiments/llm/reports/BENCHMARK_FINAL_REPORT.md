# Task 4 benchmark final report

17 December 2026 · ENSIA HPC · Review round codex-01

**Frozen for the exploratory comparison.** Direct Codex semantic review covered all 66 cases, starting with the 44 previously flagged cases. There are 66 AI-reviewed decisions, zero human or medical expert approvals, and no remaining material uncertainties identified in the source-grounded questions. No adjudication is pending.

| Split | French | Arabic | English | Cross-language subset |
|---|---:|---:|---:|---:|
| Test | 15 answerable + 5 insufficient | 15 + 5 | 15 + 5 | 18 |
| Pilot | 1 + 1 | 1 + 1 | 1 + 1 | 3 |

## Review and corrections

Following confirmation of review scope, Codex read each proposed question, its original E1 and the indicated reference segments. Earlier proposals were retained where supported. Corrections addressed unreported quantities, denominator and unit errors, conditional versus absolute restrictions, negation, geographic false matches, unrelated distractors and unreadable OCR. All 18 insufficient cases were checked for direct and indirect answers and have a documented reason for abstention.

Eleven slots received newly selected R1 passages. Two other slots exchanged passages to preserve a genuine geographic question and a defensible absence case. All revised evidence was read directly. Category, source language, question language, split and answerability were preserved per slot. No additional model was run for this review.

## Validation and integrity

- The R1 checksum matched. All 66 evidence objects matched their original R1 records, including source, revision, chunk, page, section and span metadata.
- All questions, chunks and evidence strings are distinct. All 84 reference facts have valid support locators. The 48 answerable cases expect E1. The remaining 18 have no reference facts or expected citations. All nine numeric cases retain quantities and units. No unsupported numeric digits were detected in fact-to-source checks.
- All 17 synthetic tests passed. All 198 template renderings fit 4,096 tokens. Maximum lengths were 1,963 for Qwen, 2,217 for Ministral and 1,049 for Gemma.
- The sealed benchmark was reopened and all review digests and original draft hashes matched the private audit record.

Private root is `~/MedQuery-private/task4/`. Use `frozen.json` and `seal.json`. Prior drafts, source mapping, decisions and replacement history remain under `assistance/codex/` and the earlier private assistance directories.

Frozen SHA-256

```
56304fb6e4f166cf21c9d77e6b7bad3907bf08dc0ba0cb1e216a7fd432bd52da
```

## Limitations and blockers

No benchmark blocker remains under the [revised acceptance protocol](EXPERIMENT_PROTOCOL.md). This is a single-passage comprehension benchmark. It cannot establish current clinical validity, medical safety, retrieval performance or multi-document synthesis. Source noise, small subgroups and possible shared annotator–grader bias limit interpretation. AI review does not confer expert validation. Future response processing retains separate privacy and adjudication controls.

No candidate checkpoint was downloaded and no pilot or full evaluation was launched.
