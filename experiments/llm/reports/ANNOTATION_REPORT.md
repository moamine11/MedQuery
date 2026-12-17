# Task 4 annotation report

17 December 2026 · ENSIA HPC · Private run `1d4c2eb1a395b0ca` · Generation commit `cf1f775`

**All 66 existing drafts were processed locally and remain unchanged.** There are 13 AI-reviewed cases without detected flags, 53 unresolved cases and zero human approvals. Two responses reached the generation limit. No benchmark freeze, candidate inference or real answer grading occurred.

## Annotator

[Microsoft Phi-4-mini-instruct](https://huggingface.co/microsoft/Phi-4-mini-instruct/blob/cfbefacb99257ffa30c83adab238a50856ac3083/README.md), MIT, revision `cfbefacb99257ffa30c83adab238a50856ac3083`. This independent 3.8B instruction model lists French, Arabic and English, works with native Transformers and leaves room for the candidate workflow. Verified both shards (7,672,066,216 bytes combined). BF16, greedy, batch six, 6,144 input limit, 512 new tokens, seed 410. Peak allocated memory was 10.28 GiB on H100 NVL MIG 3g.47gb. Optional Hub kernel resolution failed before generation. Disabling Hub kernels kept execution offline.

## Human review required

Open `~/MedQuery-private/task4/Review.ipynb` in ENSIA JupyterLab. Restart the base Python kernel, then run `open_review('draft')`. Use **Next priority** and **Load AI draft**. Inspect 32 clinical-priority cases, 24 additional flagged cases and the 12 sampled cases (four per language, overlapping priority groups). Review all 66 before freezing.

The packet contains 56 proposed fact-to-source links. Only 37 of 48 answerable drafts have proposed facts. Three insufficient-evidence drafts also received facts, which require explicit reconciliation. Each locator was checked against the original E1 text. Line matches cannot establish clinical support. Eight numerical slots lack proposed quantities. Check every quantity, unit, translation, restriction, geographic scope and absence rationale. Write a resolution for flags, supply one E1 line ID per retained fact and approve only after manual verification. Keep uncertain cases open.

Private artifacts are under `~/MedQuery-private/task4/assistance/draft/`, including originals.json, prompts.json, manifest.json, execution.json, raw/, checks.json and packet.json. Subsequent edits create history/. No clinical content belongs in Git.

All 16 synthetic tests passed, including support validation and blinded AI grading alongside automated and human reports. Both widget modes were exercised with synthetic records. The [protocol](EXPERIMENT_PROTOCOL.md) covers sequential staging, blind grading, limitations and manual adjudication. Using the same model for drafting and scoring may compound bias. AI assessments are provisional.
