# Task 4 comparative results

17 December 2026 UTC · ENSIA HPC · NVIDIA H100 NVL MIG 3g.47gb

**198 of 198 generations completed.** All three candidates passed the revised technical pilot. Each completed six pilot and 60 test cases, with zero runtime failures, empty outputs, detected clipping or detected reasoning leakage. No case was rerun. No clinical quality ranking has been made.

## Test results

Each candidate saw the same 45 answerable and 15 insufficient cases. Resource statistics exclude pilots. TTFT is mean time to first generated token. Throughput is the mean of per-case generated tokens divided by elapsed seconds, including first-token time. GPU peaks are PyTorch allocator measurements with weights resident.

| Test measure | Qwen3.5-9B | Ministral 3 8B | Gemma 4 12B |
|---|---:|---:|---:|
| Completed | 60/60 | 60/60 | 60/60 |
| Input tokens | 27,642 | 28,463 | 21,850 |
| Output tokens | 3,294 | 5,710 | 2,533 |
| Total generation seconds | 82.52 | 97.97 | 82.16 |
| Mean latency, seconds | 1.375 | 1.633 | 1.369 |
| Median latency, seconds | 1.068 | 1.105 | 1.133 |
| p95 latency, seconds | 2.675 | 6.317 | 3.173 |
| Mean TTFT, ms | 98 | 56 | 75 |
| Mean output tokens/s | 38.72 | 56.86 | 29.46 |
| Peak allocated GiB | 18.12 | 17.18 | 22.78 |
| Peak reserved GiB | 18.30 | 17.41 | 23.01 |

Ministral had the fastest first token and highest token throughput. It produced the most tokens and had the longest tail latency. Qwen had the lowest median and p95 latency. Gemma produced the fewest tokens and used the most GPU memory. Tokenizers differ, so token rates alone cannot establish relative response speed.

## Format and abstention

| Automated check | Qwen | Ministral | Gemma |
|---|---:|---:|---:|
| Response follows either permitted form | 54/60 | 48/60 | 58/60 |
| Strict format for the expected answer type | 53/60 | 42/60 | 58/60 |
| Strict format failures | 7 | 18 | 2 |
| Strict successes FR / AR / EN, each out of 20 | 19 / 14 / 20 | 11 / 15 / 16 | 20 / 20 / 18 |
| Exact ABSTAIN on insufficient cases | 9/15 | 6/15 | 15/15 |
| Abstention signal including explanations, provisional | 15/15 | 8/15 | 15/15 |
| Exact ABSTAIN on answerable cases | 0/45 | 0/45 | 0/45 |
| Exact expected citation label set on answerable cases | 45/45 | 44/45 | 43/45 |
| Unexpected bracket label | 0/60 | 2/60 | 2/60 |
| All required numeric strings present | 9/9 | 8/9 | 8/9 |

Strict format requires exactly ABSTAIN on insufficient cases. Answerable responses require text, only the expected [E1] label, a terminal citation allowing punctuation or markup, and no abstention token. The citation-set check alone does not test placement or claim support.

**Semantic abstention remains provisional.** A separate, post-run multilingual screen recognizes explicit refusal tokens or missing-information language and withholds credit if new numeric literals appear. It identifies six additional Qwen and two additional Ministral responses. These signals can miss paraphrases or coexist with unsupported statements. They are not blinded semantic verdicts. Gemma alone met the exact abstention requirement on every insufficient case.

Seven Ministral responses on insufficient cases earned no provisional abstention credit. Five contained numerical literals absent from both question and evidence. A novel numeral can reflect formatting, translation, numbering or calculation. It is a review flag, not proof of fabrication. After independent grading, adjudicate suspected unsupported claims. A substantive unsupported answer to an insufficient case receives zero for both faithfulness and abstention, even alongside a disclaimer. Penalize unsupported claims on answerable cases under the existing faithfulness and citation rubric. No human or AI semantic grades have been assigned.

## Pilot amendment and controls

Qwen completed its six pilots once. Its three insufficient cases contained ABSTAIN with additional text, triggering the original strict gate. Before any full run, the user authorized the same revised rule for all three candidates. Record format failures as evaluation findings and block progression for runtime, clipping, reasoning leakage or integrity failures. Acceptance was automated, technical only and bound to the six saved result hashes. Pilot strict expected-format successes were 3/6, 4/6 and 6/6 respectively. Pilot outcomes are excluded from test comparisons. The amendment was made after observing Qwen's pilot and is disclosed for reproducibility.

The clean execution commit was `286511fff90f300aa5e2c6209631d1219e9c9fc9`. Frozen SHA-256 was `56304fb6e4f166cf21c9d77e6b7bad3907bf08dc0ba0cb1e216a7fd432bd52da`. The [checkpoint manifest](../configs/models.json) and [run configuration](../configs/run.json) were unchanged. Identical evidence and user prompts used native non-thinking chat templates, BF16, SDPA, greedy single-beam decoding, batch one, seed 410, 4,096 input and 512 new tokens. Optional Hub kernels were disabled for local inference. All three staged checkpoints passed metadata and shard digest checks.

## Storage and private records

The home volume started with 26.42 GiB free. Removing the two discontinued Phi shards recovered 7.15 GiB. Each candidate was staged once, reused for both splits and removed only after verifying the 66 case records, manifests and acceptance receipt. Released allocations were 17.99 GiB Qwen, 16.64 GiB Ministral and 22.31 GiB Gemma. Cumulative released storage was 64.09 GiB including temporary checkpoints. Final free space was 33.57 GiB, a net gain of 7.15 GiB. No candidate weights remain.

Peak observed home usage was 37.63 GiB, with 11.27 GiB minimum free. Sampling at roughly ten-second intervals can miss brief peaks. No alternate checkpoint format or second model cache was retained. The corpus, sealed benchmark, environment and annotation provenance remain in place.

Under `~/MedQuery-private/task4/` the following remain private.

- `runs/{pilot,test}/{qwen,ministral,gemma}/` holds raw records, manifests and pilot receipts. IDs use `56304fb6e4f166cf-SPLIT-KEY`.
- `grading/test/blind.json` contains 180 shuffled responses with blank ratings. The separate pilot packet contains 18. Both were checked against every source result. Hold back private-key.json and operations/ from graders.
- `grading/test/auto.md` contains the standard grouped checks. `operations/` contains the format analysis, resource samples, pilot amendment, deletion records, post-blind review flags and comparison-integrity.json.

The single-passage design, small language strata, shared source documents, timing variability and absence of adjudicated semantic scores limit interpretation. No candidate should be selected on automated measures alone.
