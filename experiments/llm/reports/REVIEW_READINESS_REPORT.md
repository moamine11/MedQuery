# Task 4 review readiness

The 66 drafts remain unapproved and unfrozen. No checkpoint was downloaded and no model inference ran during this review.

## Open privately on ENSIA

1. In JupyterLab open `~/MedQuery-private/task4/Review.ipynb` with **base Python** (ipywidgets 8.1.5). Run the cell with `open_review('draft')`. If the notebook is missing, run `python -B review_ui.py` from experiments/llm with base Python to create it outside Git.
2. Check E1 and edit the proposed annotations. Enter one fact or quantity per line. For scope-dependent cases repeat the verified scope phrase in the question, visible_scope and jurisdiction. Only the question and E1 reach the model. Reviewers must confirm semantic sufficiency.
3. **Save draft** clears approval. Save before navigating. Use **Next flagged** and **Next pending** to track work. Clear flags and **Approve** individually after checking the [protocol](EXPERIMENT_PROTOCOL.md). Clear notebook outputs when finished. Keep the notebook and widget state private.
4. After future blinded export, use `open_review('test')` for grading. The interface reads blind.json without the identity key. Use one editor at a time.

## Changes and checks

Each candidate now uses one staged copy for its six-case pilot and 60-case evaluation. Explicit acceptance checks six successes and binds their digests, model and run conditions. The previous all-model pilot gate required restaging. No prior evaluation needs a rerun. Stop and document any future defect before repeating affected work.

All 14 synthetic tests passed. Both widget modes passed synthetic editing, approval and navigation checks. All 66 private draft files matched their pre-change digest. Pinned models and environments are unchanged.

**Blockers:** Manual verification and subsequent freezing are still required. Blinded answers will exist only after evaluation and export. Single-passage results cannot establish multi-source synthesis or retrieval quality.
