# What the corpus represents

MedQuery supports experiments in medical information retrieval across French, Arabic and English. A student can trace a passage to a page, inspect extraction evidence and compare international material with Algerian sources. A relevant result alone cannot establish which guidance applies to a patient.

TABLE
211 140 140
Unit|Amount|Interpretation
Processed PDF assets|481|Distinct byte hashes
Physical pages|21,113|One-based positions
Passages and vectors|40,378 each|Before filtering
Citation spans|293,459|Source intervals
Pharmaceutical rows|141,367|Separate observations

> Table 1. File counts, evidence units and registry observations use different denominators. The 22 workbooks are outside the PDF count.

**What changed at release

The source ledger partitions 632 PDF identities into 481 processed, 85 outside the selected scope, 18 earlier language exclusions and 48 deferred. The last group remains unprocessed. Every processed PDF has a matching local source hash. Within the baseline, 138 assets map to 136 documents. New records use collection and record identifiers. The 479 combined keys are a catalogue measure because different records may describe related editions of a work.

**Local relevance

The Algerian Ministry of Health, Journal Officiel and pharmaceutical authorities supply local context. Other sources include the Haute Autorité de Santé, WHO, NICE and specialty societies. International guidance may describe different referral pathways, licensed indications or availability. Filter or rerank by jurisdiction and population before interpreting disagreement. Store the issuer, date and evidence role with each answer.

**Recommended starting point

Use the research view to test retrieval. Use the review queue to study extraction and the observation audit for structured data quality. Keep the original physical page and source hash in every experiment so results can be independently checked.

# Coverage and authority

CHART
English|{language.en}
French|{language.fr}
Arabic|{language.ar}
Unresolved or mixed|920
Other tags|390

> Figure 1. Input passages by stored language tag, out of 40,378. Tags describe source metadata and can miss switches within a paragraph.

**Evidence roles

TABLE
210 120 161
Recorded role|PDF assets|Interpretation
Clinical candidate|{evidence_role.clinical_candidate}|Review applicability
Supporting|{evidence_role.supporting}|Supply context
Educational|{evidence_role.educational}|Explain concepts
Historical|{evidence_role.historical}|Compare editions
Administrative|{evidence_role.administrative}|Check local scope

> Table 2. The baseline mapping uses ingestion classifications. Imported profiles retain their recorded roles. Clinical currency remains unverified.

French contributes substantially to access to local material. Arabic makes up about five percent of the initial passages. A pooled retrieval metric will mostly describe the two larger languages. Report each language separately, including the language of the query and the language of the cited source.

The source inventory includes 331 therapeutic guidelines, 109 treatment protocol files, 31 clinical protocols or directives and 10 formulary PDFs. Of 481 assets, 46 carry an explicit DZ issuer country code. Another 390 lack issuer country metadata, so this count understates possible local coverage.

Specialty tags cover only 79 PDFs. Cardiology has nine, endocrinology and psychiatry six each, and oncology three. With 402 unknowns these labels describe catalogue completeness as much as subject balance. Missing values stay unknown. Historical records and administrative context stay available for inspection outside default search.

# From source bytes to evidence

FLOW
Source hash and policy|Version and page inventory
PDF geometry and rotation|Native text and layout probes
Usable native lines|Weak layer or scan|Table or figure
Keep native text|Compare OCR|Propose regions
Order blocks and map offsets|Hold unresolved structures
Accepted prose and spans|Review evidence and coordinates
Local E5 encoding|Structured research storage

> Figure 2. Branches can coexist on a page. The right-hand structural path supplies evidence for review and cannot inject a visual transcription into search.

**Preprocessing and routing

Each processing run uses source identity, profile and engine information for reproducibility. PyMuPDF provides physical dimensions, crop boxes, display transforms, characters and lines. Orientation handling compares rotated line geometry. Probes consider image area, letter counts, garbling, suspected overlays, column boundaries and grid evidence. A weak text layer can contain plausible words in the wrong order.

The extractor keeps usable native lines to preserve character positions. A missing native result can trigger Poppler. For weak or suspicious text the pipeline can rasterize the page for OCR. The visual profile requests 288 dpi. Large pages can use a lower resolution bounded by the pixel budget, which may make small labels harder to read.

**Execution model

The runner schedules independent page subprocesses with time and memory limits. Persistent local GPU services reuse loaded models. Page checkpoints bind the source, context and configuration. A narrow opt-in recovery path checks earlier fingerprints. Embedding can resume independently after extraction. The release combines different profiles and does not assume identical hardware, worker counts or fallback availability.

# Text selection and reading order

**Why one engine is insufficient

Native text often preserves exact punctuation. A scanned sheet may have no usable text layer. An invisible overlay can be present yet unusable for Arabic. OCR adds recognition uncertainty and cannot restore a missing cell relationship. Selection is therefore conditional on a page's routing and available candidates.

CHART
Native|{method.native}
PaddleOCR|{method.paddle}
Tesseract|{method.tesseract}

> Figure 3. Pages selecting three principal text candidates. Candidate attempts and region-level visual analysis have different denominators.

**Comparison and fallback

In GPU-enabled profiles PaddleOCR can supply selected text on weak, garbled or suspect pages when confidence and language checks pass. Tesseract provides comparison or fallback, including language packs for Arabic, French and English. The Arabic route checks suspicious glyphs, mixed scripts and disagreement. Depending on the profile, Poppler supplies another text-layer reading.

Surya 0.17.0 can propose another OCR reading when candidates disagree or confidence is low. It also supports layout detection and table recognition. A proposed reading need not become the selected text. Compare candidate keys and review codes before attributing a passage to a recognizer.

**Order is part of meaning

A heading can accidentally attach to a neighboring column. A line of doses can follow the wrong drug name. The pipeline uses line boxes, column geometry, language direction, continuity groups and section anchors. R1 holds passages touching explicit page-wide order or suspect-layer warnings. A local figure warning elsewhere on a page leaves independently accepted prose eligible for span checks.

> Implementation entry points are ingestion/extraction/page.py, rotation.py, layout.py and the GPU service modules. Frozen profiles are configuration examples, not universal settings.

# Tables, figures and algorithms

**Evidence retained in the page record

TABLE
302 189
Structural indicator|Count
Table regions|{structured.tables}
Figure regions|{structured.figures}
Cells across grid proposals|{structured.candidate_cells}
Pages contributing despite review|{mixed.review_pages_contributing}

> Table 3. Regions may be fragments or alternate proposals. Cell counts sum across candidates. They cannot be interpreted as unique verified clinical facts.

**Geometry before interpretation

Native grid detection can provide cell boxes for ruled digital tables. The native finder may return no result. That condition now raises a controlled extraction error. Raster proposals and anchored table experiments use line geometry, nearby headings and captions to locate candidate regions. Cell evidence can bind tokens to boxes, but merged columns, multirow headers, footnotes and continuation pages still need independent verification.

The older extraction stack includes Docling experiments. The later visual profile disables Docling and uses selective Surya structure analysis. Table and figure records retain coordinate references and diagnostic information. A correctly recognized number can still belong to another age range or unit.

**Local vision-language proposals

Qwen3-VL-4B-Instruct receives selected figure regions, uncertain tables or unresolved pages. The visual profile limits work to two regions per page and records deferred regions. Parsed visual candidates remain separate from normalized prose. A branch label, arrow direction or exception in a flowchart can reverse a decision. Use the model output to propose nodes and edges for review. No graph in this release is certified as a decision procedure.

> Start with corpus.structured, the visual_candidates object in page payloads and ingestion/extraction/visual_routing.py. Original full candidate logs remain in the controlled processing archive.

# Passage construction and vectors

**Preserving a citation through normalization

The chunker accepts extracted paragraphs, headings and list items with valid geometry and continuity. It maps normalized ranges back to the original page text. Oversized blocks can split at sentence and word boundaries. Section-aware packing retains heading context and breaks across held material. Very short passages can remain when a boundary prevents safe merging.

TABLE
201 92 97 101
Length measure|Median|95th pct.|Maximum
Characters|{characters.median}|{characters.p95}|{characters.max}
Stored chunk tokens|{tokens.median}|{tokens.p95}|{tokens.max}

> Table 4. All 40,378 passages. Token counts describe stored chunk content. Model inputs also include formatting and special tokens.

**Citation example using synthetic text

In the synthetic string “Alpha beta”, the half-open interval [6, 10) identifies “beta”. PostgreSQL substring starts at 7 with length 4. Use Unicode code points in the page source, never byte offsets in the PDF. Include asset SHA-256, physical page, bounding box, span number and printed page label when known. A normalized passage can contain several disjoint spans.

**Vector contract

The pinned intfloat/multilingual-e5-small revision is 614241f622f53c4eeff9890bdc4f31cfecc418b3. Prefix passages with “passage: ” and queries with “query: ”. The local encoder uses masked mean pooling, L2 normalization and 384 dimensions. The model budget is 512 tokens. R1 retains stored vectors and checks the passage input digest, model fingerprint, dimensions and norm. Cosine similarity ranks candidates within the requested language.

Re-embed changed text under a new revision. Never apply a spelling correction to a stored passage without regenerating its input digest, vector and citation mapping.

# Filtering and duplicate handling

CHART
Distinct research hits|{outcome.research}
Review|{outcome.review}
Citation aliases|{outcome.alias}
Language exclusions|{outcome.excluded}

> Figure 4. Mutually exclusive passage outcomes. The first and third rows form the same research lane. An alias adds a source citation to a result.

**From metadata to a research decision

An eligible source must match its inventory, page sequence and model. A passage must have accepted blocks and valid span geometry. R1 reconstructs normalized text using the source maps. Other language tags are excluded. Multilingual and unknown tags stay under review. A script check catches some contradictions, but cannot tell French from English.

Single-word fragments, standalone headings and explicit bibliography sections also stay in review. Automatic holds include numerical dose patterns, explicit table or figure references, sensitive OCR, historical context, companion filenames and unresolved reading order. A flagged dose may be perfectly transcribed. Conversely, spelled-out numbers and drug substitutions can evade pattern matching. The {reasons.quantity_or_dose} quantity or dose matches and {reasons.page_order_or_layer} page-level order or layer matches overlap. Summing reason counts would count some passages twice.

**Exact text versus related evidence

Across all passages, {duplicates.unique_exact} distinct strings remain. Exactly {duplicates.shared_exact} strings occur in both the baseline and imported material. Folding case and spaces leaves {duplicates.unique_case_space} keys. The latter calculation is diagnostic only. Among accepted passages, the first exact-text representative in stable layer and source-hash order receives a result slot. No publisher priority is implied. Join on digest to recover other eligible sources.

**How to interpret coverage

Of 481 PDFs, {asset_outcome.research} contribute a distinct result, {asset_outcome.review} reach review at best, {asset_outcome.excluded} have only excluded passages and {asset_outcome.uncited} have no passages. A file with no chunk can still contain useful images or tables for future review.

# The pharmaceutical collection

Structured records come from 22 workbooks with 74 completed sections. A row is a dated observation when date evidence exists. The same presentation can appear in several registries or be affected by several administrative events. Retaining the event history prevents a later withdrawal from disappearing during deduplication.

TABLE
303 188
Observation indicator|Rows or keys
Original rows, all unresolved|{pharma.rows}
Missing DCI name|{pharma.missing_dci_name}
Missing brand|{pharma.missing_brand_name}
Missing form|{pharma.missing_form}
No recorded strength|{pharma.missing_strength}
Nonempty strength outside grammar|{pharma.unparsed_strength}
Simple parsed strength|85,709
Repeated complete search tuples beyond first|{pharma.repeated_keys}

> Table 5. Missing fields may co-occur. A tuple uses normalized DCI, brand, form and strength. Repeated tuples do not establish duplicate registrations.

**Normalization without entity inference

DCI is the international nonproprietary ingredient name. The importer preserves the original cell representations and field locations. Unicode NFC, case folding and whitespace collapse create lookup keys. A full-match grammar reads decimal commas and simple unit denominators. The synthetic value “2,50 mg/ml” has the search key “2.5 mg/ml”. No mass-to-volume conversion is implied. Across the collection, {pharma.variant_strength_keys} strength keys have multiple source spellings.

**What a lookup means

Match the normalized ingredient exactly. Read status, date, workbook and row together. The source records include {pharma.states.withdrawn} withdrawals and {pharma.states.suspended} suspensions. Different sheets can disagree or refer to separate editions. Preserve ambiguous combinations as written. No observation was promoted to approved pharmaceutical evidence. Use this dataset for reconciliation studies before integrating its contents into answers.

# Storage and access paths

FLOW
Asset SHA and version metadata|Workbook SHA and batch
Page → blocks and source offsets|Sheet → headers and mapping
Passage → spans → physical page|Observation → row and cells
Vector and decision|Search keys and issue flags
Research and citation views|Restricted observation audit

> Figure 5. Logical relationships in the corpus schema. Repeated structures live inside JSONB payloads. The vector column uses pgvector. The two paths share an asset policy check.

**A consistent snapshot

The restore package loads the project migrations into an empty database, then creates the isolated corpus schema. JSONL is both the portable representation and the PostgreSQL COPY input. This avoids shipping a second copy of the medical text. Page records contain blocks, normalization maps, table and figure proposals, visual candidates and review issues. Unselected raw OCR alternatives remain in the source archive.

**Choosing the right interface

TABLE
185 306
SQL interface|Intended use
corpus.documents|Issuer, title, role, currency and source identity
corpus.research|Unique passages, spans and vector search
corpus.citations|All accepted citations by text digest
corpus.review_queue|Held passage identifiers and reasons
corpus.structured|Blocks, tables, figures and issue records
corpus.observation_audit|Restricted unresolved workbook observations

> Table 6. The raw tables also retain excluded material. Grant access by task. Avoid using the raw chunk table as a retrieval index.

A canonical result carries its own authority label. A second citation with the same wording can have a different role. Retrieve all citations before counting independent support. Version and source links are available in the private asset payload. The medical_rag publication views stay separate.

# Evidence checks on source files

A local comparison reopened a small stratified sample of hash-matched PDFs. For each group the script selects the first qualifying page per asset in hash order, up to eight assets. Groups can overlap. It checks the original page count and compares the selected source text with PyMuPDF plain text after Unicode compatibility normalization, case folding and word tokenization.

TABLE
189 75 112 115
Sample|Pages|Same order|Digit changes
Native text|{samples.native.sample}|{samples.native.identical_sequence}|{samples.native.different_numbers}
Arabic OCR|{samples.arabic_ocr.sample}|{samples.arabic_ocr.identical_sequence}|{samples.arabic_ocr.different_numbers}
Order review|{samples.order.sample}|{samples.order.identical_sequence}|{samples.order.different_numbers}
Table region|{samples.table.sample}|{samples.table.identical_sequence}|{samples.table.different_numbers}
Figure region|{samples.figure.sample}|{samples.figure.identical_sequence}|{samples.figure.different_numbers}
Text mentioning mg|{samples.mg.sample}|{samples.mg.identical_sequence}|{samples.mg.different_numbers}
PDF rotation|{samples.rotated.sample}|{samples.rotated.identical_sequence}|{samples.rotated.different_numbers}

> Table 7. Same order requires identical word sequences. Digit changes count pages whose sequence of digit runs differs. Text-layer differences cannot establish which reading is correct.

**Why the comparison matters

The eight native samples shared all 2,660 selected tokens with the text layer when order was ignored, yet two sequences differed. Word overlap can conceal a layout error. Among the eight Arabic OCR pages, only 153 of 506 selected tokens matched by multiset intersection. The text layer itself can be degraded. The comparison signals a priority for bilingual inspection and cannot estimate character error rate.

Seven table-region pages had identical sequences. A flattened sequence cannot tell whether a value belongs to the correct row or column. Similarly, detecting a figure cannot establish which arrow leads to which branch. No human reference graph, independently labelled cell set or adjudicated clinical answer set was available for this check.

> Reproduce with scripts/sample_sources.py and the authorized build workspace. The aggregate measurements include group sizes and exact token-overlap counts.

# Retrieval and integrity tests

Three short queries used the pinned offline CPU encoder and exact cosine ranking within language. Each test required five distinct passages with citation spans. The lexical check searched the case-folded passage for a fixed substring. Its purpose is to spot obvious retrieval problems, including empty results, repeated hits and missing provenance.

TABLE
182 98 93 118
Topic and language|Cited hits|Stem hits|Top cosine
Hypertension, Arabic|{evaluation.ar.cited} / 5|{evaluation.ar.matches} / 5|{evaluation.ar.top}
Hypertension, French|{evaluation.fr.cited} / 5|{evaluation.fr.matches} / 5|{evaluation.fr.top}
Diabetes, English|{evaluation.en.cited} / 5|{evaluation.en.matches} / 5|{evaluation.en.top}

> Table 8. The file scripts/research.py contains exact queries and stems. These values measure behavior on three probes. They cannot establish clinical relevance, precision or recall.

**How much is searchable

CHART
French|{research_languages.fr}
English|{research_languages.en}
Arabic|{research_languages.ar}

> Figure 6. Distinct results by tag after filtering and exact deduplication. Arabic is especially exposed to OCR, evidence-role and context holds.

**Integrity checks

The handover audit matched 1,087 file entries, including 761 receipt-bound paths. The baseline matched the database on page text, span offsets, formatted input hashes and float32 vectors. All imported vectors met the pinned fingerprint and norm checks. The final research groups expose {spans.research} representative spans and {spans.alias} additional alias spans.

The ingredient probe returned {evaluation.lookup} unresolved rows with field locations after a case and whitespace variation. The integration checks exercise denials, aliases and clinical isolation. Synthetic tests exercise extraction failure paths, normalization and database upgrades. GPU performance, medical accuracy and clinical decisions were outside this evaluation.

# Where retrieval can mislead

**Arabic coverage is the first constraint

Only {research_languages.ar} distinct Arabic passages survive the current rules. The review set contains 1,884 Arabic passages after the final fragment and bibliography checks. Low coverage may cause the nearest vector to retrieve an unrelated topic. Test abstention and explicit language fallback. An answer translated from another language must cite the actual source language.

**Boundaries and citations

Filtering can separate a valid sentence from an essential exception. A box or a correct substring is evidence of location. It cannot establish whether the section applies to adults, children or another population. Inspect the source page and section before treating an isolated result as support. Exact-text suppression also hides frequency. Use alias provenance to distinguish independent issuers from repeated material.

**Numbers and structure

The pipeline recorded {reviews.critical_token_disagreement} critical-token disagreement issues and {reviews.ocr_critical_text_requires_source_check} OCR critical-text checks. Multiple issues may refer to one page. Decimal separators, superscripts, similar drug names, ranges and negation can be wrong even when surrounding words are readable. The dose screen does not resolve those issues. It can also hold benign discussions.

**Source coverage and currency

The catalogue records {edition.present} editions and lacks edition labels for {edition.absent} PDFs. The baseline includes dates from 1998 to 2026. Imported top-level publication dates remain incomplete. Review the underlying catalogue before applying a recency boost. Do not assume that a newer document supersedes a different jurisdiction or population.

**Limits of semantic retrieval

A dense model can conflate similar ingredients, miss rare acronyms or favor a broadly similar educational paragraph over a narrow local directive. Never infer a current registered product from scores. Only one Arabic top-five passage contained the probe stem, versus five each in English and French. This warrants a larger assessment before setting any similarity threshold.

# Next experiments for the team

**Arabic OCR and layout

Start with Arabic comparison routes and held disagreement codes in corpus.structured. Pair the same bounding boxes across the native and OCR candidates in the private archive. Ask bilingual reviewers to transcribe a stratified sample including rotated pages. Compare character error rate, drug-term exact match, digit preservation and the order of neighboring blocks. Separate recognition errors from column-order errors.

**Tables and dose relationships

Sample competing grid candidates from ingestion/extraction/cell_evidence.py and anchored_tables.py. Label row-header, column-header and unit links on a small set of continued tables. Compare geometry-only anchors with layout-aware reconstruction. Report relation precision and recall, exact amount-plus-unit agreement and abstention on merged or missing headers.

**Clinical algorithms

Select figures with unverified visual candidates. Annotate branch direction, condition, exception and terminal action. Score node and edge agreement separately, then count complete paths reconstructed without a reversed decision. Keep generated graphs in an experimental schema until independently checked.

**Retrieval and duplication

Use corpus.citations to group aliases before splitting train and test sources. Compare exact cosine with lexical search on rare terms, reciprocal-rank fusion and a local multilingual reranker. Create answerable and unanswerable Arabic, French and English questions. Measure recall at five, reciprocal rank, citation support and false answers by language and jurisdiction. Include distractors differing only by a decimal, negation or edition.

**Pharmaceutical linkage

Start with variant strengths and conflicting status histories in corpus.observation_audit. Compare conservative exact keys with candidate linking by ingredient, form, holder and registration. Validate against reviewed pairs from distinct workbooks. Report false merges separately from missed matches and track unresolved combinations. Use a date-aware split to expose stale-status errors.

# Practical research workflow

**Restore and inspect

Verify the private archive checksum, extract to a controlled directory and follow FORMAT.md. The importer requires an empty pgvector database in a dedicated container. Its SQL checks validate row counts, passage hashes and link coverage. Run the integration fixture in the restored environment. Use the repository for the Python commands below.

    python -m scripts.research mq-study --evaluate
    python -m scripts.research mq-study --language fr --search diabète
    python -m scripts.research mq-study --audit-dci paracetamol

**Trace a result

    SELECT language, count(*) FROM corpus.research GROUP BY 1;
    SELECT id, sha, evidence_role, spans FROM corpus.research
    WHERE language='ar' ORDER BY id LIMIT 3;

Select the representative digest and expand corpus.citations to retrieve each provenance link. Match sha and physical_page to corpus.pages. FORMAT.md includes a complete substring query. Store the result ID, digest, corpus revision and source offsets alongside evaluation judgments.

**Extend without disturbing the reference

Keep R1 immutable. Create a separate experiment schema keyed by original chunk ID and model revision. For example, attach a lexical score or candidate rerank to each result and compare against the same exact cosine query. Log any changed scope filters and the number of eligible candidates in each language.

**Reproduce the analysis

The editable report and measurements are in docs/reports. The renderer reads aggregate statistics without opening private sources. The build guide records the database snapshot, validation scripts, quality decisions, sampling method and packaging commands. The repository includes the isolated test harness and synthetic fixtures for development without a private handover.

> Primary evidence for this report comes from the local R1 inventory, the PostgreSQL staging snapshot, the frozen processing receipts and the deterministic source and retrieval checks. For field meanings see FORMAT.md and database/release.sql.
