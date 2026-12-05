# V2 implementation roadmap

Use the [data collection and acceptance plan](DATA_COLLECTION_PLAN.md) and [academic asset policy](../ACADEMIC_ASSET_POLICY.md) when evaluating supplied assets in each phase.

The [academic selection revision](V2_ACADEMIC_SELECTION.md) is the current planning baseline. It contains a verified 33-PDF incremental manifest, a 110-PDF source-scope queue, and a 22-workbook structured selection. The frozen V1 baseline and the Phase 1 and Phase 1B evidence remain the reference for reconciliation. Phase 2 authorizes private local sampled-page work within documented source terms. ENSIA transfer and execution depend on the gates below.

| Phase | Where | Work and exit criteria |
| --- | --- | --- |
| 0–1 | Local | Preserve the frozen V1 restore and evidence. Review publisher restrictions, document identities, readability, language renditions, editions, companions and storage. Use the revised V2 manifest for subsequent phases. |
| 2 | Local pilot, then approved ENSIA smoke | Run the sampled PDF extraction and synthetic proxies within documented scope. Check OCR, reading order, tables, footnotes, corrigenda and citations. Close outstanding table, annex and oncology checks, then verify resources and CPU/CUDA compatibility in the ENSIA environment. [Phase 2 report](V2_PHASE_2.md) |
| 3 | Local, isolated V2 | Implement a structured pharmaceutical schema and run the five-workbook pilot after authorization. Check cell-level provenance, release dates, registration identity, conflicts, idempotency, concurrency and rollback. Extend to all 22 selected files and 74 sheets after the pilot passes. |
| 4A | ENSIA HPC | Process each cleared PDF batch with the existing resumable runner. Check physical pages, tables and citation spans. Verify the pinned representation and emit a working-artifact checksum record and result archive. |
| 4B | Local isolated V2 and rehearsal clone | Compare accepted batch assets against V1 and accumulated V2 digests, works, editions, citations and identifiers. Test rollback and repeated-load idempotency before staging through the V2 writer. Recheck every V1 row fingerprint after the staged delta. |
| 5 | Local, private research | Evaluate FR/AR/EN/ES retrieval and cross-language page citations. Check treatment guidance, current vs historical editions, sponsor and jurisdiction, dated workbook facts and the intended audience before enabling any released retrieval. Rehearse rollback. |

## ENSIA transfer and execution conditions

1. Use the [revised eligibility decision](../../data/ingestion/v2/academic-revision/hpc-transfer-eligibility.json) as the local evidence index. Match the source-specific conditions to the intended OCR, normalization, chunking and local E5 inference. The reported academic-use permission supplies the selection basis where prior uncertainty was the only permissions issue. Confirm administrators, backup operators, shared storage, retention and artifact return scope for the current project before upload. WHO files also require full-file screening for credited third-party content and marks.
2. Limit uploaded data to the approved asset keys and matching digests. Preserve full bundle membership and relevant attribution. Use the V1 portable path map, checksum and archive checks. The V1 archive helper's reuse policy is insufficient to decide the V2 allowlist. Prepare an exact subset before invoking it, and verify the resulting source and metadata entries independently. Keep workbook inputs, held sources, full inventories, V1 data and credentials outside the upload.
3. Verify the ENSIA environment and mount-level free space before processing. Use an isolated V2 working copy and setup cells from the V1 notebook. Start with 3 extraction workers, 1 OCR compute thread per worker and 128 passages per CUDA embedding batch. Set the profile to 2 workers if cgroup pressure warrants it. Verify Tesseract `ara`, `fra`, `eng` and `spa` against the V2 profile. [ENSIA runner guide](V2_ENSIA_HPC.md)
4. Approve full source batches only after the sample passes. Recheck the two Arabic/French annex versions, physical pages and citation offsets. Retain the source citations and one evidence group for the bilingual order. Keep historical snapshots out of the current-reference retrieval view. Use the documented reference, translation and supplement relationships for future query routing and citations.

## Storage and resumability

The revised manifest uses 82.47 MiB of source PDFs. The V1 run used about 1.10 GiB for extraction, chunking, embeddings and checkpoints across 6,884 pages. The V2 estimate budgets 1 MiB per page, twice the source-plus-working estimate for simultaneous working and packaging copies, 10 GiB for setup and models, and 5 GiB of free reserve. The 33-PDF manifest fits in approximately 18.42 GiB on those assumptions. The larger readable shortlist would need about 38.54 GiB at once. The reported ENSIA session has 29.35 GiB free.

| Batch | Assets | Pages | Estimated required free space including setup and reserve |
| --- | ---: | ---: | ---: |
| Algerian and formulary sources | 6 | 535 | 16.12 GiB |
| Historical research | 4 | 70 | 15.14 GiB |
| International and contextual sources | 23 | 1,064 | 17.15 GiB |

Run batches sequentially and size future additions with the observed pilot high-water mark. After a successful batch, verify the returned archive and checksum before retiring its transient campus data under the approved retention arrangement. Keep resumable checkpoints on the same persistent volume until the return is verified. Record actual disk usage for tables, OCR diagnostics, and output packaging. Replan before proceeding when measured storage diverges. [Batch manifests and byte calculations](../../data/ingestion/v2/academic-revision/hpc-transfer-eligibility.json)

Use the existing `section_aware` configuration with 300/380/450 tokens and zero overlap and the V1 E5 tokenizer SHA-256 `0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39`. Process with pinned local `intfloat/multilingual-e5-small` revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, 384 dimensions, cosine, mean pooling, L2 normalization, `e5_passage_v1`, passage and query prefixes, and the non-truncating 512-token input limit. Require CUDA with CPU fallback disabled for the full run. Resume only against the same input identity, profile, code and settings. Regenerate dependent chunk outputs for a changed extraction snapshot. [Pinned model revision](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3)

## V2 staging and release

Keep the verified baseline dump and pre-batch V2 fingerprint available. Use an isolated rehearsal clone to validate atomic rollback and repeat loads. Verify every batch's approved PDF identities, page fidelity, chunk and citation-span round-trips, output hash and pinned model revision against an independent expected literal. Match returned asset keys to the local inventory before staging. Target only the isolated `medical_rag_v2_writer` on `127.0.0.1:5434/medical_rag_v2` after checking the server fingerprint. Compare every baseline fingerprint again after the merge. Avoid regenerating V1 embeddings and source artifacts, including when an added historical, translation or supplement asset links to a V1 work. The source and artifact audience remains private research. Commercial use, public redistribution, external embedding service uploads and unapproved clinical deployment are disabled. [V1 restore and verification](V2_BASELINE_RESTORE.md)
