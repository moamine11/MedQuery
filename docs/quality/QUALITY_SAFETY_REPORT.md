# Quality and safety report (Sara, Tasks 7-8) - interim

Status: **research prototype, not clinically validated.** All figures below are aggregate. No passage text, question
or label is reproduced here. Generated 2026-12-21 on branch `nlp/quality-safety` (uncommitted).

## 1. Query processing (v0.5.0)
Defects found by inspection, not only by the metrics (each now has a regression test):
negation dropped or moved to the end of rewrites; Arabic cross-language variants that lost both the negation and
the dose; drug names altered by spelling repair (`aspirin` -> `aspirine`); the `l` of `l'amoxicilline` protected as a
unit; Arabic negation `لا` matched inside `الاسبرين`; unresolved follow-ups not flagged; resolved follow-ups losing
their own negation.

| Metric (120 draft rows) | 0.4.0 | 0.5.0 |
|---|---:|---:|
| Language accuracy | 83.3% | 88.3% |
| Intent accuracy / macro-F1 | 63.3% / 60.0% | 85.8% / 75.6% |
| Entity precision / recall | 90.1% / 68.9% | 91.1% / 77.3% |
| Protected-term and negation preservation | 65.0% | 97.5% |
| Follow-up resolution | 25.0% | 85.0% |

**Caveat:** the module was tuned while looking at these 120 draft rows, so they overstate performance, and their labels
are unreviewed drafts (several "mixed" language labels are doubtful). Independent check on 75 benchmark questions not used
for tuning: language 92%; 92 of 92 rewritten variants kept every number and negation; an unresolved follow-up was flagged.

## 2. Citation and evidence verification, safety, abstention
`verification.verify_response` (deterministic, offline). 23 synthetic tests cover: supported answer; reversed
contraindication (EN/FR); wrong number or unit; valid identifier with an unsupported claim; unresolved or ineligible
citation; page mismatch; insufficient evidence; model abstention (EN/FR/AR); unsupported dose; jurisdiction mismatch;
conflicting editions; missing population qualifier; ambiguous patient context; Arabic claims; cross-language answers;
malformed input.

Mechanical check on real passages (39 passages, aggregate only): extractive answers never rejected (39/39 supported);
every number change caught (8/8); every unrelated citation caught (39/39). This is an easy case and a small sample.
It says the mechanics work, not that real model outputs will be judged well.

Known limits: lexical entailment (paraphrase can be under-credited); cross-language claims cannot be entailed and are
capped at `qualified`; polarity is clause-level but heuristic; conflict detection needs overlapping topics and differing
numbers or polarity; no clinical reasoning.

## 3. Benchmark
See `BENCHMARK_STATUS.md` (counts) and `SPLIT_CONTRACT.md`. 75 cases: 64 evidence-based, 8 knowledge-generated (unverified,
never final), 3 synthetic. **Validation earned: 75/75 `ai_drafted`; 0 are eligible for the final score.** The high-risk
cases and the whole final split need human or clinician review (`evaluation.review export` prepares the sheets).

## 4. Scoring
See `SCORING_RUBRIC.md`. Demonstration on an extractive baseline (not a model): raw vs gated shows the safety layer changing
jurisdiction-case safety from 0 to 2 while correctness falls because abstentions replace answers. No critical errors.

## 5. Release conditions (from the work plan) - status
- Compare on held-out data: **not yet** (no model outputs, final set unreviewed).
- Document unresolved limitations: done above, to be extended.
- Verify no held-content leakage: tool exists (`evaluation.splits check-leakage`); needs Amine's training group list.
- Retain only authorized artifacts: case text, excerpts and review sheets stay in git-ignored `data/benchmark/private/`.
- Academic research prototype, not a clinically validated service.
