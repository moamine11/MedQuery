# ADR-002 — Selective, GPU-assisted corpus extraction

Status: architecture approved by project owner; implementation in progress. This record does not claim production readiness or clinical validation.

## Objective and decision

Maximize relevant corpus coverage with a bounded preparation schedule. Reuse the existing authorized ingestion, SHA-256 snapshots, page checkpoints, section assembly, multilingual E5-small embeddings and PostgreSQL/pgvector integration. Preserve existing valid extraction and embeddings; selectively improve unresolved evidence. Run one representative end-to-end integration test before bulk processing, not additional standalone model competitions.

Native digital PDF extraction remains the default. Route weak native, garbled text, suspect text overlays and selected Arabic pages to PaddleOCR GPU, with Tesseract fallback/comparison when confidence is low, language is mixed or unknown, or Arabic native evidence requires comparison. Keep the legacy CPU path available when the GPU profile is not selected. Planned selective Surya OCR provides a complementary observation for difficult text. Planned Surya table recognition combines native geometry with explicit crop-to-page transforms; model cells and relationships remain candidates until reconciled. Planned local VLM processes clinically meaningful diagrams, algorithms and difficult regions only; preserve literal observed labels/relations with source anchors and uncertainty, never generated clinical advice. No external AI inference services are authorized. Exact VLM checkpoint and implementation remain pending.

## Empirical basis (previous project benchmark records)

The development reference comprised 50 pages from 23 PDFs and 1,314 scorable AI-transcribed items, not independent human ground truth. Exact item agreement: native 64.99%, Surya 62.18%, Paddle GPU 63.93%. Coverage: native 80.06%, Surya 86.99%, Paddle GPU 89.35%. The GPU Paddle run processed 50 pages in about 88 seconds elapsed; timing boundaries differ across engines. On the 265 sampled NLME cells, exact text agreement was 87.17% native, 92.45% Surya and 92.08% GPU Paddle. These development results support complementary routing, not clinical correctness or a guaranteed corpus-wide speedup. Surya table output contains crop-local cell geometry rather than validated source-page relationships; its structural accuracy has not been established. Earlier benchmark artifacts should be retained as primary evidence for report verification.

## Implementation increment 1 — persistent GPU OCR

The former isolated page worker disabled CUDA and spawned an optional CPU adapter for each page; that adapter initialized a model on each call. Retain CPU page isolation and resource limits. A separate same-user, private Unix-socket service uses the established Paddle GPU environment and predownloaded PP-OCRv5 models. A single model instance stays resident until the recognition language family changes; FR/ES share Latin recognition. Model directory hashes, package versions, settings and service source hash form the service identity, included in the extraction configuration fingerprint. Use an explicit GPU profile and require the service at initialization; no silent CPU mode at startup. The page adapter passes the physical page and verified snapshot path. The service validates geometry, pixel limits and identity and returns normalized displayed-page line boxes and confidence metadata. It does not establish authorization independently; the existing selection and snapshot boundary remains authoritative. Use a private socket directory and restrict the service to the run's data root. Do not expose the socket or source documents externally.

GPU inference is serialized to bound memory; CPU workers can overlap with it. Language-family changes reinitialize the model. Per-page client timeouts are bounded, but a timed-out GPU operation is not forcibly cancelled; stop and restart a stuck service before resuming. A service request failure is diagnostic and existing fallback may be used; review failure counts before release. The GPU profile disables legacy Docling temporarily pending table/VLM integration. Do not use this intermediate profile for bulk release yet.

## Safety and release gates

Do not relax existing critical OCR token, uncertain table and figure, authorization, or source integrity gates. A high OCR confidence is not evidence of medical correctness. Geometry and VLM observations are not automatically retrieval-eligible. Preserve unresolved evidence in staging, including clinical currency and authority categories defined by ADR-001. Existing pharmaceutical eligibility remains a separate release dependency. Do not conflate successful extraction with full evidence coverage.

## Validation status

Five targeted synthetic tests pass for line geometry, model reuse/language switching with a mocked GPU model, private socket transport, missing-service startup failure, and critical OCR review. These do not execute GPU inference. Full extraction regression and actual HPC integration remain pending. The next increments are selective Surya OCR/tables, local VLM, executable authorized selection, and one representative integrated test. No database migration or bulk processing is part of this increment.
