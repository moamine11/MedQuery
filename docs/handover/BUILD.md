# Reproduce the R1 snapshot

Restoring an approved package only requires [FORMAT.md](FORMAT.md). The following process is for the owner with the original controlled holdings and the audited staging snapshot. Run each phase from the repository root. The workflow makes no HPC or external inference requests. Use a new private work directory for each revision. Reusing a directory replaces generated rows.

## Frozen inputs

1. Place the December handover ZIP in the private parent directory outside the checkout. Verify its exact digest with the auditor. The ZIP contains a snapshot of 49 verified batches. The five divergent files were reviewed individually. The live code adopts native-table failure reporting, adaptive DPI, native stdout isolation, optional checked checkpoint recovery and torchvision fingerprinting. A one-source archived input exception remains confined to the historical run. The normal discovery rules stay intact.
2. Preserve data/raw and the seven baseline groups. They comprise data/ingestion/phase9/results, data/ingestion/v2/academic-policy-2026-12-03-final, its prior-restorations directory and four medquery_v2_batch_*_results.zip archives in the private project archive. The previously missing 1,185 pages are in those four archives. The release requires every processed hash to match at least one alias on disk.
3. Use the baseline database only as a read-only snapshot source. The source database must have migrations 001–011. The release importer requires a separate empty target. Never run it against the original database. The R1 checks use fixed expected counts and intentionally reject other corpora.

```bash
set -euo pipefail
umask 077
parent="$HOME/Desktop/medquery_private_handover"
work="$parent/reproduction"
mkdir -m 700 "$work"
py=.venv/bin/python
"$py" -m pip install 'PyMuPDF==1.26.7' -r requirements-report.txt
"$py" -m scripts.audit_hpc_export "$parent"/medquery_codex_handover_20261211_233447.zip > "$work/audit.json"
db=(docker exec -i -u postgres medquery-consolidation-db psql -XqAt -v ON_ERROR_STOP=1 -d medical_rag_v2_pharma_staging)
"${db[@]}" <scripts/audit_staging.sql
"${db[@]}" <scripts/snapshot.sql > "$work/baseline.jsonl"
"$py" -m scripts.build_release "$work" --archive "$HOME/Desktop/medquery_project_archive"
"$py" -m scripts.pharma_release "$work"
"$py" -m scripts.sample_sources "$work" > "$work/samples.json"
"$py" -m scripts.assemble "$work"
```

Require matching baseline digests. Check the private inventory and aggregate statistics before load. The first two builders emit private intermediate records. The assembler applies page-wide holds, fragment and bibliography checks and stable exact duplicate grouping. If only ranking or presentation changes, reuse the verified artifacts. Do not rerun OCR. For experiments that change extraction code, start with tests/test_extraction.py and the synthetic service fixtures. Consult the appropriate pinned profile and ADR before any separately authorized GPU run.

## Import and evaluate

Create an empty mq-study container and database as in FORMAT.md. Use the repository's importer and pass the assembled directory. Keep logs private because malformed input diagnostics may include data. Inspect the resulting SQL totals and compare with statistics.json. For R1 every stored outcome and the lookup smoke result must match the report.

```bash
bash scripts/import_release.sh mq-study "$work/package"
docker exec -i -u postgres mq-study psql -XAt -v ON_ERROR_STOP=1 \
  -d medical_rag_v2_pharma_staging < tests/release_checks.sql
HF_HUB_OFFLINE=1 "$py" -m scripts.research mq-study --evaluate > "$work/final-eval.json"
"$py" -m scripts.report_metrics "$work"
"$py" -m scripts.render_report
"$py" -m scripts.package_release "$work"
```

The packaging command writes medquery_final_corpus.zip and its digest beside the work directory. Choose a different private parent to preserve a previous release. Only selected tables, schema, migrations, restore tooling, aggregate documentation and retention records enter the ZIP. The script checks archive entries by SHA-256 and CRC. Follow FORMAT.md again in a separate clean container to verify recovery. Preserve original hash provenance and any deletion obligations for the new copy.

The report renderer uses the aggregate measurements and editorial text. When changing the corpus, update the narrative and manually review all fixed totals, tables and examples. Do not publish intermediate records or document-level metadata.
