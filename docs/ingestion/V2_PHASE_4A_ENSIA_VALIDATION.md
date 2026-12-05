# Phase 4A ENSIA synthetic validation

**Completed on 3 December 2026.** The live ENSIA return passed independent local verification. The original ZIP has SHA-256 `54671805d1296226ee10be5ba1612d3a8e08651d7376505c28437c65eb0c5192`. The outer checksum and all 28 listed member digests matched. [Original archive](../../data/hpc_results/medquery_ensia_synthetic_results.zip) · [Original sidecar](../../data/hpc_results/medquery_ensia_synthetic_results.zip.sha256) · [Machine-readable verification](phase4a/ensia-return-verification.json)

| Check | Verified evidence |
| --- | --- |
| Extraction | The returned PDF matched the selection digest and had three pages. Pages 1 and 3 were extracted. Page 2 had a structural table hold and supplied no chunk content. |
| French OCR | Page 3 was raster-only. The Tesseract output contained the accented marker “Marqueur synthétique”. The returned engine diagnostic recorded 96.14691925% mean confidence across 12 words. The archive retained the mean and the recognized words. |
| Chunk identity and citations | Re-running the pinned section-aware chunker on the extracted pages reproduced both chunk records and IDs. Six citation spans passed physical page, source offset, bounding box, source anchor, normalization map and flattened-span checks. |
| Vectors | Two CPU and two CUDA vectors matched the regenerated chunk identities, input SHA-256 values, token counts and citations. Each vector contained 384 finite components. L2 norms ranged from 0.9999999415708376 to 1.0000000185416078. |
| Model | `intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3`, E5 passage input, mean pooling, L2 normalization and 512-token limit. The returned tokenizer and Safetensors digests matched the pinned values. The archive carried weight identity as metadata. The local cache verifier separately checked the cached bytes. |
| Numerical parity | Minimum cosine was 0.9999999999998782 with independent summation, agreeing with the returned 0.9999999999998768 to within 1.4e-15. Maximum absolute element difference was 8.102506399154663e-08. CUDA reported no CPU fallback. |
| Recovery | The recovered pages, chunks, spans, CPU vectors and CUDA vectors matched all five SHA-256 values recorded by the recovery run. The attempt log showed two reused pages and one recomputed page. Both embedding stages reused their two cached vectors. |
| Live allocation | 4.8 CPU cores, 19.2 GiB RAM, H100 NVL MIG 3g.47gb with 46.38 GiB VRAM, and 20.29 GiB free persistent storage after setup. PyTorch 2.5.1+cu124, three extraction workers, one compute thread per worker and configured CUDA batch size 128. |

Initial extraction took **23.815970 seconds** with three page-worker attempts and zero pages reused. Recovery extraction took **5.641444 seconds** with one page recomputed. The returned embedding summaries contain **0.0453 seconds CPU** and **0.9522 seconds CUDA** of replay elapsed time. Both show zero model load and inference seconds. Cold embedding timings and peak inference VRAM were unavailable in the return. Two synthetic chunks establish functional parity on CUDA. Batch-128 throughput and peak memory on real layouts remain to be measured. The corrected runner preserves a separate summary when a new embedding run actually encodes every chunk.

## Offline loading and patch provenance

During ENSIA notebook cell 8, Transformers 4.57.3 attempted a Hub metadata call through `_patch_mistral_regex` while initializing a tokenizer from a repository ID in offline mode. The temporary workspace patch replaced that repository ID with the cached snapshot directory and updated the corresponding package-manifest entry. The preserved patch records the installed encoder’s SHA-256 change from `5b9ba36b20f25663d9c6fb5469f5f98fe30c348393d7d8ead0091a961aa45a2f` to `9deba2ec9a77115ffef0d92d642e1334dfc14e901630ee0aa2e9785c8a39bbf2`. Patch SHA-256 is `4a791d6fdb4e2b0ed8b947fdc616f3d8e711f2ba395f5c84abb776e6f1cdcfaa`. The live archive was produced after the temporary patch. [Preserved ENSIA patch](phase4a/ensia-offline-embeddings.patch)

The repository now resolves the requested revision through the installed Hub cache API in local-only mode. The ENSIA verifier uses the same resolver and checks the cached weight and tokenizer hashes. The offline encoder passes the resulting directory to both Transformers loaders. The built-in model pins require the tokenizer, config and Safetensors files and use the Safetensors weights explicitly. Embedding metadata continues to report the original model ID, revision and configuration fingerprint, so existing checkpoints can be reused. The corrected package uses the existing dependency versions. [Encoder](../../ingestion/embeddings.py) · [ENSIA model verifier](../../ingestion/ensia_setup.py)

## Regression results

The local suite passed **58 tests** using Transformers 4.57.3 and huggingface-hub 0.36.2. The offline regression loads a large-vocabulary cached fixture with Hub metadata calls, socket connections and DNS blocked. It exercises both explicit local-only and Hub-offline activation, verifies exact tokens and weights, and rejects missing files and a missing commit. The sampled-page and approval regression checks exercise the separate Phase 4B scopes. An initial broad discovery also collected 25 database integration tests which exited at their isolated-connection guard. The reported passing run excludes those tests. No database fixtures or corpus rows were written. [Regression log](phase4a/ensia-offline-regression.txt)

A local CPU comparison used transient test vectors and 16 existing, read-only V1 vectors covering four Arabic, English, French and mixed-language inputs each. Exact token IDs, token counts and input digests matched. The minimum cosine was 0.9999999999996496 and the largest absolute component difference was 1.4901161193847656e-07. [Compatibility verifier](phase4a/verify_offline_embeddings.py)

From a clean unpack of the corrected package, the pinned CPU model encoded a synthetic sentence with network access blocked. A separate local rehearsal of the sampled runner used only a generated PDF and stubbed the live CUDA preflight. The returned ZIP passed both checksum layers and contained the two authorized noncontiguous pages and six valid citation spans. Phase 4B real-source quality and live operation are pending the recorded approvals.

Reproduce the returned-archive checks from the repository root:

```bash
PYTHONPATH=. .venv/bin/python docs/ingestion/phase4a/verify_ensia_results.py \
  data/hpc_results/medquery_ensia_synthetic_results.zip
```
