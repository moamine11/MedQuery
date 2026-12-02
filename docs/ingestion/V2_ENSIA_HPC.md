# V2 execution on ENSIA HPC

## Reported session and starting settings

| Resource | Current ENSIA session | V2 setting |
| --- | --- | --- |
| CPU | 4.8 cores of cgroup quota | 3 concurrent page workers, one compute thread each. The coordinator and system have CPU headroom. |
| RAM | 19.2 GiB cgroup limit | 3,072 MiB address-space limit per page worker. Three workers reserve 9 GiB under a 12 GiB profile budget. |
| OCR | CPU inside page workers | Up to 3 simultaneous OCR jobs. Use 2 page workers if sustained pressure warrants it. |
| GPU | NVIDIA H100 NVL MIG 3g.47gb with 46.38 GiB visible VRAM | Initial embedding batch 128, CUDA with batch halving on GPU OOM. |
| Runtime | PyTorch 2.5.1+cu124, CUDA 12.4, NVIDIA driver 580.82.07 | Keep the V1 Python and model setup. |
| Storage | 29.35 GiB available | Separate V2 input, model setup, checkpoints and result paths on persistent storage. |

The existing extractor uses `ocr_workers` as a **thread count per page worker** for Tesseract, Docling and Paddle. The [V2 profile](../../ingestion/extraction/profile_hpc_v2.json) sets it to `1`. The page pool supplies the three concurrent jobs, so extract and OCR share the same workers. The runtime checks the process’s cgroup v1/v2 CPU and memory limits and readable parent limits, CPU affinity, and current RAM headroom. It requires the worker reservations plus 2 GiB free in the limiting cgroup. The preflight reports available space on the repository volume. Compare the live figure and any separate input or result mounts against the batch estimates, including inputs, model setup, checkpoints and return packaging. The largest planned batch requires approximately 17.15 GiB on the planning assumptions.

## Set up and verify

Use groups 1–2 of the V1 notebook from an isolated V2 working copy with `MEDQUERY_WORKSPACE` pointing to the V2 workspace. Include `ingestion/hpc_v2.py` and the V2 JSON profile in the code archive. Other notebook groups reference the V1 manifest, smoke documents and output paths. In the V2 repository, use the isolated `embedding-venv` for preflight and execution. The preflight reads no corpus inputs. [V1 notebook and dependency setup](PHASE_9_HPC_INSTRUCTIONS.md)

```bash
../setup/embedding-venv/bin/python -m ingestion.hpc_v2 --preflight
```

Use an approved Phase 2 ENSIA smoke sample before running a full batch. For the smoke sample, use V2-only physical page selectors, explicit isolated output directories and the V2 profile. Verify Tesseract language packs `ara`, `fra`, `eng` and `spa`, CPU/CUDA compatibility on a small approved set, and extraction summaries. The local pilot validated the V2 profile and pinned E5 CPU inference on synthetic chunks. The live ENSIA smoke and exact transfer prerequisites are in the [Phase 2 report](V2_PHASE_2.md). Check cgroup `cpu.stat` throttling, `memory.current` and `memory.events` (or v1 equivalents) plus failed/unreadable pages. If three workers increase throttling or memory failures, run the V2 command with `--workers 2`. Both counts use the same one-thread worker and can reuse matching extraction checkpoints.

## Approved V2 full run

Prepare the transfer copy and decision after confirming the assets’ scope, campus controls and artifact return permission. The [revised transfer decision](../../data/ingestion/v2/academic-revision/hpc-transfer-eligibility.json) has zero cleared assets. It records a portable selection and SHA-256 for each planned batch. When permission is documented, the runtime consumes a decision JSON with `transfer_authorized` set to `true`, `source_selection_sha256` set to the digest of the exact reviewed V2 selection carried to ENSIA, and `transfer_ready_assets` populated with the cleared `asset_key` and `sha256` pairs. Prepare a portable selection containing only cleared full PDFs and bind the decision to the exact bytes of that file. Carry both to ENSIA with the approved source subset. Keep the original Phase 1B evidence and the full revised inventory in the private local workspace. Keep a candidate held when processing the entire asset would include uncleared material. The runner checks the decision against the reviewed delta, checks the input hashes and physical page counts, and requires complete selected bundles.

From the isolated V2 repository, use its unpacked V1-style portable input tree. Keep the local authoritative metadata inventory for later import.

```bash
../setup/embedding-venv/bin/python -m ingestion.hpc_v2 \
  --selection ../input/manifests/reviewed_v2_delta.json \
  --approval ../input/manifests/ensia_transfer_decision.json \
  --raw-root ../input/raw \
  --tokenizer data/ingestion/phase5/tokenizer/tokenizer.json
```

The tokenizer location comes from V1’s setup cell in the isolated V2 repository. Its SHA-256 is checked before execution. Chunking uses `section_aware`, 300/380/450 tokens with zero overlap, and exact source page and span checks. Embeddings use local `intfloat/multilingual-e5-small` at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, with 384 dimensions, cosine similarity and the existing `e5_passage_v1` representation.

Outputs and resumable checkpoints live in `data/ingestion/v2/hpc/<approval-sha256>-batch-128/` in the isolated V2 repository. Use the same selection, decision and batch setting when resuming. If extraction fails or leaves unreadable pages, the runner stops before chunking. The verification report records page completeness, citation checks, embedding coverage and pinned-model compatibility. For return, apply the V1 archive member list and checksum scheme to the verified V2 outputs with the V2 runtime and reviewed transfer manifests. Use the isolated V2 loader only in the later local staging phase. [Implementation roadmap](V2_IMPLEMENTATION_ROADMAP.md)

## Optional CUDA batch tuning

Use the initial run or approved V2 smoke data to judge whether tuning is worthwhile. If GPU embedding time is material and enough approved representative inputs are available for several full batches, compare batch sizes 128, 192 and 256 on the same V2 chunk JSONL. Use the native `embed` command with the same pinned model and tokenizer cache, `--device cuda`, `--no-cpu-fallback`, `--local-files-only` and `--no-resume`. Write each measurement to an isolated V2 benchmark output. Compare inference chunks per second, peak allocated GPU memory, minimum effective batch size and OOM backoff in `embedding_summary.json`. Require zero backoff, stable headroom and vectors numerically consistent with batch 128 before adopting a larger batch. Keep the production run at 128 if the sample is too small or throughput gains are marginal. A new production batch size has its own output and checkpoint directory.
