# V2 Phase 1 candidate resolution

This report records the historical selection. Use the [academic selection revision](V2_ACADEMIC_SELECTION.md) for the current manifest and roadmap.

**Reviewed 1 December 2026.** The frozen intake audit supplied the file and workbook observations, and the [Phase 0 restore report](V2_BASELINE_RESTORE.md) supplied the baseline. Every one of the 356 audited local files has a disposition. Phase 1 authorized a private, local PDF extraction and embedding scope. Database staging and clinical publication require their later phase gates.

## Selections

| Deliverable | Coverage |
| --- | --- |
| [Candidate dispositions](../../data/ingestion/v2/phase1/candidate-disposition.jsonl) | 356 files with evidence locators, disposition reasons, use-specific rights and reconciliation links |
| [Canonical metadata](../../data/ingestion/v2/phase1/pharmaceutical_formularies.canonical.jsonl) and [professional metadata](../../data/ingestion/v2/phase1/therapeutic_guidelines.canonical.jsonl) | 332 PDF-path records, with corresponding pipeline inventory JSONL files. The five HTML responses with PDF suffixes and 48 encrypted PDFs are marked invalid for PDF intake. |
| [PDF delta selection](../../data/ingestion/v2/phase1/pdf-delta-selection.json) | Three assets and 150 physical pages. French Algerian essential medicines order, WHO 24th model list and WHO 10th children’s model list. |
| [PDF pilot selection](../../data/ingestion/v2/phase1/pdf-pilot-selection.json) | Four assets and 17 sampled physical pages. Arabic comparison and English diagnostic prose are pilot-only. |
| [Workbook inventory](../../data/ingestion/v2/phase1/pharma-workbook-inventory.jsonl) and [structured selection](../../data/ingestion/v2/phase1/pharma-workbook-selection.json) | 22 workbooks, 74 sheets and 141,367 record-like source rows. Five workbooks and 10 sheets are planned for the structured pilot. All workbook execution is held. |

The Phase 1 inventories use the existing `pharmaceutical_formularies` and `therapeutic_guidelines` categories. The professional harvest folder is a separate source root for the latter. The V1 manifests and root mappings are preserved. The PDF manifests are the repository’s extraction-selection format. The structured manifest is a Phase 3 input specification and has an empty executable list.

## Publisher and rights decisions

- The Ministry’s French and Arabic indexes list Order 21 of 8 October 2026. The signed and stamped local front matter matches the date, order number, subject and issuer. Article 1 incorporates the annex. Article 11 of Ordonnance 03-05 supplies the local rights basis for the order, its annex and its official language rendition. Direct download byte identity, the Gazette publication date and legal effective date remain unverified. Use the French asset as the delta representative and the Arabic asset to validate mixed-script extraction. The two annexes share French table evidence on sampled pages. Full equivalence remains a Phase 2 check. [French Ministry index](https://www.miph.gov.dz/fr/textes-juridiques/arretes/) · [Arabic Ministry index](https://miph.gov.dz/%D8%A7%D9%84%D9%86%D8%B5%D9%88%D8%B5-%D8%A7%D9%84%D9%82%D8%A7%D9%86%D9%88%D9%86%D9%8A%D8%A9-%D9%88-%D8%A7%D9%84%D8%AA%D8%B4%D8%B1%D9%8A%D8%B9%D9%8A%D8%A9/arretes/) · [Ordonnance 03-05](https://www.wipo.int/wipolex/fr/legislation/details/1194)
- WHO’s publication records and the local imprint identify B09474 and B09475, issued 5 September 2025. The general-list PDF has two additional physical pages containing its 20 October 2025 corrigenda. Its PDF metadata title still names the older edition. The IRIS download returned HTTP 403 from this environment, so verification rests on the publication record and imprint. The children’s list covers children up to and including age 12. For the private academic pilot, CC BY-NC-SA 3.0 IGO permits extracting and embedding WHO-owned content locally under the noncommercial terms. Distribution of the original requires attribution and third-party clearance where applicable. Distribution of adapted outputs also requires equivalent ShareAlike terms. Avoid logo reuse and preserve attribution and edition on citations. Treat international model-list membership and listed presentations as distinct from Algerian legal status. [General list](https://www.who.int/publications/i/item/B09474) · [Children’s list](https://www.who.int/publications/i/item/B09475) · [WHO copyright policy](https://www.who.int/about/policies/publishing/copyright)
- IDSA’s 2026 Part 1 publisher record and exact publisher PDF identify the executive summary and its numbered manuscripts and supplements. The publisher requires written permission for software incorporation and redistribution. The summary and its companions are held. SIGN 155’s exact publisher-hosted PDF identifies the May 2026 revision. Its notice permits attributed, noncommercial redistribution of the unchanged document and expressly cautions against transformation. Project processing was left unresolved for SIGN. [IDSA publication and permissions](https://www.idsociety.org/practice-guideline/staphylococcus-aureus-bacteremia/) · [SIGN 155 publisher PDF](https://www.sign.ac.uk/media/2408/sign-155-migraine-2026-update-002.pdf)
- The replacement is Jordan et al.’s 2023 diagnostic-definition consensus in *Blood Pressure*. The repository copy matches the ESH distribution copy by SHA-256 and its CC BY 4.0 notice matches the version-of-record deposit. Local extraction and embedding are permitted with attribution. Article and adapted-output redistribution are permitted under the licence terms. Its pilot role is limited to diagnostic prose and citation fidelity. The later ESH assessment and management statement is linked as related guidance. [Version of record](https://www.tandfonline.com/doi/full/10.1080/08037051.2022.2161871) · [Publisher metadata deposit](https://api.crossref.org/works/10.1080/08037051.2022.2161871) · [2024 ESH statement](https://doi.org/10.1097/HJH.0000000000003704)
- The Ministry lists the nomenclature, status series and annual registrations. The workbook editions and dates are recorded from the frozen sheet mastheads. Exact publisher file URLs and local-byte equivalence were not established. The official-act exception was applied to the essential medicines order. Its applicability to a compiled spreadsheet, structured reuse and distribution needs separate evidence. The workbook rights decisions remain unresolved. [Nomenclature index](https://www.miph.gov.dz/fr/nomenclature-nationale-des-produits-pharmaceutiques/) · [Ministry publication hub](https://www.miph.gov.dz/fr/unisip-2/) · [Publication guidance](https://www.miph.gov.dz/fr/lignes-directrices/)

The disposition manifest records local extraction, local embedding, external embedding, RAG retrieval, original-file team distribution and derivative team distribution independently. The existing canonical `use_status` field governs retrieval and therefore remains `unknown` for the selected PDFs. The private processing decisions are in `adapter_context.use_permissions` and the executable manifest’s `v2_rights`. All authoritative retrieval and treatment-guidance flags remain false. Asset-specific or jurisdiction-specific clearance gaps appear in the disposition even when a source is publicly accessible.

## PDF pilot

All page numbers are 1-based physical locators. The proposed sample was confirmed for French and Arabic. The WHO sample was expanded to cover both corrigenda pages. The prose candidate was replaced.

| Candidate | Physical pages | Acceptance criteria |
| --- | --- | --- |
| `DZ-NLME-FR.pdf` | 1–4 | Match the order date, number, articles and signature block. Review 42 medicine rows on p3 and 59 on p4 across the 42→43 boundary. Preserve DCI code and text, form, strength, punctuation, units, wraps and chapter headings. Keep stamps out of fields. |
| `DZ-NLME-AR.pdf` | 1–4 | Apply the same cell and page-boundary checks. Verify Arabic RTL, mixed-script order, both version locators and any divergent readings. Compare the complete annex before establishing cross-language equivalence for retrieval. |
| `WHO-EML-24.pdf` | 1–4, 8, 16 | Establish title, licence, attribution and DOI. Preserve separate printed-page references for the corrigenda and resolve edited entries to their source locations. Verify list hierarchy, columns, footnotes and formulation qualifiers on p8 and p16. Exclude protected logo regions and uncleared third-party material. |
| Jordan et al. diagnostic consensus | 1–3 | Reconstruct two-column reading order. Validate numeric conditions, comparison operators, units, timings, headers and attributed passages in the source. Distinguish article metadata and references from main prose. |

For every sample, require matching asset hash and page count, source-text slices that round-trip from each citation offset, valid physical pages and normalized bounding boxes, consistent text ordering, and zero unreviewed discrepancies in critical fields. Keep unresolved rows, spans and tables out of query output. Record extractor configuration, local engine versions, model revision and checkpoint fingerprint. The structured table path must preserve page and cell evidence. A prose-only extraction pass does not validate table facts.

The pilot JSON contains the exact native CLI arguments under `v2_extract_args`. Phase 2 can use them with `python -m ingestion extract`. The selector was exercised with those page filters during Phase 1. Omitting the filters would select whole PDFs. Both PDF manifests are for extraction, and the V2 scope marker is descriptive metadata. The staging gate belongs to Phase 4.

## Structured pilot

| Workbook | Audited sheets | Expected record-like rows |
| --- | --- | --- |
| October 2026 nomenclature | Main, temporary suspension, non-renewal, withdrawal | 5,397 / 87 / 1,490 / 2,679 |
| August 2025 standalone lists | Non-renewal and withdrawal, one sheet in each workbook | 1,515 / 2,681 |
| 2025 annual registrations | `2025` | 229 |
| August 2026 nomenclature | Main, non-renewal, withdrawal | 5,425 / 1,491 / 2,679 |

After clearance, align the import to the recorded worksheet names, header rows and column letters. Preserve leading zeroes, raw cell types and text, variant strengths and units, dates, repeating identifiers and conflicting status assertions. The October main sheet shares one registration identifier with the suspension sheet and another with the withdrawal sheet. Keep the underlying observations independently citable and defer status inference until the overlaps are resolved. The October non-renewal masthead says 1,491 while the audit found 1,490 record-like rows. The July 2025 workbook’s main tab says June. Keep both discrepancies in the validation record. Defer the 2022 observatory. Its global and specialty sheets offer alternate locators for the same normalized fact set. Phase 3 requires exact cell round-trips, per-sheet row balance, transaction rollback, idempotent retry and concurrency checks.

## Reconciliation and validation

- Compared V2 SHA-256 values with the V1 raw roots, intake observations, canonical inputs, audit inventory, final selection and held/transfer/sharing inventories. The V1-selected KDIGO 2026 anemia full guideline and the V1-held encrypted GINA file match exactly and are excluded from the delta. Two new exact-duplicate pairs are also recorded, the KDIGO 2012 AKI guideline copies and IDSA histoplasmosis Table 3 copies. Companions, translations, alternate renditions and edition relationships are retained independently of selection.
- Executed the existing reconciliation logic with both roots’ `therapeutic_guidelines` records in memory. The candidate review also records publisher-verified companion links, candidate translations, historical works and draft updates. The live V2 registry check covers issuer upsert fields, document and revision keys, portable asset paths against V1 manifests, and verified identifiers. There are no unexplained executable collisions. Candidate relationships that need further research remain visible in the reconciliation output.
- Rehashed all 356 audited files. Checked all 319 professional acquisition endpoints and compared 85 prioritized network copies byte-for-byte. An endpoint response verifies reachability. A byte match verifies the acquired rendition. Publisher identity, edition and rights are separately evidenced so those checks do not promote an unresolved candidate.
- Validated 332 canonical PDF-path records and 22 workbook metadata records with the existing metadata validator. The native PDF builder, selector and file verifier confirmed sizes, hashes, pages, unique asset keys and complete required bundles. Workbook validation checked file/profile identity, unique record IDs, 74 named sheets with header and row-count coverage and resolvable relationship targets. [Validation summary](../../data/ingestion/v2/phase1/validation.json)
- Confirmed the restored V2 counters, permissions, model, schema, sequence positions and all 155,133 row fingerprints against Phase 0. No extraction pipeline, embedding job or database writer ran during Phase 1. [Baseline check](../../data/ingestion/v2/phase1/baseline-validation.json)

The publication metadata of held assets varies in completeness. The manifests distinguish exact publisher matches, publisher-family leads, missing edition or effective dates, and rights notices that need project-specific clearance. Rights and source clearances for those held assets are still open.

Generated evidence lives under the repository’s ignored `data/ingestion/v2/phase1/` tree. The [generator](resolve_v2_candidates.py) can rebuild and validate the manifests from the frozen audit, the local source files and the captured review inputs in that directory.

```bash
PYTHONPATH=. .venv/bin/python docs/ingestion/resolve_v2_candidates.py \
  --audit /home/amine/Desktop/medical-rag-v2-audit-2026-12-01 \
  --output data/ingestion/v2/phase1
```
