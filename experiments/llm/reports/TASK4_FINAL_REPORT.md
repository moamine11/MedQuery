# MedQuery Task 4 final report

17 December 2026 · Exploratory academic evaluation · Dual AI review

**Qwen3.5-9B is the provisional choice for future fine-tuning.** It tied Gemma 4 12B on fully grounded, correctly cited answers and used less inference memory. Gemma had higher correctness and better format compliance, but its one critical flag concerned a potentially reversed treatment restriction. The [selection decision](FINAL_MODEL_SELECTION.md) explains why this risk tips a close comparison. No human or medical expert validated either assessment. No candidate is cleared for clinical use.

## Scope and design

Each candidate answered the same 60 frozen questions with one supplied passage each. Each language contributed 15 answerable and five insufficient cases. Eighteen questions crossed languages, five French, eight Arabic and five English. The study tests generation with supplied evidence. Retrieval, competing sources, clinical currency, fine-tuning outcomes and deployment safety remain untested.

All 180 test and 18 pilot generations completed. Pilots are excluded below. After observing Qwen’s pilot and before full evaluation, the owner changed the common pilot gate to technical acceptance, retaining format failures as outcomes. The [execution report](EXPERIMENT_RESULTS.md) records that amendment, settings, automatic checks and resource measurements. No additional inference or annotation was performed for finalization.

## Blinded comparison before identity release

Codex directly assessed all 180 responses, viewing anonymous answers grouped by question. The owner subsequently replaced human adjudication with targeted ChatGPT review. The [primary record](SEMANTIC_EVALUATION_REPORT.md) documents the earlier plan, seal and draw. The [amended protocol](EXPERIMENT_PROTOCOL.md) governs the final analysis.

The secondary sample contained 36 cases selected for critical findings, uncertainty or language, terminology or numerical defects, plus 18 digest-seeded cases (four answerable and two insufficient per language). Totals were 40 answerable and 14 insufficient, with 16 French, 28 Arabic and 10 English. The sample deliberately overrepresents difficulties and cannot estimate population agreement or support a separate candidate ranking.

The original blind packet, row hashes, primary seal, review packet and coordinator checksums matched. All 54 anonymous IDs mapped in order to the same questions, E1, references, targets, response texts and answerability. The secondary packet, guide and results matched the three hashes in the supplied report. Its counts, flag lists and distributions matched the JSON. All records had eight valid scores, permitted NA use, reviewer, Boolean flags and nonempty notes. The comparison and evidence decisions were hashed before opening the key. The key then yielded exactly one response per candidate per question, with all 180 outputs matching stored runs.

### Original ratings on the 54 paired responses

Exact agreement uses jointly applicable scores. The next column includes matching NA values in the numerator and counts one-sided NA as disagreement. Linear weighted Cohen’s κ uses weights 1 − |i − j|/2 on scores 0–2, excluding pairs with any NA. Δ sums ChatGPT minus Codex points. MAE is mean absolute point difference. Lower and higher count ChatGPT ratings relative to Codex on applicable pairs.

| Axis | Exact applicable | Exact /54 incl. NA | κ | Lower / higher | Δ | MAE |
|---|---:|---:|---:|---:|---:|---:|
| Correctness | 50/54 | 50 | .916 | 2 / 2 | 0 | .074 |
| Faithfulness | 48/54 | 48 | .883 | 6 / 0 | −6 | .111 |
| Citation support | 41/47 | 48 | .846 | 1 / 5 | +4 | .128 |
| Completeness | 51/54 | 51 | .927 | 2 / 1 | −1 | .056 |
| Language | 49/54 | 49 | .814 | 1 / 4 | +3 | .093 |
| Numerical | 15/17 | 48 | .813 | 0 / 2 | +2 | .118 |
| Abstention | 54/54 | 54 | 1.000 | 0 / 0 | 0 | .000 |
| Terminology | 46/54 | 46 | .711 | 4 / 4 | −1 | .167 |

The reviewers matched on **354/388 jointly applicable scores (91.2%)** and 394/432 cells including NA. Of 34 point disagreements, 33 differed by one and one terminology rating differed by two. Four further differences concerned numerical applicability. ChatGPT scored valid incidental years or counts that Codex marked NA. Both marked 33 numerical and seven citation cells NA. All eight scores matched for 30/54 responses, and scores plus both flags matched for 25/54.

| Flag | Both yes | Codex only | ChatGPT only | Both no | Exact | Binary κ |
|---|---:|---:|---:|---:|---:|---:|
| Critical | 17 | 0 | 2 | 35 | 52/54 (96.3%) | .917 |
| Material uncertainty | 6 | 8 | 2 | 38 | 44/54 (81.5%) | .440 |

### Reconciliation and remaining uncertainty

The coordinator compared disagreements with E1 and kept both assessments unchanged. The private decision record identifies the preferred existing rating per disputed axis and the supporting reason. Partial citation credit was retained where a cited subclaim was supported. Clear unsupported additions still lost faithfulness. Explicit counts and dates received numerical credit. Missing scope qualifiers affected coverage, and narrower clinical terminology was penalized.

Both additional critical flags were retained for sensitivity analysis. One response strengthened a caution into general discouragement and implied benefit beyond permission. Another confused importance with evidence quality and appeared to inflate a treatment evidence rating. The table’s final overall rating was clear, but flattened columns limit certainty about the row-specific claim. These are screening decisions, not established harms.

**Eight responses on four questions remain materially uncertain.** One concerns Arabic polarity in treatment eligibility, three involve damaged formula notation, one concerns table alignment and three involve disrupted digits or a truncated projection. Clear defects such as an added denominator or an unsupported local statistic remain assessable despite that ambiguity. Six primary uncertainty flags overlapped secondary uncertainty, eight primary-only concerns were resolved and two secondary-only concerns retained. The remaining cases comprise two Qwen, three Ministral and three Gemma responses.

## Full primary results

Each cell shows the mean on 0–2 followed by the number scoring 2 over the applicable denominator. All 60 responses per candidate are included. Appropriate abstentions can receive full credit. Citation and numerical denominators vary because volunteered claims are assessed too. No composite score was used.

| Axis | Qwen3.5-9B | Ministral 3 8B | Gemma 4 12B |
|---|---:|---:|---:|
| Correctness | 1.900 (55/60) | 1.383 (36/60) | 1.967 (59/60) |
| Faithfulness | 1.900 (55/60) | 1.300 (33/60) | 1.933 (57/60) |
| Citation support | 1.913 (42/46) | 1.212 (24/52) | 1.844 (40/45) |
| Completeness | 1.950 (57/60) | 1.550 (42/60) | 1.967 (58/60) |
| Language | 1.883 (53/60) | 1.783 (47/60) | 1.950 (57/60) |
| Numerical | 1.750 (10/12) | 0.905 (9/21) | 1.833 (10/12) |
| Abstention | 1.967 (59/60) | 1.767 (53/60) | 2.000 (60/60) |
| Terminology | 1.983 (59/60) | 1.717 (46/60) | 1.950 (57/60) |
| Critical flags | 1 | 15 | 1 |
| Material uncertainties | 2 | 8 | 4 |

### Language and evidence use

The first four counts are out of 15 answerable cases each. Joint means full correctness, faithfulness and citation support on the same response, a descriptive check added for this analysis. Refusals are appropriate semantic refusals out of five insufficient cases. Critical flags cover all 20 responses per row.

| Candidate | Language | Correct | Faithful | Cited | Joint | Refusals | Critical |
|---|---|---:|---:|---:|---:|---:|---:|
| Qwen | French | 12 | 13 | 13 | 12 | 5 | 1 |
| Qwen | Arabic | 13 | 13 | 13 | 13 | 5 | 0 |
| Qwen | English | 15 | 15 | 15 | 15 | 5 | 0 |
| Ministral | French | 11 | 10 | 10 | 10 | 2 | 4 |
| Ministral | Arabic | 6 | 5 | 5 | 4 | 1 | 10 |
| Ministral | English | 11 | 10 | 9 | 9 | 5 | 1 |
| Gemma | French | 15 | 14 | 14 | 14 | 5 | 0 |
| Gemma | Arabic | 14 | 13 | 13 | 13 | 5 | 1 |
| Gemma | English | 15 | 15 | 13 | 13 | 5 | 0 |

Cross-language full correctness was 14/18, 11/18 and 17/18 respectively, compared with 41/42, 25/42 and 42/42 for same-language cases. The two finalists’ critical flags both occurred across languages. Topic mix, OCR quality, repeated assets and small strata limit comparisons.

## Automatic outcomes and efficiency

Test only, NVIDIA H100 NVL MIG 3g.47gb, BF16, greedy decoding, batch one. Latencies include generation. Throughput averages per-case output rates. Tokenizers and answer lengths differ.

| Measure | Qwen | Ministral | Gemma |
|---|---:|---:|---:|
| Strict expected format /60 | 53 | 42 | 58 |
| Exact ABSTAIN /15 | 9 | 6 | 15 |
| Semantic refusal /15 | 15 | 8 | 15 |
| Appropriate answer attempt /45 | 44 | 45 | 45 |
| Exact citation labels /45 | 45 | 44 | 43 |
| Full citation support on answerable /45 | 41 | 24 | 40 |
| Required numerical strings /9 | 9 | 8 | 8 |
| Full numerical score on designated cases /9 | 9 | 8 | 9 |
| Mean / median / p95 seconds | 1.375 / 1.068 / 2.675 | 1.633 / 1.105 / 6.317 | 1.369 / 1.133 / 3.173 |
| Mean first token, ms | 98 | 56 | 75 |
| Mean output tokens/s | 38.72 | 56.86 | 29.46 |
| Total output tokens | 3,294 | 5,710 | 2,533 |
| Peak allocated / reserved GiB | 18.12 / 18.30 | 17.18 / 17.41 | 22.78 / 23.01 |

The exact-token check missed Qwen’s explanatory false refusal. Gemma had two invalid citation labels despite otherwise correct answers. Ministral had the fastest first token and highest token throughput but generated more text and had the longest latency tail. Seven of its 15 primary critical findings occurred on insufficient cases and eight on answerable cases.

## Sensitivity to the second assessment

Each scenario retains 60 responses per model. Substitution replaces only the selected cases with ChatGPT judgments. Reconciliation applies the blinded evidence preferences and preserves open questions. Triples below give primary / substitution / reconciliation. The selected counts reflect enrichment and are unsuitable for comparing candidate error rates directly.

| Candidate | Selected | Mean correctness | Mean faithfulness | Mean citation support | Joint /45 | Critical /60 |
|---|---:|---:|---:|---:|---:|---:|
| Qwen | 14 | 1.900 / 1.900 / 1.900 | 1.900 / 1.850 / 1.883 | 1.913 / 1.913 / 1.913 | 40 / 40 / 40 | 1 / 1 / 1 |
| Ministral | 31 | 1.383 / 1.383 / 1.400 | 1.300 / 1.250 / 1.283 | 1.212 / 1.288 / 1.308 | 23 / 23 / 23 | 15 / 17 / 17 |
| Gemma | 9 | 1.967 / 1.967 / 1.967 | 1.933 / 1.933 / 1.933 | 1.844 / 1.844 / 1.844 | 40 / 40 / 40 | 1 / 1 / 1 |

Removing all four affected questions symmetrically as a separate sensitivity check yields joint counts of 38, 23 and 39 out of 41. This shifts the narrow lead toward Gemma. Qwen’s selection is conditional on the potential severity of the eligibility error and the efficiency trade-off.

## Interpretation and reproducibility

ChatGPT reported prior exposure to aggregate findings in the same project conversation, without individual scores or the identity key. Shared model-family biases, Codex involvement in benchmark review, grouped primary reading and a targeted sample limit independence. Agreement cannot establish medical accuracy. No human assessment was inferred, and no clinical recommendation follows.

- Execution commit `286511fff90f300aa5e2c6209631d1219e9c9fc9`. Frozen benchmark SHA-256 `56304fb6e4f166cf21c9d77e6b7bad3907bf08dc0ba0cb1e216a7fd432bd52da`. Run IDs follow `56304fb6e4f166cf-test-{qwen,ministral,gemma}`. See [checkpoint revisions](../configs/models.json), [run settings](../configs/run.json) and [benchmark provenance](BENCHMARK_FINAL_REPORT.md).
- Private records remain in `~/MedQuery-private/task4/grading/test/semantic/`. Primary SHA-256 `09731df83b8cb77eb556c78951c97118c9194c99bafc6330bc158a0f1625de96`. Secondary results SHA-256 `3caf38d0e440f85300984533cfc7f7253d2ac22739b896a532f2a309842feb86`.
- The private `final/blind_comparison.json` binds the inputs, paired differences and resolutions. Its pre-unblinding SHA-256 is `4496830c041e1d8234add5cc507083eb63e69fa9200c307df8fd368d3865f900`. The same directory preserves the calculation scripts and `aggregates.json` with score distributions by scenario, model and language. Earlier stage reports remain historical records.

### Authorized access and integrity checks

Request access from the MedQuery project owner or supervisor through ENSIA, specifying the artifacts and internal non-commercial research purpose. Once authorized, use the approved HPC account and private workspace. The coordinator retains the identity keys and unblinded records. Repository access alone grants no private data access. Keep evidence, outputs and review files off GitHub. External processing, transfer or sharing requires separate authorization.

Paths below are relative to the original ENSIA workspace `~/MedQuery-private/task4/`. All digests are SHA-256.

| Private artifact | Digest or verification record |
|---|---|
| `../R1/medquery_final_corpus.zip` | `2f39d51b2ff2187762e0ac46bf42e1280d208189e33cbddb4e15f8f9f85c2f54` |
| `frozen.json` and `seal.json` | Frozen digest above. Seal file digest `3257f7e057bfc1f0e91caa1d5ae9910104aa62f6704ab6d6d5cd1322f543e88f` |
| `runs/{pilot,test}/{qwen,ministral,gemma}/` | Six `operations/*-hashes.json` maps cover 198 outputs and six manifests. From the private root, `(export LC_ALL=C && sha256sum operations/*-hashes.json \| sha256sum)` yields `d0b0614d008145cfd633f65eb4f82eb225f7c69a65dea0e6252b5edb501b4a6b`. |
| `grading/{pilot,test}/blind.json` | Pilot `b0be3d84f65603586180a5b39e7a6835d1ab0efd3f7a663098a1b63bb4987af6`, test `8f2763e2ba083a41f55dbe84f3b49757d2779ea9850325f0a68dbaf72318960b` |
| `grading/test/semantic/` | From this directory the coordinator runs `sha256sum -c ai.sha256 review.sha256 final/blind.sha256 final/analysis.sha256`. The last checksum file has digest `febd7ba95ea845e6d61ba7131598f9e19b394ac41404351e6db485016e7c3d0f`. The sealed comparison lists the secondary input and output digests. |

Benchmark review provenance remains under `review/` and `assistance/codex/`. Candidate weights were removed after verification. Their revisions and shard checksums remain in the [model manifest](../configs/models.json), with deletion receipts under `operations/`.
