# MedQuery local generator integration

**Default generator** • Qwen/Qwen3.5-9B at `c202236235762e1c871ad0ccb60c8ee5ba337b9a`. The [handover](MODEL_HANDOVER.md) covers access. This is a synchronous Python component for local academic research. It does not start a server, retrieve documents or decide whether a response is safe to release.

## Start a worker

Run from the repository root in the authorized Kubeflow GPU allocation. Use the existing Task 4 Python 3.11 environment or an equivalent environment matching [the model lock](experiments/llm/configs/environment.lock). The general corpus HPC requirements pin a different Transformers version. Set these variables before importing Transformers or PEFT.

```bash
export MEDQUERY_PRIVATE="${MEDQUERY_PRIVATE:-$HOME/MedQuery-private}"
export MEDQUERY_MODEL="${MEDQUERY_MODEL:-$MEDQUERY_PRIVATE/task5/prep-v1/model}"
export PYTHONPATH="$PWD:$PWD/experiments/llm"
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 USE_HUB_KERNELS=0 DISABLE_KERNEL_MAPPING=1
export PYTHON_BIN="${PYTHON_BIN:-$MEDQUERY_PRIVATE/task4/env/bin/python}"
"$PYTHON_BIN" -B -c 'from experiments.adaptation.generator import LocalGenerator'
```

The import checks the model pin without loading weights. Use the same environment for the pipeline. Give the worker one visible BF16-capable CUDA device. Construct once per worker and serialize requests. The constructor verifies the metadata and all four local shards, loads the tokenizer and model on CUDA device 0 and enters evaluation mode. Startup hashing and loading are outside generation timing.

## Douaa — call boundary

The example assumes the pipeline has already resolved trusted source metadata and computed a current `ProcessingDecision` per chunk using [the academic policy](ingestion/academic_policy.py). Preserve asset, version and batch precedence. Never synthesize authorization from a retrieval score, use status or a client-supplied boolean.

```python
from experiments.adaptation.generator import LocalGenerator

generator = LocalGenerator()  # once at worker startup

def prepare_verification(original, language, processed_query, retrieval, decisions):
    status = retrieval["evidence_status"]
    if status not in ("retrieved", "insufficient"):
        raise ValueError("unknown retrieval status")
    rows = retrieval["results"] if status == "retrieved" else []
    result = generator.generate(
        original, language, rows, decisions=decisions,
        max_input=4096, max_new_tokens=512,
    )
    request = dict(question=original, processed_query=processed_query.to_dict(),
                   evidence=result["evidence"], response=result["response"])
    return request, result["metrics"]
```

Call with the original user question and requested response language (`fr`, `ar`, `en`). The rewritten query belongs only to retrieval. Keep generation metrics outside Sara’s verification request. With insufficient evidence, pass an empty list even if exploratory candidates exist.

### Retrieval mapping

Reviewed [retrieval pipeline](https://github.com/moamine11/MedQuery/blob/f4066b7c8a43ecdda4731b8bd104cf5cc317bd27/retrieval/pipeline.py) and its corpus loader. Douaa owns the join from retrieval results to authoritative source records.

| Input | Model-side behavior |
|---|---|
| Ordered results | One complete block per supplied row, including any selected neighbors. No reordering, deduplication or silent truncation. |
| `chunk_id` | Required unique string, integer or UUID. String form is the persistent join key in `decisions` and returned evidence. |
| `retrieval_text` | Passed verbatim as `text`. Only the label and text enter the prompt. |
| `citation_id` | Optional unique C followed by a positive integer, without brackets. Otherwise C1, C2, … in order. Supply IDs explicitly to preserve labels after reordering. |
| `decisions[str(chunk_id)]` | Must be a positive canonical decision for this chunk. A supplied false `eligible` also vetoes use. No partial batch on failure. |
| `asset_sha256` | Direct or from consistent span hashes. Multiple assets or conflicts fail. |
| `page` and `section` | Resolve the verified page and section before calling. Section falls back to `section_label`. The generator never assumes that a zero-based page index equals a printed page. |
| `issuer`, `jurisdiction`, `edition` | Preserve source scope. Issuer and edition fall back to `issuer_name` and `edition_label`. Resolve jurisdiction lists to the applicable scope upstream. |

The retrieval branch does not supply the full policy decision or a guaranteed scalar page. Retain original spans and aliases in the orchestration layer. For ambiguous pages, multiple jurisdictions or missing source fields, withhold the passage or abstain until the team resolves the mapping. Missing optional fields remain null. Do not guess or silently select the first span.

### Budgets and errors

The input cap includes instructions, original question, complete evidence, labels and Qwen chat template. The output cap is separate. Both must be positive integers within the model context in total. The 4,096/512 defaults follow Task 4. The 1,024-token training cap does not constrain base inference. Longer prompts and concurrency require separate capacity validation.

| Status | Meaning |
|---|---|
| `ok` | Candidate prose with at least one recognized citation. Send to verification. |
| `no_evidence`, `overlength` | No generation. Returned evidence is empty. The caller can explicitly repack whole passages before a new request. |
| `abstained` | The model emitted literal `ABSTAIN`. |
| `empty`, `output_limit`, `invalid_output` | Empty, capped, mixed abstention, missing or invalid labels, or reserved output markers. Discard the candidate. |

Every non-ok result has `answer="ABSTAIN"`, empty citations and `abstained=True`. Malformed input, reserved control tokens, missing authorization or duplicate identifiers raise `ValueError`. Loading, integrity and GPU failures propagate. Douaa should fail closed and keep technical failures distinct from model abstention. Avoid logging personal data, evidence or answers.

Metrics include model variant, status, input and output token counts, synchronized generation seconds, time to first generated token (`ttft`, seconds) and generated tokens per second (`tokens_s`, including stop tokens). No-decode paths report zero generation time and throughput with null TTFT.

## Sara — verification boundary

Use the [draft verification contract](https://github.com/moamine11/MedQuery/blob/7b2183ac48e946e66bf16f3636ec6aee12d4d2dd/docs/quality/VERIFICATION_CONTRACT.md). The response carries `answer` with bracketed labels, `citations` as unique bare IDs in first-use order, `abstained` and `language`. Preserve the exact evidence array used for generation. Never substitute all candidates or only cited rows.

Call `verify_response(request)` before returning a candidate. Sara owns eligibility and locator checks, claim entailment, missing citations, numbers and units, patient groups, negation, geographic scope, conflicts, qualified answers and final action. Unknown fields or missing evidence must lead to abstention. The generator checks label syntax and membership only. It cannot establish medical correctness.

## Experimental adapter and tests

For a separate authorized experiment only, construct `LocalGenerator(experimental_adapter=adapter_directory)` instead of the base worker. Both adapter files must match the epoch-2 hashes. The adapter is attached for inference only. There is no automatic discovery, merge or per-request switch.

```bash
"$PYTHON_BIN" -B -m unittest discover -s experiments/adaptation -p 'test_*.py'
```

These tests use synthetic inputs and mocked model operations. Multi-passage generation with C labels has not been evaluated end to end. The [reported benchmark](MODEL_WORKSTREAM_REPORT.md) used E1 and one fixed passage.
