# Phase 4B ENSIA execution

The counts and digests below describe the frozen ENSIA plan. For local academic eligibility use the [current asset policy](../ACADEMIC_ASSET_POLICY.md) and [updated selection audit](ACADEMIC_ASSET_AUDIT_2026-12-03.md).

**3 December 2026.** The live synthetic validation is complete. The 33-PDF selection, its three portable manifests and the existing 110-candidate queue are ready for staged execution as clearances arrive. All 33 local source hashes and page counts matched. The current record clears **zero** real assets for ENSIA transfer or processing. Begin with a separately authorized real-source smoke run. [Phase 4A validation](V2_PHASE_4A_ENSIA_VALIDATION.md) · [Exact batch hashes, smoke asset IDs and storage values](phase4b/plan.json)

## Storage and batch order

The baseline is **20.29 GiB available after setup** on the persistent volume. Use the existing embedding, Docling and Paddle environments, language packs and model caches at their installed paths. Recheck available space before every upload and after extraction. The runtime profile uses three extraction workers, one compute thread each and CUDA batch size 128 on 4.8 CPU cores, 19.2 GiB RAM and a 46.38 GiB H100 NVL MIG slice. Use two workers if preflight requires lower CPU or RAM use.

Budget two copies of the selected source bytes for the input ZIP and unpacked PDFs, plus two copies of 1 MiB per processed page for work and checkpoint artifacts and the result ZIP. The estimate also includes 64 MiB for archive overhead, manifests and code, and a 5 GiB free-space floor. The preceding local real-page run used approximately 6 MiB for extraction and chunk output across 14 pages. Dense OCR and candidate evidence can raise per-page costs. Measure the full smoke checkpoint tree and result ZIP, then increase the decision reserve or split at complete bundle boundaries if the measured sizes warrant it.

| Run | PDFs | Processed pages | Required before upload | Reserve after unpack | Headroom above requirement |
| --- | ---: | ---: | ---: | ---: | ---: |
| Real-source smoke | 4 | 12 | 5.137 GiB | 5.086 GiB | 15.153 GiB |
| `algerian_and_formulary` | 6 | 535 | 6.187 GiB | 6.107 GiB | 14.103 GiB |
| `historical` | 4 | 70 | 5.204 GiB | 5.199 GiB | 15.086 GiB |
| `international_and_contextual` | 23 | 1,064 | 7.217 GiB | 7.141 GiB | 13.073 GiB |
| Current selection combined | 33 | 1,669 | 8.483 GiB | 8.322 GiB | 11.807 GiB |

Run one cleared batch at a time. After the smoke signoff, start with the cleared Algerian and formulary assets, then historical and international/contextual assets as their individual decisions permit. Carry forward retained bytes when planning each next upload. Preserve the approved input and all checkpoints for any interrupted run. After a verified return, clean up only as specified by the recorded retention decision. The 110 readable source-scope candidates cover 10,104 additional pages and stay in their existing queue. The projection for the entire 143-PDF shortlist is **28.602 GiB** before upload. Use subsequent cleared batches and include verified corpus returns in the overlap check. [Existing selection and candidate dispositions](V2_ACADEMIC_SELECTION.md)

## Resolve authorization for the exact inputs

The academic-use record contains the project owner's attestation of publisher or relevant-organization approval for private, noncommercial university work and a separate professor confirmation. The record lacks the underlying written terms, complete asset list and ENSIA operating approval. Use the attestation and the source-specific evidence in the existing asset manifest to prepare the following decisions. A successful synthetic run establishes the technical allocation only. [Recorded academic-use evidence](../../data/ingestion/v2/academic-revision/academic-permission-evidence.json) · [Existing per-asset conditions](../../data/ingestion/v2/academic-revision/hpc-transfer-eligibility.json)

| Decision owner | Evidence to record |
| --- | --- |
| Project owner and institution or ENSIA operator | Confirm the named project and authorized users, administrator and backup access, location, access controls, offline processing, security and retention or deletion terms. Record which approved channel and recipients may receive each artifact class. |
| Project owner and applicable source authority | For each complete PDF and any attachments, bind the recorded basis to the asset key and SHA-256. Confirm private ENSIA transfer and storage, authorized pages and operations, and permitted derivative outputs. Apply attribution and resolve any embedded third-party content or marks before transferring the complete file. |
| Project lead and designated quality reviewer | Authorize the exact physical-page smoke set first. After review, sign the release record for the proposed corpus batch. Cite the smoke evidence, unresolved holds and derivative scope. |
| Project owner and approved recipients | Confirm whether each proposed ZIP member can leave ENSIA. The smoke return contains extracted text, OCR candidates, chunks, citation spans and review records. Corpus returns additionally contain vectors and model metadata. If any required member is outside the approved scope, hold the upload or return until that scope is resolved. |

The recorded basis for the two Order 21 renditions covers the official act and its incorporated annex. Check that the exact complete files and their planned derivatives are within scope and preserve issuer and rendition provenance. For WHO EML 24, the recorded WHO-owned noncommercial and ShareAlike terms require attribution and third-party review. For the HyperChildNET/EAP version of record, use the recorded CC BY 4.0 basis with attribution, change notices and review of any third-party material. Record the appropriate permission for any substitute or later candidate. An unresolved complete file stays out of the input, even where the proposed sampled pages are locally reviewed. [Prior page adjudication and source references](V2_PHASE_4A_EXTRACTION_QUALITY.md)

## Real-source quality smoke

Use the four exact editions, SHA-256 values and physical page lists in the plan. The full files total 132 pages. The decision limits the runner to 12 physical pages, and the runner verifies the complete input hashes and page counts before extracting those pages.

| Exact source | Physical pages | Review against the page render |
| --- | --- | --- |
| Order 21, French `DZ-NLME-FR.pdf` | 1–4 | OCR accents, punctuation, article order and the signed date on pp. 1–2. On pp. 3–4, verify the five columns, row 42 wrap, rows 43–44, and the heading that separates rows 82 and 83. |
| Order 21, Arabic `DZ-NLME-AR.pdf` | 1–4 | OCR in right-to-left article order with embedded dates and numbers. Check the short article and execution line on p. 2 and the left-to-right table body and row boundaries on pp. 3–4. Check per-hour and per-actuation units as displayed. |
| WHO `WHO-EML-24.pdf` | 4, 8, 16 | Review the corrigendum target, printed-page labels, eligible table structure, owning cell for `[c]`, note and asterisk scope, and nested indication and formulation headings. Keep the unresolved correction-to-target link held. |
| `HyperChildNET-EAP-BP-management-2023.pdf` | 2 | Validate the layout and reading order of the cited prose adjoining Table 1, physical page 2 versus printed 02, the three row groups and the abbreviation note. |

Use a French and an Arabic reviewer with appropriate language competence, and a second reviewer for clinically consequential cells. Check the saved Phase 2 layouts and Phase 4A adjudication against the actual ENSIA output. The reviewer records asset key and SHA-256, physical and printed page, reviewer, date, sampled transcription or cell locator, observed output and disposition. Apply these release criteria:

- Confirm the expected 12 exact page identities and zero failed or unreadable pages. Check that both raster language paths produced attributable OCR candidates. Compare each designated region line by line. Discrepancies in dates, sequence, numerals, strengths, units, decimal separators or right-to-left order must be corrected with evidence or explicitly held.
- For the sampled row boundaries and footnotes, verify the owning row, column, header and page box. Stamp-obscured glyphs, unverified clinical values and ambiguous structure must remain in the review queue. The smoke can pass by demonstrating that correct holds contain the ambiguity and that accepted prose remains usable.
- Require zero automated citation errors. Visually check all spans on the sampled pages against the source coordinates and text, including physical page, printed label where present, offsets and bounding box. Confirm the sampled accepted citation control resolves and that held table cells and OCR text do not enter accepted chunks.
- Record pass, accepted exclusions and the checked smoke result digest in the quality release. Hold corpus execution for unexplained leakage, wrong citations, missing OCR paths or uncontained errors. Correct the issue and rerun the smoke before reopening that gate.

## Package only the cleared files

Use the local repository. To prepare the proposed smoke selection, generate its asset list from the approved subset of the four listed sources. Once all four have the required source and ENSIA approvals, the following selects the representative set. Replace the batch ID and use the existing portable selection for a full approved batch. For a partially cleared batch, use `select` with the relevant portable batch manifest and a cleared asset key list. Supply all required primary and annex files.

```bash
batch=real_source_smoke
python=.venv/bin/python
plan=docs/ingestion/phase4b/plan.json
source=data/ingestion/v2/academic-revision/pdf-delta-selection.json
"$python" -c 'import json, sys; print(json.dumps([a["asset_key"] for a in json.load(open(sys.argv[1]))["smoke"]["assets"]]))' \
  "$plan" > real-source-smoke-keys.json
"$python" -m ingestion.ensia_batch select --reviewed "$source" \
  --allowlist real-source-smoke-keys.json --output "$batch.selection.json"
sha256sum "$batch.selection.json"
```

Create a private `local-roots.json` mapping the selected collection codes to the exact absolute roots in the authoritative local selection. Keep the local roots file in the local workspace. Record the decision JSON in the authorized workspace using the following fields. Use actual decision references and the exact selection digest.

| Field | Required entry |
| --- | --- |
| `purpose` | `quality_smoke` or `corpus` |
| `transfer_authorized`, `processing_authorized` | Both JSON `true` after the corresponding decisions are recorded |
| `source_selection_sha256` | SHA-256 of the exact portable selection |
| `ensia_controls_reference`, `artifact_return_reference` | Institutional workspace and artifact return decisions |
| `transfer_ready_assets` | One object per selected asset with `asset_key`, `sha256` and `source_scope_reference` |
| `quality_smoke_reference`, `sample_pages` | Smoke only. Scope authorization reference and an object keyed by each asset key with its exact physical-page integer list |
| `quality_release_reference` | Corpus only. Signed quality release linked to the verified smoke and approved scope |
| `estimated_required_free_bytes` | Integer `required_free_bytes_after_unpack` from the plan or a higher measured estimate. For a smaller cleared subset use `5 * 1024**3 + (2 * processed_pages + 64) * 1024**2`. |

```bash
"$python" -m ingestion.ensia_batch build --selection "$batch.selection.json" \
  --approval ensia-transfer-decision.json --roots local-roots.json \
  --output "medquery_v2_${batch}_input.zip"
sha256sum -c "medquery_v2_${batch}_input.zip.sha256"
```

For each later corpus batch add `--previous /path/to/verified-corpus-return/reviewed_selection.json` for each completed corpus run. The builder rejects overlapping asset keys and hashes. A smoke return is sampled QA evidence and does not count as completed corpus coverage.

## Execute and verify the return

1. Upload the corrected code ZIP and its checksum into `/home/jovyan`. Unpack into the clean corpus code workspace, leaving the synthetic workspace available for the existing environments and models.

   ```bash
   cd /home/jovyan
   sha256sum -c medquery_phase4a_synthetic.zip.sha256 &&
     mkdir -p medquery_v2_corpus &&
     unzip -n medquery_phase4a_synthetic.zip -d medquery_v2_corpus &&
     (cd medquery_v2_corpus && sha256sum -c upload_checksums.sha256)
   ```

2. After the relevant authorizations and free-space check, upload the approved input ZIP and its checksum into `/home/jovyan/medquery_v2_corpus`. Open the bundled `phase4a_ensia_full.ipynb` from that workspace. Run its five code cells in sequence. The notebook uses `/home/jovyan/medquery_v2_synthetic` as the default runtime workspace. If the original setup lives elsewhere, point `runtime_workspace` at its actual location. The cells probe the installed OCR tools and CUDA and verify the cached E5 weights and tokenizer offline. Repair a specific missing dependency or cache only if its check fails and the workspace permits it. No installation or downloads are part of the Phase 4B run.
3. Set `BATCH_ID` to the exact upload ID. Cell 5 verifies the outer and internal archive hashes, approval scope, manifest, source identity and storage reserve. A smoke run processes the approved physical pages and returns extraction, chunks and citations for manual review. A corpus run processes all pages and uses CUDA batch size 128, section-aware chunks at 300/380/450 tokens, zero overlap and deterministic citations. Failed or unreadable pages, invalid citations, missing or extra embeddings and CUDA fallback stop the run. Unresolved blocks and tables remain visible in the review queue.
4. Resume with the same input ZIP, checksum and approval. Run output is separated by approval digest and purpose. Corpus checkpoint directories end in `-batch-128`. Quality smoke directories end in `-quality-smoke`. A scope change needs a fresh selection or decision and starts a new run. Record actual disk use, stage elapsed times, fresh versus reused counts and GPU OOM backoff. Use `embed/cold_embedding_summary.json` for a full fresh encoding run when present. The current `embedding_summary.json` can contain replay or partial-resume metrics.
5. Retrieve the ZIP and its sidecar through the approved channel. Corpus results are named `medquery_v2_<batch>_<approval-prefix>_results.zip`, with `_quality_smoke` before `_results.zip` for smoke. Run the outer SHA-256 check in the download directory, unpack into a clean directory and run `sha256sum -c results_checksums.sha256` there. Bind the returned selection and approval digests to the local approved files, inspect the verification report, reconcile page and chunk totals, preserve the review queue, and document the quality disposition. The execution workflow ends at verified files.
