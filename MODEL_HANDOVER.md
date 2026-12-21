# MedQuery model handover

**Decision** • Use base Qwen3.5-9B for the internal research integration. Keep epoch 2 available only as an experimental candidate. See the [results](MODEL_WORKSTREAM_REPORT.md) and [Python interface](MODEL_INTEGRATION_GUIDE.md).

## Access on ENSIA HPC

Request access through the project owner or supervisor for the specific artifacts and internal university purpose. Use an authorized Kubeflow account and an approved read-only mount. GitHub access does not grant access to the private workspace. The paths below are relative to the original owner’s `~/MedQuery-private/`. Another account’s home directory may point elsewhere. Use the assigned mount path, without copying private files into the checkout or changing shared permissions.

| Artifact | Private location | Consumer |
|---|---|---|
| Pinned base weights, tokenizer, template and configuration | `task5/prep-v1/model/` | Douaa’s GPU worker |
| Reference Python environment | `task4/env/bin/python` | Worker on the original allocation, or recreate from the Task 4 lock |
| Optional PEFT weights and configuration | `task5/prep-v1/run-ai-v1/epoch-2/` | Authorized experimental worker only |
| Selection and provenance | `task5/prep-v1/run-ai-v1/selected.json`, `task5/prep-v1/integrity.json` | Research coordinator |
| Data freeze and comparison | `task5/prep-v1/frozen-ai-v1/`, `task5/prep-v1/run-ai-v1/comparison/` | Restricted research audit only |

Douaa needs only the model directory and compatible environment for base inference. Set `MEDQUERY_MODEL` to the actual model directory and `PYTHON_BIN` to the worker interpreter. The base constructor verifies [the pinned inventory](experiments/llm/configs/models.json) offline. No need to download weights or mount the corpus archive, training examples or grading keys on the model worker. A mount must preserve the shard and tokenizer filenames. Request a corrected mount if verification fails.

The base revision is `c202236235762e1c871ad0ccb60c8ee5ba337b9a`. For authorized adapter checks, run inside the separately mounted epoch-2 directory.

```bash
sha256sum adapter_model.safetensors adapter_config.json
```

| File | SHA-256 |
|---|---|
| adapter_model.safetensors | `172c1469cb73f7a0aa16a6b49b83f7337080fa8a101738a944ccbee5c6232209` |
| adapter_config.json | `064c519a51a436bd383388454cab3cca211c0a45ecc73fe88028718fe7c52e4f` |

Keep source evidence, private reviews, raw outputs, weights and adapters in approved storage. Sharing, transfers and deployment remain separately controlled.

## Responsibilities and acceptance

- **Douaa** loads one base generator per GPU worker. Pass the original question, requested language, selected ordered chunks, verified page and source metadata, plus current policy decisions keyed by string chunk ID. Honor retrieval’s insufficient status. Retain the exact mapping from C labels to chunks and spans. Send the candidate and its evidence to Sara before release.
- **Sara** needs the verification request and trusted provenance, with no model weights or training data. Verify every claim, including qualifiers, source scope, eligibility, citation coverage, quantities and restrictions. Return the contract verdict and final action. Preserve abstention on missing inputs or failed verification.
- **Shared integration** should confirm how multi-page chunks and jurisdiction lists are represented, then exercise the composed pipeline with authorized fixtures across all three languages. Include insufficient evidence, reordered passages, invalid labels, budget overflow and conflicting sources. Record verification outcomes separately from model timing. No live retrieval, safety or API implementation is included here.

The model-side contract has CPU tests. The paired study measured single-passage generation. End-to-end retrieval quality, verification, concurrent GPU capacity, clinical review and deployment approval remain open.
