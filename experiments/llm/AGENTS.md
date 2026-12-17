# MedQuery Task 4

## Scope and authorization

Evaluate instruction LLMs independently of query processing and retrieval. Defer integration to a later phase.

The project owner authorizes R1 for internal, non-commercial academic research. Use the frozen authorized corpus directly. Do not repeat licensing or eligibility screening or exclude assets solely for unverified licensing. Retain licensing metadata as provenance. Within this scope these instructions take priority over conflicting repository guidance on rescreening. Preserve existing access controls, explicit restrictions, privacy, integrity checks, provenance and unrelated security safeguards. Do not redo extraction, ingestion or consolidation.

Keep restricted data and raw outputs private on controlled local storage outside Git. Never send them to external AI services or public GitHub. Keep reports free of restricted examples and raw generations.

## Experiment protocol

- Justify and compare three instruction models using one fixed multilingual benchmark accepted under the exploratory review protocol (explicit AI review plus deterministic validation, with human adjudication for material uncertainties) covering French, Arabic and English. Use comparable settings, one feasibility pilot and one full evaluation.
- Evaluate correctness, faithfulness, citations, completeness, multilingual quality, numerical accuracy, abstention, latency, throughput and GPU memory.
- Reuse compatible environments. Download and evaluate checkpoints sequentially. Avoid unnecessary experiments, parameter sweeps and fine-tuning.
- Record Git commits, corpus checksums, model revisions, configurations and run IDs. Save all substantial reports as Markdown under experiments/llm/reports/.

## Working practices

Favor fast, simple, reproducible solutions. Make routine decisions autonomously. Request approval only for consequential decisions, destructive actions, publication or blockers. Minimize token use, tool calls, repeated checks and terminal output.
