# MedQuery Task 4 implementation

17 December 2026 · ENSIA HPC · nlp/llm-selection

Implemented the independent generation framework on setup commit f403276, based on R1 commit a8d9a5cc73b804ab88337a8bb84ceac4d4b15c39. Run manifests capture the exact checked-out Git commit. The implementation commit is available with `git log -1 --format=%H -- experiments/llm/reports/IMPLEMENTATION_REPORT.md` from the repository root.

**Awaiting manual verification.** No R1 model inference, full weight download, freeze, pilot, candidate ranking or full comparison occurred. No external AI service received corpus text, annotations or clinical generations.

## Locations

- Code and sanitized documentation live in `~/codex-test/MedQuery/experiments/llm/`. See [model verification](MODEL_SELECTION.md) and [protocol](EXPERIMENT_PROTOCOL.md).
- Private archive at `~/MedQuery-private/R1/medquery_final_corpus.zip`. SHA-256 rechecked during local streaming selection, `2f39d51b2ff2187762e0ac46bf42e1280d208189e33cbddb4e15f8f9f85c2f54`. No unpacked corpus copy.
- Private root at `~/MedQuery-private/task4/`. Review files are in review/*.json. See REVIEW_GUIDE.md and issues.json there. sources.json binds the original evidence. templates/ contains public tokenizers, configuration, templates and shard indexes only.
- Future private paths under that root include frozen.json, seal.json, checkpoint/KEY/, runs/SPLIT/KEY/manifest.json, per-case JSON beside the manifest, runtime.log and grading/SPLIT/{blind.json,private-key.json,auto.md,graded.md}. Restrict the mapping and raw run files to the coordinator.
- Versioned configs/models.json, configs/run.json and configs/environment.lock pin the model files, inference settings and Python packages. configs/requirements.in records top-level choices.

## Draft packet and manual work

60 test drafts with 15 answerable and five insufficient in each of French, Arabic and English, plus six separate pilot drafts. There are 18 cross-language test and three cross-language pilot cases. All 66 chunk IDs and evidence strings must remain distinct. The packet contains candidate facts and expected local citation labels. A single passage may not establish the implied geography, scope or requested condition.

All 66 reviews are outstanding. The initial audit flagged 57 missing jurisdictions, 12 missing section locators, 14 cases sharing question wording, 18 missing absence rationales and one synthesis draft lacking a second fact. Counts overlap. Check all geographic hints against source context. Rewrite generic questions and weak distractors, confirm answerability and references, and replace unsuitable passages. Unknown jurisdiction must be stated honestly. Do not approve drafts mechanically. The workflow validates attestations and source identity but cannot establish human judgment.

## Reproduction and tests

The existing base lacked Transformers and the lab environment used 4.57.6. Both remain unchanged. A private Python 3.11.11 venv uses about 6.9 GiB. Approximately 33.6 GiB remained free after setup. Stage one model at a time. Home volume persistence across notebook restarts remains unconfirmed.

From the code directory on ENSIA, activate the existing environment and run the synthetic checks.

```bash
source ~/MedQuery-private/task4/env/bin/activate
python -m pip check
python -B -m unittest -q test_llm
python -B probe.py
python -B smoke_gpu.py
python -B annotate.py audit
python -B run.py check
```

On a fresh authorized installation, create that venv with Python 3.11.11, install configs/environment.lock using pip -r and use `python stage.py templates KEY` for each of qwen, ministral and gemma. Only when the private packet is absent, use `python benchmark.py draft` with the original R1 ZIP. Keep manually reviewed files on controlled storage. Do not regenerate over review work.

- Dependency check passed. Eleven synthetic tests passed, including split validation, tamper detection, overlength refusal, staging and pilot gates, restart behavior, checksum mismatch, metrics, blind export and end-to-end synthetic grading. Synthetic freeze tests use temporary fixtures only.
- All three pinned templates, configuration constructors and PEFT projection attachments passed offline. Three reduced random architectures completed BF16 generation on H100 NVL MIG 3g.47gb with TTFT and peak allocation instrumentation. No pretrained candidate weights were loaded.
- The notebook passed nbformat validation and its enabled code cells ran successfully. The notebook delegates to the same scripts and suppresses subprocess output. Freeze, staging, clinical runs and grading are disabled by default.
- Draft prompt length checks covered 198 native renderings. Maximum input tokens were 1,961 Qwen, 2,215 Ministral and 1,045 Gemma. No truncation. Repeat after edits. This was local tokenization only.
- Full checkpoint downloading, model loading, measured throughput and grounded clinical quality remain unverified until the authorized pilot and comparison. Human assessment is required even when citation labels and numbers match.
