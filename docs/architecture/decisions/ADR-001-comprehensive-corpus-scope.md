# MedQuery — ADR-001: Comprehensive categorized medical corpus

**Status:** Accepted by project owner (scope decision only)
**Decision date:** 2026-12-10
**Project:** MedQuery — supervised internal, non-commercial academic medical RAG
**Revision:** 1.0
**Implementation status:** Pending final eligibility reconciliation, extraction integration, and retrieval validation.

## 1. Decision and context

The project owner selected maximum corpus coverage (option A), approved selective vision-language model extraction, and subsequently approved the comprehensive categorized corpus option: **include all eligible and relevant clinical, educational, historical and supporting medical evidence, and differentiate their authority during retrieval.** This broadens the previous clinician-facing selection without relaxing academic authorization, evidence quality, clinical currency, provenance, or release controls.

The objective is a comprehensive, multilingual, retrieval-ready knowledge base for the Algerian healthcare context, rather than the maximum possible count of indexed files or an exhaustive study of extraction engines. The previously integrated corpus is retained and its valid outputs reused; incremental processing and targeted correction are preferred over full reprocessing. The categories are logical metadata distinctions within the existing PostgreSQL/pgvector infrastructure, not separate physical databases.

## 2. Empirical basis at the decision point

The raw inventory and database asset metadata were reconciled by exact SHA-256. The counts describe the supplied snapshot, not a live database audit or a final accepted corpus.

| Measure | Count |
|---|---:|
| Raw files with PDF extension | 646 |
| Unique PDF-extension assets by SHA-256 | 632 |
| Duplicate copies (additional paths) | 14 |
| Already integrated, matched unique PDF assets | 138 |
| Integrated asset hashes absent from raw inventory | 0 |
| Outstanding unique PDF-extension assets | 494 |
| Outstanding assets technically readable as PDFs | 489 |
| Outstanding files identified as non-PDF content | 5 |
| Observed pages among outstanding readable PDFs | 22,222 |
| Outstanding assets matched to source catalogues by hash | 387 |

The 494 outstanding records were matched to historical selection decisions. The following groups are **review queues**, not definitive evidence classifications or newly authorized inclusion counts.

| Historical decision reconciliation group | Assets | Observed pages | New treatment |
|---|---:|---:|---|
| Educational/contextual | 156 | 1,924 | Assess relevance and provenance; include suitable contextual evidence. |
| Previously outside scope | 128 | 4,170 | Reassess relevance under broadened scope; exclude genuinely irrelevant content. |
| Specific restriction reconciliation | 92 | 5,331 | Resolve actual operation-specific restrictions; do not treat license provenance alone as a blocker. |
| Companions and supplements | 59 | 1,195 | Link to parent/version; index distinct useful evidence. |
| Historical/archive | 40 | 5,214 | Retain distinct relevant editions with explicit currency labels. |
| Identity/currency | 10 | 3,447 | Establish publication identity and edition; hold unresolved authoritative claims. |
| Invalid/non-PDF | 5 | 0 | Keep acquisition evidence outside PDF extraction; recover legitimate replacement if appropriate. |
| Alternate/duplicate publication | 2 | 368 | Resolve substantive overlap and retain citation aliases. |
| Replacement review | 2 | 573 | Reconcile previous replacement decision with current source evidence. |
| **Total** | **494** | **22,222** | |

The five non-PDF files are the ESCMID `Download.pdf`, `Download_4.pdf`, `Download_5.pdf`, AAP `Subspecialty Advocacy Report.pdf`, and SPILF `Recommandations pour les voyageurs 2026.pdf`. The scope register reports HTML download evidence; the SPILF record also identifies an October 2026 replacement requiring scope clarification. Do not OCR these invalid files. Do not infer that all 489 readable assets will pass final relevance, duplication, and authorization checks.

## 3. Alternatives and rationale

| Factor | Strict clinical corpus | Comprehensive categorized corpus (accepted) |
|---|---|---|
| Medical/topic coverage | Strong for selected treatment guidance, narrower background and methodological coverage | Broader eligible specialty, education, evidence and historical coverage |
| Retrieval quality | Simpler authority control, less retrieval noise by default | More contextual evidence, but requires authority-aware filters and ranking |
| Clinical currency | Simpler exclusion of superseded editions | Retains history with explicit edition/currency safeguards |
| Citation completeness | May omit useful parent-linked supplementary material | Preserves evidence tables, methodological context and source relationships |
| Processing cost | Lower | Higher; mitigated by deduplication, cached artifacts and selective GPU routes |
| Academic utility | Focused guideline retrieval | Supports clinical research queries, conceptual explanations, historical comparison and traceability |

The chosen design addresses the user's preference for maximum relevant coverage without treating all evidence as equivalent. It also avoids losing medically useful content merely because a previous selection prioritized clinician-facing material. Increased processing and retrieval complexity are accepted trade-offs, but no unmeasured gain in retrieval accuracy is claimed. Those gains must be evaluated.

## 4. Evidence categories and retrieval behavior

The approved four categories describe the evidence's primary role. The implementation should preserve independent dimensions of source authority, publication currency, geography and extraction quality, so a historical official guideline or a supplement to a current guideline can retain all relevant attributes.

| Evidence role | Definition and examples | Intended retrieval behavior |
|---|---|---|
| Clinical | Therapeutic guidelines, treatment protocols, official directives and pharmaceutical references | Prioritize relevant, current, eligible authoritative sources for treatment-related research queries. Verify context, issuing authority, population, jurisdiction and edition. |
| Educational | Medical courses, explanatory materials and patient information | Retrieve for explanations and background; do not present these as equivalent to authoritative treatment recommendations. |
| Historical | Relevant older editions, withdrawn/superseded recommendations and archived evidence | Retrieve for historical or comparative questions. Exclude from default current-treatment evidence when superseded; make date/status explicit. |
| Supporting | Evidence tables, methods, figures, appendices and supplements | Link to parent publication and edition; use to substantiate claims where relevant, without assigning independent guideline authority merely because a supplement exists. |

These are intended rules, not an implemented retriever. A proposed metadata contract (field names subject to repository schema inspection) includes stable asset/version identifiers, SHA-256 and source aliases; title, publisher, source URL, language, publication/edition date, jurisdiction and target population when available; evidence role, authority class and currency status (`current`, `superseded`, `withdrawn`, `unknown`, where established); parent/version and relation type; authorization and operation-specific restrictions; extraction method/model version, page/region coordinates, quality/uncertainty status, and retrieval eligibility. Missing values remain unknown; unknown currency is not assumed current. Metadata should propagate to chunks and structured evidence without duplicating incompatible fields.

Retrieval should enforce positive research eligibility and query-appropriate filters before ranking; combine relevance with established authority, currency and applicability rather than using similarity alone; surface disagreements or insufficient current evidence instead of silently substituting historical/educational text for treatment guidance; and cite the actual evidence source and page. No fixed numerical authority weights have been chosen. A later retrieval evaluation should test such weights, if needed. Primary role and publication authority must not be conflated with OCR confidence or clinical validation.

## 5. Eligibility, provenance and safety boundaries

Follow `AGENTS.md`, `docs/ACADEMIC_ASSET_POLICY.md`, and the canonical `ingestion/academic_policy.py` contract. The standing owner/supervisor authorization covers designated assets for supervised internal non-commercial academic research. License status, copyright notices, and missing open/commercial redistribution grants remain provenance rather than automatic internal processing exclusions. Actual asset-specific restrictions, confidential/sensitive data, technical failures, relevance, identity and scientific reliability concerns require specific evidence and appropriate action. Respect the asset -> record/version -> batch precedence contract and positive `ProcessingDecision.eligible`; do not override a concrete restriction or explicit denial with batch authorization. Unknown/ambiguous prior exclusions require reconciliation, not automatic promotion.

The approved scope is **not** blanket HPC transfer, execution, database load, clinical release, public redistribution, commercial use, external model-service transfer or production deployment authorization. Each remains subject to the applicable gates. Preserve historical manifests, record previous/new decisions with reasons and evidence locators in a new revision, and retain aliases for exact duplicate bytes. Do not fabricate bibliographic data, parent links, clinical values or clinical currency. Unresolved evidence stays preserved in staging with an explicit reason and is not silently made retrieval-eligible. An internal academic corpus is not a clinically validated medical product.

## 6. Extraction and implementation implications

Reuse the existing native extraction, rotation, chunking, multilingual E5-small embeddings and database integration. Use GPU PaddleOCR for scanned content, selective Surya OCR for difficult text, native geometry plus Surya table recognition for table structure, and selective local VLM extraction for clinically meaningful diagrams or unresolved regions. These are previously approved engineering directions; exact VLM checkpoint, integration interfaces and thresholds remain implementation decisions. Avoid additional standalone multi-model experiments. Validate crop-to-page coordinates, table cell/header relationships, text fidelity and diagram grounding; record uncertainty rather than invent missing content. Use persistent model workers, batches, checkpoints and hash/config-keyed reuse to reduce overhead. Do not indiscriminately reprocess the 138 already matched assets; apply targeted corrections where justified.

## 7. Delivery gates and reportable metrics

1. Create a new versioned decision manifest for all 494 outstanding identities with evidence role, inclusion/hold/exclusion reason, source provenance, authorization and operation scopes. Document the five invalid acquisitions and any recovered replacement as new identities where applicable.
2. Extend the existing planner for all authorized collections. Implement the agreed extraction routes, policy gates and category metadata without overwriting uncommitted work or frozen evidence.
3. Run one representative integration test covering native, OCR, table, diagram/VLM and metadata/policy boundaries, including negative tests (superseded retrieval, unauthorized/held evidence, missing parent, invalid file and resume without duplicates). Run repository policy regression tests when changing enforcement; use the upgrade suite for SQL enforcement changes.
4. Process the final eligible manifest in resumable HPC batches. Reconcile assets/pages/chunks/embeddings, preserve unresolved evidence, and review the existing pharmaceutical records' research visibility through the established policy and quality gates.
5. Validate final release with actual accepted/held/excluded counts by category and reason, extraction completeness, uncertainty, citation traceability, database integrity and retrieval eligibility. Test authority-aware retrieval separately from extraction accuracy; distinguish internal research visibility from clinical/public release. Record the baseline, final counts and measured changes, not projected counts as outcomes.

Success means every outstanding identity has a traceable disposition; every eligible, relevant, unique asset is processed or has an explicit recoverable failure; no inappropriate authority or unauthorized retrieval is introduced; existing valid outputs are preserved; and the resulting corpus is reproducible. Neither zero extraction errors nor a specific final corpus size is claimed at this stage.

## 8. Report-ready methodology and justification

> The MedQuery corpus was designed using a comprehensive, categorized evidence strategy rather than a strictly clinician-facing selection. An initial SHA-256 reconciliation identified 632 unique PDF-extension assets from 646 local file paths, of which 138 matched previously integrated database assets. Among the 494 outstanding assets, 489 were technically readable PDFs comprising 22,222 observed pages, and five were invalid downloads. Historical selection decisions were retained and reconsidered under the expanded scope. The design distinguishes clinical, educational, historical and supporting evidence to improve the breadth of eligible medical knowledge while preserving source authority, edition, clinical currency and parent-publication relationships. For treatment-related retrieval, relevant current authoritative clinical evidence is intended to be prioritized, whereas educational, historical and supplementary content serves clearly identified contextual, comparative or supporting roles. The approach preserves academic authorization, source-level provenance and extraction uncertainty, and reuses existing processing outputs to limit unnecessary computation. Final corpus composition and retrieval performance are to be reported after implementation and validation; technical readability and academic processing eligibility do not establish clinical validity.

## 9. Evidence register and reproducibility

The following are the actual input snapshots used to document this decision. Preserve them with their SHA-256 digests in project evidence storage, not necessarily the Git repository if sensitive/large. The scope review is decision support, not an executable manifest. The policy text was inspected in the intake archive.

| Artifact | SHA-256 |
|---|---|
| `medquery_finalization_intake.zip` | `da77706164190a186dbd05f739568b9f66b87b29ba77e005eab41d28dd52cd74` |
| `medquery_corpus_preparation.zip` | `1427519162cd2912aac59b0747fdb645f96049ebddb8576ec4b3fd3b351e6e96` |
| `medquery_final_corpus_reconciliation.json` | `bf47772cb15193431012765efa843b40c0c8b9deea7b233889c1acd45f967f67` |
| `medquery_metadata_evidence.zip` | `62d397ae29c2f6844debd8e9b1fd451161c6e3232db93ea02c1a485926aa1606` |
| `medquery_final_scope_review.json` | `5e2b87df50f01fd981d17d51121e597888fe1897effd3fd66cc2bf34c569b8b7` |

Historical selection snapshot: `data/ingestion/v2/academic-policy-2026-12-04-audit2/pdf-delta-selection.json` (included in metadata evidence archive). Decision source: project owner's explicit acceptance of option A in the MedQuery project conversation on 2026-12-10. Scope review retains per-asset paths, digests, catalogue evidence and previous reasons. Counts rely on metadata and sample readability, not fresh full-content medical review. The exact implementation and retrieval behavior described here remain proposed until verified. Future substantive changes should be recorded in a superseding ADR rather than silently rewriting the accepted decision.
