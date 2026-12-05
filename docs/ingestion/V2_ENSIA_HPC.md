# V2 execution on ENSIA HPC

Use the [Phase 4B runbook](V2_PHASE_4B_ENSIA.md) for current authorization fields, storage estimates, offline environment reuse and the approved batch commands. The profile details below provide implementation context.

## Reported session and starting settings

| Resource | Current ENSIA session | V2 setting |
| --- | --- | --- |
| CPU | 4.8 cores of cgroup quota | 3 concurrent page workers, one compute thread each. The coordinator and system have CPU headroom. |
| RAM | 19.2 GiB cgroup limit | 3,072 MiB address-space limit per page worker. Three workers reserve 9 GiB under a 12 GiB profile budget. |
| OCR | CPU inside page workers | Up to 3 simultaneous OCR jobs. Use 2 page workers if sustained pressure warrants it. |
| GPU | NVIDIA H100 NVL MIG 3g.47gb with 46.38 GiB visible VRAM | Initial embedding batch 128, CUDA with batch halving on GPU OOM. |
| Runtime | PyTorch 2.5.1+cu124, CUDA 12.4, NVIDIA driver 580.82.07 | Keep the V1 Python and model setup. |
| Storage | 20.29 GiB available after setup | Separate V2 input, model setup, checkpoints and result paths on persistent storage. |

The existing extractor uses `ocr_workers` as a **thread count per page worker** for Tesseract, Docling and Paddle. The [V2 profile](../../ingestion/extraction/profile_hpc_v2.json) sets it to `1`. The page pool supplies the three concurrent jobs, so extract and OCR share the same workers. The runtime checks the process’s cgroup v1/v2 CPU and memory limits and readable parent limits, CPU affinity, and current RAM headroom. It requires the worker reservations plus 2 GiB free in the limiting cgroup. The preflight reports available space on the repository volume. Compare the live figure and any separate input or result mounts against the batch estimates, including inputs, checkpoints and return packaging. With the installed setup reused, the largest planned batch requires 7.217 GiB before upload.

## Runtime checks

The Phase 4B notebook probes the installed OCR and embedding environments, requests CUDA preflight, and verifies the pinned cached tokenizer and weights. The returned Phase 4A evidence confirms live CPU/CUDA numerical parity and checkpoint recovery. For real inputs, execute the approved page-scoped quality smoke before the corpus batches. Both worker settings use the same one-thread worker and can reuse matching extraction checkpoints. [Live validation report](V2_PHASE_4A_ENSIA_VALIDATION.md)

Chunking uses `section_aware`, 300/380/450 tokens with zero overlap, and source page and span checks. Embeddings use local `intfloat/multilingual-e5-small` at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, with 384 dimensions, cosine similarity and the existing `e5_passage_v1` representation.

## Optional CUDA batch tuning

Use the initial run or approved V2 smoke data to judge whether tuning is worthwhile. If GPU embedding time is material and enough approved representative inputs are available for several full batches, compare batch sizes 128, 192 and 256 on the same V2 chunk JSONL. Use the native `embed` command with the same pinned model and tokenizer cache, `--device cuda`, `--no-cpu-fallback`, `--local-files-only` and `--no-resume`. Write each measurement to an isolated V2 benchmark output. Compare inference chunks per second, peak allocated GPU memory, minimum effective batch size and OOM backoff in `embedding_summary.json`. Require zero backoff, stable headroom and vectors numerically consistent with batch 128 before adopting a larger batch. Keep the production run at 128 if the sample is too small or throughput gains are marginal. A new production batch size has its own output and checkpoint directory.

## Phase 4A notebooks and transfer packaging

The [Phase 4A runbook](V2_PHASE_4A_ENSIA.md) covers synthetic rehearsal and package rebuild. Use the [Phase 4B runbook](V2_PHASE_4B_ENSIA.md) for real-source packaging, smoke, corpus batches and artifact return.
