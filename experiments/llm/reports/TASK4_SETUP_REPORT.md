# MedQuery Task 4 setup on ENSIA HPC

17 December 2026 UTC · Setup complete

## Repository

Cloned https://github.com/moamine11/MedQuery into ~/codex-test/MedQuery. Verified the remote nlp/final-corpus tip at a8d9a5cc73b804ab88337a8bb84ceac4d4b15c39 and ran Git object checks successfully. Created local nlp/llm-selection directly from that commit. The setup commit adds only this report and experiments/llm/AGENTS.md. Git author identity was unset, so the commit uses a command-scoped Codex identity. No push or publication. GitHub reads succeeded without new credentials. Write access remains untested.

## Private R1

The supplied Drive folder allowed direct download. Retained only medquery_final_corpus.zip (455,210,153 bytes) and its .sha256 sidecar under ~/MedQuery-private/R1/ with owner-only access outside Git. No separate PDF download or extracted copy.

Archive SHA-256 matched the supplied sidecar.

    2f39d51b2ff2187762e0ac46bf42e1280d208189e33cbddb4e15f8f9f85c2f54

All 33 ZIP entries passed CRC validation. All 32 files listed in SHA256SUMS passed streamed digest verification. The embedded final report and R1 format contract matched the base repository byte for byte. No restore, corpus processing or rescreening performed.

## Resources and limits

- NVIDIA H100 NVL MIG 3g.47gb with 45.17 GiB free of 46.38 GiB at check time.
- CPU quota equivalent to 7.2 cores and RAM limit 38.4 GiB. Home storage had 40.56 GiB available after download. Persistence across notebook restarts remains unverified.
- Existing Conda base Python 3.11.11 and PyTorch 2.5.1+cu124 accessed CUDA 12.4 successfully. No installation or environment changes. Model-specific compatibility is deferred.

No setup blockers. Model selection, weight downloads, benchmark construction and experiments remain deferred.
