# Phase 4A ENSIA execution runbook

The live synthetic validation completed on 3 December 2026. Use the Phase 4B instructions for real-source quality smoke and corpus batches. [Live validation report](V2_PHASE_4A_ENSIA_VALIDATION.md) · [Phase 4B runbook](V2_PHASE_4B_ENSIA.md)

## Upload and run the synthetic smoke test

The ZIP contains the synthetic and corpus notebooks, runtime modules, OCR adapters, dependency declarations, and the pinned V1 tokenizer. The synthetic notebook generates its only PDF. First-time setup needs access to Python package indexes and Hugging Face, and may need Conda Forge or GitHub for OCR dependencies. The workspace starts at 3 extraction workers, 1 compute thread each, and a CUDA batch size of 128. The reported allocation is 4.8 CPU cores, 19.2 GiB RAM, H100 NVL MIG 3g.47gb with about 46.38 GiB VRAM, and 20.29 GiB measured free persistent storage after setup. The notebook checks actual limits.

1. Start the ENSIA Kubeflow GPU instance and open JupyterLab. In the file browser, upload `medquery_phase4a_synthetic.zip` and `medquery_phase4a_synthetic.zip.sha256` into `/home/jovyan/`.
2. Open a JupyterLab Terminal and run:

   ```bash
   cd /home/jovyan
   sha256sum -c medquery_phase4a_synthetic.zip.sha256 &&
     mkdir -p medquery_v2_synthetic &&
     unzip -n medquery_phase4a_synthetic.zip -d medquery_v2_synthetic &&
     (cd medquery_v2_synthetic && sha256sum -c upload_checksums.sha256)
   ```

3. Refresh the file browser. Open `medquery_v2_synthetic/phase4a_ensia_synthetic.ipynb` with the ENSIA **Python 3 (ipykernel)** kernel that supplies `torch 2.5.1+cu124`. Run cells **1 through 12 in order**. If preflight reports that three workers exceed the CPU or RAM headroom, set `WORKERS = 2` in cell 1 and rerun in order. Restart the kernel before reopening the same run in another kernel. On interruption, reopen the notebook and run again from cell 1 in the same directory. Verified checkpoints remain on persistent storage.
4. When cell 12 succeeds, download **`medquery_ensia_synthetic_results.zip`** and **`medquery_ensia_synthetic_results.zip.sha256`** from `/home/jovyan/medquery_v2_synthetic/` using the JupyterLab file browser. Verify them from the local download directory:

   ```bash
   sha256sum -c medquery_ensia_synthetic_results.zip.sha256 &&
     unzip medquery_ensia_synthetic_results.zip -d medquery_ensia_synthetic_results &&
     (cd medquery_ensia_synthetic_results && sha256sum -c results_checksums.sha256)
   ```

The result includes cgroup, GPU and storage readings, installed OCR engine evidence, the pinned model identity, the generated PDF, extraction and chunk artifacts, CPU and CUDA vectors, parity and checkpoint evidence, citation validation, and checksums. The parity floor is cosine 0.9999, using 384-dimensional L2-normalized vectors from the same chunks. CUDA fallback to CPU is disabled. The recovery cell simulates one missing page checkpoint and reconstruction of the vector files from the committed batch caches. It requires matching hashes for the recovered pages, chunks, spans and vectors. Use the initial extraction report for cold timings if it shows all pages were newly processed.

Model `intfloat/multilingual-e5-small` is pinned at `614241f622f53c4eeff9890bdc4f31cfecc418b3`. Cell 4 verifies the snapshot revision, Safetensors SHA-256 `1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477`, and V1 tokenizer SHA-256 `0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39`. Inference and OCR processing use local caches.

## Reuse an existing ENSIA environment

The corrected package contains the permanent offline loader. For a fresh rehearsal with an existing setup, use a clean code directory and the prior workspace's installed dependencies and caches. Keep the original run directory and its returned evidence. The [validation report](V2_PHASE_4A_ENSIA_VALIDATION.md) records the temporary live patch, which remains archived for provenance.

The synthetic notebook provisions only when its embedding environment is absent. If an initial provisioning attempt installed the environment before it cached the E5 snapshot, run `../setup/embedding-venv/bin/python -m ingestion.ensia_setup model` from `repo/` once with authorized network access. Run the notebook again with the cached model. If a specific OCR dependency is missing, restore it in the existing setup before resuming.

### Reproduce the V1 comparison

Use a local Python environment with Transformers 4.57.3 and huggingface-hub 0.36.2, the cached V1 snapshot, and the extracted, checksum-verified V1 Phase 9 result archive. Run from the repository root with `HF_HOME` pointing to the cache used for the model:

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  PYTHONPATH=. python docs/ingestion/phase4a/verify_offline_embeddings.py \
  data/ingestion/phase9/results
```

The verifier compares exact token IDs with the V1 tokenizer and compares token counts, input digests, metadata and vectors with the read-only export. In a local CPU run with PyTorch 2.15.0+cpu, all 16 samples (four each from Arabic, English, French and mixed-language chunks) matched exactly on IDs and token counts and produced 384-dimensional vectors. Against the saved V1 CUDA vectors, minimum cosine similarity was 0.99999999999965 and maximum absolute difference was 1.49e-7.

## Rebuild the synthetic upload

From the local repository root:

```bash
PYTHONPATH=. .venv/bin/python docs/ingestion/phase4a/build_synthetic.py \
  data/ingestion/v2/phase4a/medquery_phase4a_synthetic.zip
(cd data/ingestion/v2/phase4a && sha256sum -c medquery_phase4a_synthetic.zip.sha256)
```
