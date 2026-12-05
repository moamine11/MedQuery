# Final corpus: first reviewed batches

Reuse the existing ENSIA runner. The 529-file inventory is a candidate queue, not an approved selection.
This first helper joins candidate hashes against an existing reviewed V2 selection without promoting
unknown candidates or deleting files. Coverage identifies what needs reviewed metadata next.

From the local repository root, put medquery_corpus_preparation.zip in Downloads and locate the existing
V1 baseline and latest reviewed V2 selection:

    find data/ingestion/v2 -name pdf-delta-selection.json
    ls data/ingestion/phase9/results/manifests/extraction_selection_manifest.json

Use the exact current reviewed selection path in the following command (do not use a historical
manifest simply because it is available). Supply --completed only for manifests with verified
compatible full processing outputs that can actually be reused.

    .venv/bin/python -m ingestion.final_corpus plan \
      --queue ~/Downloads/medquery_corpus_preparation.zip \
      --reviewed data/ingestion/v2/REVIEWED_REVISION/pdf-delta-selection.json \
      --baseline data/ingestion/phase9/results/manifests/extraction_selection_manifest.json \
      --output data/ingestion/final-corpus-plan

Review summary.json and coverage.csv. The helper emits a small complete first bundle where possible,
then partitions the remaining reviewed bundles at a provisional 1500 pages. A single oversized
bundle is not split. Each batch has a portable selection, local source map, and **unsigned** approval.

For the first batch, record applicable ENSIA controls, source-specific transfer scope, artifact-return
scope and quality release in approval.json. Do not set transfer_authorized or processing_authorized
true unless those decisions have been established. For sampled quality-smoke rather than full
processing, use purpose=quality_smoke, a real quality_smoke_reference, remove quality_release_reference,
and provide sample_pages for each asset (strict subset of its physical pages). The existing runner
checks these fields, exact asset set and selection digest. Full processing requires quality release.

Build the batch locally only after the applicable decision is recorded:

    .venv/bin/python -m ingestion.final_corpus build \
      --batch data/ingestion/final-corpus-plan/batch_001 \
      --raw-root data/raw \
      --output data/ingestion/final-corpus-plan/batch_001_input.zip

Transfer only the approved input ZIP and its checksum into the private ENSIA workspace. Clone
nlp/final-corpus into /home/jovyan/medquery_final_corpus/repo and open notebooks/final_corpus_hpc.ipynb.
Adjust the runtime paths to the actual installed ENSIA environment. The notebook verifies the pinned
model, OCR tools and resource headroom before execution.

The batch helper checks original reviewed metadata, raw SHA-256, bytes, PDF page count, and archive
member identity. It does not create new clinical reviews, grant permissions, publish data, or write
a database. Keep the local original reviewed selection and its validated inventories for subsequent
load-v2 verification; HPC archives contain only the approved PDF subset and portable manifests.
Never commit raw files, metadata inventories, databases or batch archives to public GitHub.

Next: reconcile the remaining candidate queue against validated source metadata, verify compatible
previous V2 results, run a real HPC pilot, then load verified returned artifacts to a separate research
database. Do not change the frozen V1 baseline.
