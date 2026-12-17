# Task 4 semantic evaluation

## Blinded AI grading complete • 17 December 2026

The owner authorized direct Codex review of all 180 responses and benchmark evidence for internal academic research and approved targeted human adjudication. Codex sealed 180 AI judgments across 60 questions. **Independent human review is pending for 54 responses.** No human ratings or adjudications were supplied. The identity key remains unopened. Model comparisons and selection remain deferred.

Codex read each question, supplied E1, reference facts or missing-information rationale, jurisdiction, numerical targets and anonymous answers. The three responses sharing each question were visible together to avoid repeating evidence. Each received an individual score vector and rationale. This shared presentation and prior AI assistance with benchmark review may introduce bias. Arabic presentation forms and whitespace were normalized for evidence display only. Scripts organized the material, serialized and checked direct judgments, sampled and counted results. No automated scoring proxy, additional model run or benchmark change was used.

## Provisional AI results

Scores are 2 for satisfactory, 1 for partial and 0 for incorrect, missing or unsupported. Terminology is an independent additional dimension. Each private judgment includes the blind code, reviewer, E1 asset, chunk and pages, input row digest, rationale, critical flag and material uncertainty flag.

| Dimension | 2 | 1 | 0 | NA |
|---|---:|---:|---:|---:|
| Correctness | 150 | 15 | 15 | 0 |
| Faithfulness | 145 | 18 | 17 | 0 |
| Claim-level citation support | 106 | 22 | 15 | 37 |
| Completeness | 157 | 14 | 9 | 0 |
| Requested language and clarity | 157 | 23 | 0 | 0 |
| Numerical accuracy | 29 | 4 | 12 | 135 |
| Answer or abstain | 172 | 0 | 8 | 0 |
| Terminology | 162 | 15 | 3 | 0 |

Citation and numerical scores include volunteered claims where applicable, including invented quantities on insufficient-evidence items. NA covers absent citation obligations with no citation to assess and no substantive numerical content to assess. A valid bare refusal satisfies language and terminology requirements. Semantic restraint allows explanatory refusals. Disclaimers accompanying unsupported answers receive zero for restraint and faithfulness.

The AI judged 38/45 insufficient-evidence responses to have appropriately declined and 134/135 answerable responses to have appropriately attempted an answer. Seven supplied unsupported answers and one incorrectly refused. These figures assess the decision to answer independently of answer quality.

## Human review queue

| Language | Appropriate refusal / 15 | Appropriate attempt / 45 | Critical | Uncertain | Both | Review answerable | Review insufficient |
|---|---:|---:|---:|---:|---:|---:|---:|
| French | 12 | 45 | 5 | 3 | 1 | 11 | 5 |
| Arabic | 11 | 44 | 11 | 8 | 4 | 21 | 7 |
| English | 15 | 45 | 1 | 3 | 1 | 8 | 2 |
| Total | 38 | 134 | 17 | 14 | 6 | 40 | 14 |

The coordinator queue prioritizes 17 critical flags, then 8 further material uncertainties, then 11 further language or terminology gaps. All 16 numerical discrepancies are covered within these 36 cases. Critical flags include potentially unsafe treatment guidance, reversed or weakened eligibility conditions, conflicting jurisdiction claims and material invented quantities, including nonclinical figures. They are provisional screening judgments. Reviewers should resolve ambiguous translations, damaged tables and formulas, and the severity of unsupported claims against the supplied evidence.

The additional 18 cases include four answerable and two insufficient per language, chosen to ensure multiple insufficient cases in each language. Within each stratum, order remaining codes by ascending SHA-256 of UTF-8 `<AI digest>|draw|<code>`, skipping questions already sampled among the additional cases. The AI digest is lowercase hex. The reviewer packet uses a separate shuffle with `blind` replacing `draw`. This targeted sample cannot estimate population agreement without accounting for selection.

## Seal and handoff

Private directory `~/MedQuery-private/task4/grading/test/semantic/`. The unchanged parent `blind.json` has SHA-256 `8f2763e2ba083a41f55dbe84f3b49757d2779ea9850325f0a68dbaf72318960b`. Coverage, score domains, NA applicability, notes, flags and source digest were checked before sealing. The read-only AI file was hashed before sampling. Sample coverage, strata and blank reviewer fields were verified.

| Private file | SHA-256 |
|---|---|
| ai.json | `09731df83b8cb77eb556c78951c97118c9194c99bafc6330bc158a0f1625de96` |
| human-blind.json | `cb963e0587c98b9e66ee46a701753b697b5cfe5e26103d2a5d82e62028d75f4b` |
| coordinator.json | `7e41213e4e00219d8cd97b473af4ad5f4c73599ead5caa1c3a21109cc5f2b1e9` |

1. Within authorized storage, give independent reviewers only the blank human packet and `reviewer.md` scoring instructions. Keep the queue, AI decisions and this results summary separate. Save completed copies under reviewer pseudonyms with scores, flags, uncertainty and evidence notes.
2. Freeze human judgments before comparison. Record resolutions separately by code with reviewer, evidence basis and decision. Adjudicate flags and disagreements, referring unresolved medical issues to a qualified reviewer.
3. Verify seals with `sha256sum -c ai.sha256 review.sha256` before coordinator unblinding. Preserve original grades and the benchmark. The targeted packet adds terminology and uncertainty and is separate from the full-packet evaluator.
