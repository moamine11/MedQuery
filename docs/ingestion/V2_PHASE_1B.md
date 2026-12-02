# V2 Phase 1B candidate resolution

This report records the historical selection. Use the [academic selection revision](V2_ACADEMIC_SELECTION.md) for the current manifest and roadmap.

Reviewed 1 December 2026. The private academic PDF processing selection grew from **3 to 12 assets** and from **150 to 347 physical pages**. Eight publisher works were acquired for previously held topics. The four-page Jordan et al. consensus moved from pilot-only to the full delta for its diagnostic definition. All 81 direct candidates from the original professional harvest retain their holds or exclusions. The eight new documents carry their own provenance, clinical scope and licence.

| Measure | Phase 1 | Phase 1B |
| --- | ---: | ---: |
| Original PDF-path records reviewed | 332 | 332 |
| Additional publisher PDF renditions | 0 | 8 |
| Full V2 delta PDFs | 3 | 12 |
| Full delta physical pages | 150 | 347 |
| Local pilot PDFs / sampled physical pages | 4 / 17 | 5 / 19 |
| Workbooks / audited worksheets | 22 / 74 | 22 / 74 |
| Workbooks cleared for local structured import | 0 | 0 |
| PDFs with a conditional private academic HPC path | Unevaluated | 12 |
| PDFs cleared for immediate ENSIA transfer | 0 | 0 |
| Assets cleared for new physician-facing retrieval | 0 | 0 |

Counts use PDF assets as the unit. The two HyperChildNET/EAP chapters carry independent DOIs and cover complementary topics. The Arabic essential-medicines PDF remains in the local pilot because the French rendition represents Order 21 in the delta and full annex equivalence still requires review. The eight new publications are clinical references with explicit adaptation licences, some with noncommercial conditions. The project retains a private academic scope. The later release decision must address rights, audience, source authority and Algerian clinical applicability.

## Selection by topic and language

| Primary specialty | Phase 1 | Phase 1B |
| --- | ---: | ---: |
| Pharmaceutical formulary and regulation | 2 | 2 |
| Pediatrics | 1 | 1 |
| Cardiology | 0 | 3 |
| Pulmonology | 0 | 2 |
| Rheumatology | 0 | 1 |
| Neurology | 0 | 2 |
| Nephrology | 0 | 1 |

| Source category | Phase 1 | Phase 1B |
| --- | ---: | ---: |
| Algerian government | 1 | 1 |
| WHO | 2 | 2 |
| Professional guidance or consensus | 0 | 9 |

The repository categories are `pharmaceutical_formularies` (3 → 3) and `therapeutic_guidelines` (0 → 9). Primary language counts are French 1 → 1, English 2 → 10 and Spanish 0 → 1. Pediatric hypertension appears under cardiology because the counts use one primary specialty per PDF. The full inventory statistics include held and pilot-only assets, and retain `und` for unresolved language hints. [Coverage data](../../data/ingestion/v2/phase1b/coverage.json)

## Added evidence and its boundaries

| Source | Pages | Licence | Scope |
| --- | ---: | --- | --- |
| BTS/NICE/SIGN asthma summary | 9 | CC BY-NC 4.0 | UK chronic asthma diagnosis, monitoring and management. Severe asthma and acute attacks are outside the summary. [Thorax](https://thorax.bmj.com/content/80/7/416) |
| ALAT 2025 COPD recommendations | 36 | CC BY 4.0 | Spanish-language Latin American GRADE guidance with regional implementation assumptions. [Respirar](https://respirar.alatorax.org/es/article/view/314) |
| KCR 2026 axial spondyloarthritis | 25 | CC BY-NC 4.0 | Korean treatment guidance, main article only. Check supplemental evidence before releasing dependent claims. [Korean Journal of Internal Medicine](https://kjim.org/m/journal/view.php?number=171179) |
| IHS acute migraine recommendations | 45 | CC BY 4.0 | Global acute pharmacological recommendations. The society-hosted downloadable rendition matches the publisher metadata and journal imprint. Publisher byte equivalence remains unverified. Preventive treatment needs separate coverage. [Licence and publisher rendition](https://journals.sagepub.com/doi/pdf/10.1177/03331024241252666#page=2) · [Society-hosted PDF](https://galvosskausmai.lt/wp-content/uploads/IHS-recommendations-for-the-acute-treatment-of-migraine-2024.pdf) |
| AES infantile epilepsy guideline | 29 | CC BY-NC 4.0 | Infants and young children from one month to under 36 months. Main article only. Review supplemental dependencies before releasing affected claims. [Publisher](https://doi.org/10.1177/15357597261433266) · [NLM deposit](https://pmc.ncbi.nlm.nih.gov/articles/PMC13061853/) |
| ISCCM AKI and renal replacement | 30 | CC BY-NC 4.0 | Indian critical care context. The publisher’s notice links the NC licence despite the abbreviated wording. NLM identifies the same licence and supplies an independently distributed, unencrypted PDF. [Publisher](https://doi.org/10.5005/jp-journals-10071-24109) · [NLM licence record](https://pmc-oa-opendata.s3.amazonaws.com/PMC9989875.1/PMC9989875.1.json) |
| HyperChildNET/EAP pediatric BP chapters 1 and 2 | 19 | CC BY 4.0 | Related European pediatric measurement and management consensus based on the 2016 ESH guideline. [Measurement](https://www.frontiersin.org/journals/pediatrics/articles/10.3389/fped.2023.1140357/full) · [Management](https://www.frontiersin.org/journals/pediatrics/articles/10.3389/fped.2023.1140617/full) |
| Jordan et al. orthostatic hypertension consensus | 4 | CC BY 4.0 | Diagnostic definition. The distinct 2024 assessment and management statement remains a related lead. [Version of record](https://www.tandfonline.com/doi/full/10.1080/08037051.2022.2161871) · [2024 statement](https://doi.org/10.1097/HJH.0000000000003704) |

The eight acquisitions use the publisher, NLM Open Access or the documented society-hosted rendition. The source register pins each URL, DOI, file hash, size and physical page count. All new PDFs are unencrypted. The delta was checked against the initial audit and V1 hashes, identifiers, document and revision keys, and portable paths. [Source register](v2_phase1b_sources.json) · [Selection validation](../../data/ingestion/v2/phase1b/validation.json)

## Held clinical material

The [81-record review](../../data/ingestion/v2/phase1b/priority-clinical-review.csv) follows the **frozen audit labels**. Some audit direct candidates were recategorized in Phase 1 as companions, historical or contextual items. The per-file review retains Phase 1 reasons, hash and relationship evidence and links to any related new source. The [complete disposition](../../data/ingestion/v2/phase1b/candidate-disposition.jsonl) includes 356 original files and eight acquisitions. Technical, identity, clinical currency and rights blockers can apply to the same record.

| Audit family | Direct candidates | Main unresolved issue |
| --- | ---: | --- |
| GINA / GOLD | 24 / 25 | Copying or distribution restrictions. The audit also found encrypted, archival, tracked-change and parallel renditions. New asthma and COPD guidance supplies partial topic coverage under independent licences. [GINA legal policy](https://ginasthma.org/legal-policy/) · [GINA permissions](https://ginasthma.org/copyright-requests/copyright-request-form/) · [GOLD permissions](https://goldcopd.org/Copyright%20Requests/) |
| IDSA | 8 | The 2026 SAB terms expressly require written permission for software incorporation and redistribution. The professional practice grant is limited to physician and provider use in their practices. The full statement family and companion evidence stay linked and held. [IDSA terms](https://www.idsociety.org/practice-guideline/staphylococcus-aureus-bacteremia/) |
| KDIGO | 12 | Reuse basis for exact editions and translations remains unresolved. 2026 anemia full text matches V1 and the executive summary overlaps it. The 2012 anemia edition is historical. For AKI, the newer public-review draft is distinct from the 2012 final guideline. ISCCM covers the narrower critical-care topic. [AKI update status](https://kdigo.org/guidelines/acute-kidney-injury/) · [Anemia suite](https://kdigo.org/guidelines/anemia-in-ckd/) · [KDIGO permissions](https://kdigo.org/faqs/) |
| SIGN | 4 | SIGN 155 and 159 and their quick references remain held. The full PDF notices address transformation and unmodified sharing. CC BY-NC-ND 4.0 permits private noncommercial adaptations within its scope and restricts sharing adaptations. The project has yet to reconcile the exact notices with its intended ENSIA handoff and downstream display. IHS and AES cover narrower topics. [SIGN 155](https://www.sign.ac.uk/media/2408/sign-155-migraine-2026-update-002.pdf) · [SIGN 159](https://www.sign.ac.uk/media/2411/sign-159-epilepsy-in-children-2026.pdf) · [Licence section 2](https://creativecommons.org/licenses/by-nc-nd/4.0/legalcode.en#s2) |
| ACR | 3 | The 2026 summary reserves rights. Exact grants for the 2019 and older updates remain unresolved and clinical currency requires edition and population checks. The KCR source supplies separately scoped guidance. [ACR guideline family](https://rheumatology.org/axial-spondyloarthritis-guideline) |
| ESH | 2 | The 2016 pediatric guideline has no verified reuse basis for the exact copy. The ESH-hosted 2018 slide-deck byte match verifies provenance and the slide rights remain unresolved. HyperChildNET/EAP covers pediatric BP. Jordan adds an orthostatic diagnostic definition. [ESH guideline index](https://www.eshonline.org/new-european-guidelines/) |
| ATS / AASLD | 2 / 1 | The two November 2023 pediatric vaccine items overlap and need current US product-specific and issuer review. AASLD’s 2021 liver-disease vaccine communication needs current source, rights and local-schedule evidence. |

Among the 81, the primary rights findings are **57 with explicit publisher restrictions**, **18 with unresolved use permissions**, **5 with no-derivatives conditions**, and **1 with a reserved-rights notice**. The explicit category covers publisher restrictions relevant to this workflow, including copying, modification, software incorporation or distribution. It permits per-use exceptions only where documented. The unresolved category covers missing terms, exact editions, or grants. Historical, duplicate and technical reasons remain independently visible.

Other clinical support files require a cleared parent version and verified dependency scope. MSF’s three language exports expressly reserve reproduction and adaptation. The older WHO 2010 pediatric formulary has a reserved-rights notice and dated clinical content. WHO’s 2024 pediatric pneumonia and diarrhoea guideline has its own adaptation licence and narrower scope. Its official PDF returned HTTP 403 in this environment and remains a lead. WHO PEN is a primary-care asthma/COPD lead with verified terms and no locally verified PDF. French and Arabic WHO adult hypertension are related language-coverage leads. The official IRIS downloads tried for the French and Arabic renditions returned HTTP 403. These leads contribute zero selected assets. [MSF terms](https://medicalguidelines.msf.org/en/viewport/EssDr/english/essential-drugs-16682376.html) · [WHO copyright](https://www.who.int/about/policies/publishing/copyright) · [WHO pediatric guideline](https://iris.who.int/bitstream/handle/10665/380059/9789240103412-eng.pdf#page=4) · [WHO PEN](https://www.who.int/publications/b/54566) · [WHO French hypertension](https://www.who.int/fr/publications/b/59565) · [WHO Arabic hypertension](https://www.who.int/ar/publications/i/item/9789240033986)

## Algerian pharmaceutical workbook decision

All 22 workbooks remain held for processing. The initial audit recorded **74 sheets and 141,367 record-like rows**. The Ministry’s indexed nomenclature page listed versions through August 2026 and legacy withdrawal and non-renewal series. The Ministry lists a guide on the maintenance and publication process. Direct Ministry requests in this review failed or timed out. The October 2026 local masthead gives an edition lead. It lacks an independently verified publisher download, publisher checksum or attestation, and reuse terms. The status sheets inherit the same gap and need confirmation of their own as-of dates and decision provenance. ANPP’s 12 February 2026 guidance distinguishes temporary and permanent action on individual registration decisions under Décret 20-325. It supplies status terminology and a route to verify underlying decisions. [Ministry nomenclature](https://www.miph.gov.dz/fr/nomenclature-nationale-des-produits-pharmaceutiques/) · [Publication guide index](https://www.miph.gov.dz/fr/lignes-directrices/) · [Ministry publication hub](https://www.miph.gov.dz/fr/unisip-2/) · [ANPP decision guidance](https://anpp.dz/download/304/guidelines/21839/ligne-directrice-relative-au-refus-retrait-temporaire-et-retrait-definitif-de-la-decision-denregistrement.pdf)

Article 11 of Ordonnance 03-05 covers official acts, decisions and official translations. The signed essential-medicines order incorporates its annex and retains the Phase 1 basis. The nomenclature and status tables compile observations across decisions. Articles 5 and 41 make original database organization and digital database copying relevant to this assessment. Evidence that the **underlying decisions** are official acts leaves the rights to the **XLSX compilation** open. Seek Ministry confirmation of the exact files, decision and publication dates, and permission or an applicable legal basis for private structured parsing, compiled artifact sharing and retrieval. [Ordonnance 03-05, Journal officiel](https://www.joradp.dz/FTP/jo-francais/2003/F2003044.pdf)

| Priority workbook data | Evidence and future validation |
| --- | --- |
| October main registry | 5,397 records in the prior profile. Separate registration evidence from availability, reimbursement and clinical indication. Confirm the edition and publisher checksum. |
| October temporary suspension | 87 records. One registration identifier also appears in the main sheet. Preserve independent dated assertions and clarify effective dates and reinstatements. |
| October non-renewal | 1,490 record-like rows against a masthead count of 1,491. Reconcile the discrepancy and link to the exact decision or publisher confirmation. |
| October withdrawal | 2,679 records. One registration identifier also appears in the main sheet. Distinguish registration withdrawal from lot recall. |
| August 2025 standalone statuses, August 2026 register, annual 2025 file | Five planned pilot workbooks including October, ten total sheets. Index and masthead evidence independently identify the series and date leads. Exact bytes and rights remain open. |

[Workbook selection](../../data/ingestion/v2/phase1b/pharma-workbook-selection.json) · [Workbook inventory and per-file decisions](../../data/ingestion/v2/phase1b/pharma-workbook-inventory.jsonl)

## Deliverables

- [PDF delta selection](../../data/ingestion/v2/phase1b/pdf-delta-selection.json) and [local PDF pilot selection](../../data/ingestion/v2/phase1b/pdf-pilot-selection.json).
- [Candidate dispositions](../../data/ingestion/v2/phase1b/candidate-disposition.jsonl) and [cross-root reconciliation](../../data/ingestion/v2/phase1b/cross-root-reconciliation.jsonl).
- [Asset-level HPC and use-permission matrix](../../data/ingestion/v2/phase1b/hpc-eligibility-matrix.csv) and [transfer authorization state](../../data/ingestion/v2/phase1b/hpc-transfer-eligibility.json).
- [V2 implementation roadmap](V2_IMPLEMENTATION_ROADMAP.md) and [Phase 1B manifest generator](resolve_v2_phase1b.py).

The generated files and newly acquired PDFs are in the existing Git-ignored data tree. The generator reads the frozen audit, existing sources, Phase 1 decisions and pinned new acquisitions. It verifies metadata and source files without starting a processing phase.

A read-only comparison matched all 155,133 frozen V2 row fingerprints, the schema dump and the sequence snapshot. The V1 dump matched its recorded SHA-256.

```bash
PYTHONPATH=. .venv/bin/python docs/ingestion/resolve_v2_phase1b.py \
  --audit /home/amine/Desktop/medical-rag-v2-audit-2026-12-01
```
