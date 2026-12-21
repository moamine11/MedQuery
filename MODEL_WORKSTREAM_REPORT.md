# MedQuery — Corpus readiness, Task 5 and model-side Task 11

**Retain base Qwen3.5-9B for research integration.** Epoch 2 achieved the lowest validation loss. The adapter improved exact abstention and shortened responses, but introduced three critical errors and reduced complete answers. The [integration guide](MODEL_INTEGRATION_GUIDE.md) describes the local component. The [handover](MODEL_HANDOVER.md) identifies required artifacts and remaining work.

## Corpus engineering

R1 remained immutable. Stage A verified the 455,210,153-byte archive, 32 member digests, all 66 protected evidence joins and the Task 4 seal. The archive SHA-256 is `2f39d51b2ff2187762e0ac46bf42e1280d208189e33cbddb4e15f8f9f85c2f54`.

| Saved inventory | Core | Temporary | Total |
|---|---:|---:|---:|
| Pages | 16,646 | 4,467 | 21,113 |
| Research passages | 15,918 | 5,298 | 21,216 |
| Passages across all decisions | 32,837 | 7,541 | 40,378 |

The [readiness audit](scripts/audit_training_readiness.py) checked positive academic eligibility, source and span reconstruction, offsets, layout, language, numerical ambiguity, duplicates and evaluation overlap. Stored and recomputed eligibility agreed across both layers. Temporary material remained outside training because of retention requirements. The initial provisional screen identified 1,112 core passages for training review. The pilot applied a separate, more conservative selection to the core research set.

[Targeted normalization](scripts/targeted_text_improvements.py) preserved source strings and recorded offset mappings for Arabic presentation forms. The derivative folded 66 normalized pages and 169 passages. Text or tags changed on 170 passages with 3,935 affected spans checked. Eight page tags changed to French and one to English. Page language warnings fell from 50 to 41. The 37 reversal and 28 font warnings remained open. No release decision changed.

[OCR integration](scripts/ocr_recovery.py) reconciled externally prepared candidates with R1 by asset hash and physical page. Of 351 defect records, 50 matched existing glyph folds, 240 proposed different OCR and 61 had no accepted replacement. Ordered numbers differed on 237 of the 240 OCR pages, including all 21 with a review pass. The pharmaceutical derivative reconciled 70 checks into 68 distinct verified strength cells across 1,043 rows. No whole row was verified. **Zero passages were added to retrieval or training.** These are reconciliation results, without a new OCR accuracy claim.

## Grounded supervision

The [pilot](scripts/task5_pilot.py) held out 4,159 passages for evaluation protection, 7,516 for other review or quality signals and 2,207 for formatting and text defects. It separated 1,764 numerical candidates for verification. The remaining 272 passages covered 57 assets and 55 families. French and English were the only source languages retained. All Arabic requests required cross-language reasoning.

The 15 pilot drafts informed cumulative batches of 50, 125 and 200. Drafts used original evidence and numbered E labels, claim-level attribution and literal ABSTAIN. Checks covered source joins, message reconstruction, review anchors, split membership, normalized questions and evidence similarity. Zero detected overlap does not exclude every translation or paraphrase.

| Dataset | Train | Validation | French | Arabic | English | Answerable | Insufficient | Multi-block | Cross-language |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Batch 3 | 158 | 42 | 80 | 80 | 40 | 160 | 40 | 126 | 116 |
| Experimental freeze | 155 | 39 | 77 | 78 | 39 | 154 | 40 | 122 | 113 |

Codex reviewed all drafts against the supplied passages and previous validation evidence. Six exclusions concerned population or work-up scope, procedural scope and undefined abbreviations. The [freeze utility](experiments/adaptation/approve.py) separates AI decisions from the 200 pending human decisions. Human approval and clinical validation are false. The freeze retained 30 training and eight validation families with no intersection. It preserved all original splits and citations and excluded all 66 Task 4 cases, including pilots. The freeze manifest SHA-256 is `7584f0cff496d12e53525b15c18aa9f7433b7a910d859e25f3690701f4d72f38`.

## Training and selection

[Task 4](experiments/llm/reports/FINAL_MODEL_SELECTION.md) selected Qwen/Qwen3.5-9B. The pinned revision is `c202236235762e1c871ad0ccb60c8ee5ba337b9a`. Actual draft tokenization measured a median of 421, p95 of 841 and maximum of 949 tokens. The [mask](experiments/adaptation/tokens.py) excludes the prompt, empty thinking wrapper and final newline. Only answer content and the closing end marker contribute to cross-entropy. Oversize examples fail without truncation.

The [configuration](experiments/adaptation/training.json) used BF16 and SDPA, LoRA rank 16, alpha 32, dropout 0.05, constant AdamW learning rate 0.0001, zero weight decay, gradient norm limit 1, seed 410, batch one, accumulation eight and 1,024 tokens. Non-reentrant activation checkpointing and selected assistant logits limited memory. Eight full-attention layers targeted Q/K/V/O and 24 linear-attention layers targeted in_proj_qkv and out_proj. Only 11,796,480 parameters across 80 projections were trainable. Loss was normalized by supervised tokens, including each final three-example group.

| Epoch | Training loss | Validation loss | Seconds | Peak allocated GiB | Peak reserved GiB |
|---|---:|---:|---:|---:|---:|
| 1 | 0.921405 | 0.802116 | 73.164 | 18.527 | 18.914 |
| **2** | **0.599097** | **0.757515** | 70.158 | 18.527 | 18.914 |
| 3 | 0.393571 | 0.833009 | 69.663 | 18.527 | 18.914 |

Run `run-ai-v1` completed 60 updates in 213.043 seconds, including validation and adapter saves. The full command took 235.600 seconds. All three adapter-only checkpoints passed hash and tensor checks. Epoch 2 won by validation loss alone. The selected weights occupy 47,210,368 bytes plus a 1,245-byte configuration. The divergence in epoch 3 favors retaining the earlier checkpoint. Validation was used for selection, so it cannot serve as an independent test.

### Resource and precision decision

The four shards occupy 19,306,310,880 bytes. The ENSIA allocation was an H100 NVL MIG 3g.47gb with 47,488 MiB assigned. Synthetic forward and backward checks passed at 421, 841 and 1,024 tokens with finite positive aggregate gradient norms. The largest reserved peak was 20,115,881,984 bytes. Offline loading required disabling uncached optional Hub kernels.

BF16 retained the Task 4 runtime and fit this allocation without changing weight representation for a low-bit backend. Quantization might reduce weight residency on smaller GPUs. Its effects on throughput, memory, language fidelity, numerical precision and restrictions were **not measured**. No quantized configuration is recommended from this study. Allow memory for runtime overhead, activations and KV cache above the measured peaks. These figures do not establish a minimum GPU size or concurrency limit.

## Paired evaluation

The comparison reused base run `56304fb6e4f166cf-test-qwen`. Both models received the same 60 frozen test questions and single E1 passages. Six pilots were excluded. Greedy single-beam generation used BF16, SDPA, batch one, seed 410, non-thinking mode and 4,096 input plus 512 new tokens. Codex scored 120 shuffled responses before opening the identity key. The human packet remained unchanged. This AI-assisted comparison is separate from the earlier Task 4 grading.

| Measure | Base | Epoch 2 | Change in percentage points |
|---|---:|---:|---:|
| Generation success | 60/60 | 60/60 | 0.0 |
| Observable format pass | 51/60 | 60/60 | +15.0 |
| Exact abstention | 9/15 | 15/15 | +40.0 |
| False literal abstention | 0/45 | 0/45 | 0.0 |
| Expected label set | 45/45 | 45/45 | 0.0 |
| Required numerical strings | 9/9 | 7/9 | −22.2 |
| Full numerical accuracy | 9/9 | 8/9 | −11.1 |
| Full correctness | 54/60 | 53/60 | −1.7 |
| Full faithfulness | 53/60 | 53/60 | 0.0 |
| Full citation support | 37/45 | 38/45 | +2.2 |
| Full completeness | 56/60 | 49/60 | −11.7 |
| Full language quality | 51/60 | 56/60 | +8.3 |
| Strict compliance | 42/60 | 43/60 | +1.7 |
| Critical errors | 1/60 | 3/60 | +3.3 |

Strict compliance requires format, full credit on all applicable axes and no critical flag. Numerical string misses were equivalent expressions. A different response omitted a sign qualifier. One mixed base refusal escaped the literal false-abstention check.

Each case score averages applicable 0–2 rubric axes and scales to percent. Cases carry equal weight. Differences use unrounded scores.

| Group | n | Base % | Epoch 2 % | Δ pp | Improved / same / worse | Strict passes, base → adapter |
|---|---:|---:|---:|---:|---:|---:|
| All | 60 | 92.13 | 93.69 | +1.56 | 15 / 34 / 11 | 42 → 43 |
| French | 20 | 92.33 | 98.33 | +6.00 | 4 / 14 / 2 | 16 → 16 |
| Arabic | 20 | 84.83 | 89.29 | +4.45 | 10 / 5 / 5 | 8 → 12 |
| English | 20 | 99.23 | 93.45 | −5.77 | 1 / 15 / 4 | 18 → 15 |
| Answerable | 45 | 91.51 | 91.59 | +0.08 | 9 / 25 / 11 | 33 → 28 |
| Insufficient | 15 | 94.00 | 100.00 | +6.00 | 6 / 9 / 0 | 9 → 15 |
| Cross-language | 18 | 85.56 | 87.63 | +2.08 | 6 / 7 / 5 | 11 → 10 |

The adapter resolved one unsupported statistic. It introduced a weakened treatment prerequisite, an incorrect clinical sign and an incorrect country classification. These flags differ in severity. The safety-first rubric and five fewer strict passes on answerable cases favor the base. The English decline warrants particular attention.

| Resource, 60 generations each | Base | Epoch 2 |
|---|---:|---:|
| Mean output tokens | 54.90 | 29.30 |
| Mean generated tokens/s | 38.72 | 30.23 |
| Median / p95 seconds | 1.07 / 2.67 | 0.87 / 2.01 |
| Peak allocated / reserved GiB | 18.12 / 18.30 | 18.16 / 18.29 |

Timing excluded loading and tokenization. Different run times, system load and output lengths preclude a controlled speed claim. The small known benchmark, source reuse and shared AI authorship and grading limit generalization. No clinical validation, statistical superiority or patient outcome is established.

## Reproduction boundaries

Use an authorized private workspace and the environment in the [guide](MODEL_INTEGRATION_GUIDE.md). Keep the original versions read-only and use an isolated private copy for any future rebuild. The repository contains implementation and aggregate results. Source documents, authored inputs, decisions and model files are separately controlled.

1. From the repository root, the historical CPU steps are `python -B -m scripts.audit_training_readiness`, `python -B -m scripts.targeted_text_improvements`, `python -B -m scripts.task5_pilot --build` and `python -B -m scripts.ocr_recovery`. Set `MEDQUERY_AUDIT` and `MEDQUERY_OVERLAY` to the corresponding directory names under `stage-a/` for a new revision. Pilot construction requires private family rules and drafts. OCR integration consumes the pinned private recovery ZIP and the pilot.
2. For the final cumulative builder, use the existing verified private Batch 2 directory. Copy [build.py](experiments/adaptation/build.py) unchanged alongside the authorized Batch 3 authored and anchor files in a fresh private directory and run it there with the repository on PYTHONPATH. Its own digest is part of the manifest. Earlier builders containing example edits and annotations remain private. Compare the resulting manifest with the pin in [approve.py](experiments/adaptation/approve.py) before use.
3. The launcher uses `MEDQUERY_PRIVATE/task5/prep-v1` for private artifacts. The read-only checks below require the saved workspace. The CPU suite uses the real tokenizer and a meta model. It runs no optimization. Paired aggregation validates the sealed grading files, original runtime Git object and saved outputs. It checks any existing metrics for equality.
4. For a separate authorized run, use `review` only for a new human booklet. The default `freeze frozen-NAME --reviewer ID` accepts explicit human decisions. The separate `freeze frozen-NAME --reviewer Codex --ai-experimental` requires the private decision file with full ID coverage, split, decision and exclusion reason. Use a fresh directory name. Verify the freeze, then use `smoke`, `train frozen-NAME run-NAME` and `compare run-NAME` in that order. Adapter-only checkpoints lack optimizer state. A restart needs a fresh run name.
5. Keep the identity key separate. For AI grading, use the untouched shuffled review packet and a separate private ratings.txt with one line per ordinal, seven rubric digits in Task 4 order, a trailing exclamation mark for critical findings and a rationale. Use a dash for inapplicable scores. Run `seal-ai run-NAME` before `paired run-NAME`. Human grading uses `grade run-NAME` and its own completed packet. Preserve the original sealed AI workspace when creating a human review copy.

```bash
export PYTHON_BIN="$MEDQUERY_PRIVATE/task4/env/bin/python"
experiments/adaptation/run.sh verify frozen-ai-v1
experiments/adaptation/run.sh cpu-check
experiments/adaptation/run.sh paired run-ai-v1
```

## Model-side Task 11

The local worker loads the pinned base once, accepts ordered eligible passages and returns C labels and a verification payload. Synthetic tests exercise its contract. The paired study did not measure the new multi-passage prompt. Douaa and Sara still own retrieval orchestration, source mapping, safety checks, API integration and shared end-to-end validation.
