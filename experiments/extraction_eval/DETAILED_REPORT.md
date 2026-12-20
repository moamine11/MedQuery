# MedQuery OCR audit: detailed report

20 December 2026. For the project team. Annotation and validation by the author; experiments run with an AI assistant (Claude).

## 1. Short version

- Seven OCR problems were studied, plus unusable Arabic text found along the way.
- **None is solved for the whole corpus.** Several have a working method on a sample.
- Nothing was applied to the corpus, the database or the ingestion pipeline. All new output is in separate files.
- Whether any repair improves search answers has **not** been measured.

| # | Problem | Status | Main evidence |
|---|---|---|---|
| 1 | Tables read column by column | Partly fixed (drug register only) | 1,043 rows rebuilt row by row |
| 2 | Doses misread | Partly fixed | 42 of 43 human-checked accepted values correct |
| 3 | Red stamp noise | Partly fixed | Red channel used in the register pipeline |
| 4 | Codes and row numbers broken | Partly fixed | Rows separated; character accuracy not measured |
| 5 | Wrong language tags | Detected, not fixed | 50 pages: 22 French, 28 English |
| 6 | Mixed reading order | Tested, not applied | Docling 288/288 pairs, current text 280/288, 8 pages |
| 7 | Diagrams lose arrows | Prototype only | 31 of 35 arrows after adjustments; some layouts wrong |
| + | Unusable Arabic text | Partly fixed | 290 of 351 pages have a replacement; 25 of 30 reviewed passed |

## 2. Scope

- The corpus README lists 21,113 pages. The local `core/pages.jsonl` used here holds **16,646 page records from 381 documents**. All "corpus-wide" figures below refer to those records only.
- 61 of those 381 source PDFs were not available on the working computer.
- Register results come from one scanned document (the drug nomenclature).

## 3. First annotation audit

100 pages (seed 20261214): 40 tagged Arabic, 35 French, 25 English. Each original page was compared with its extracted text.

| Quality | All | Arabic tag | French | English |
|---|---:|---:|---:|---:|
| Good | 59 | 21 | 23 | 15 |
| Acceptable | 19 | 4 | 7 | 8 |
| Bad | 22 | 15 | 5 | 2 |

Gaps: 21 acceptable or bad pages have no error category, and every recorded severity is `low`. A separate AI review of 34 pages is kept apart and is not verified.

## 4. Tables, doses, stamps, codes (problems 1 to 4)

### 4.1 First table experiment (3 pages, 154 strength cells)

Red pixels whitened, grid lines detected, each cell read with Tesseract.

- Page 15 was tilted by about 0.5 degrees. Deskewing raised exact strengths from 9 to 41 of 52.
- A value accepted only when two OCR settings agreed: 113 accepted, 112 exact, 41 left for a person.
- Removing all red pixels also deleted real red headings. A circle mask found the stamps but did not improve exact matches.

### 4.2 Full register pipeline (`claude_run/register_pipeline.py`)

Render at 4x, keep the red channel, deskew, detect the grid, read every cell, check the strength against the official drug workbook by drug code.

| Row status | Rows | Meaning |
|---|---:|---|
| Verified | 557 | Readings agree and the workbook has that strength |
| Workbook match | 181 | One reading matches the workbook |
| Agreement only | 123 | Readings agree; the workbook does not confirm |
| Needs review | 182 | No value kept |

On 211 reference cells (pages 4, 6, 7, 15): 181 accepted, all exact. This is not an untouched test: page 7 was typed by the AI, and bugs were fixed after seeing errors (first run on page 7: 47 of 49 accepted values scored exact).

A second scan of the same list was compared row by row: 764 rows gave the same accepted value and 9 gave conflicting accepted values. Replacing OCR drug names with workbook spellings made names worse (112 of 149 exact against 133), so printed names are kept.

### 4.3 Human validation (70 of 231 rows)

The author checked rows against the original images and typed each strength into an empty box. Row number, code, name and form were pre-filled, so **those four are not verified**.

| Sample | Rows checked | Result |
|---|---:|---|
| Random rows, no reading shown | 38 | 34 accepted, all correct; 4 correctly left for a person |
| Rows where the two scans conflicted | 9 | 8 accepted values correct, 1 unit wrong |
| Rows with a second-scan suggestion | 23 | 22 correct, 1 wrong (`≥` entered as `>`, as suggested) |

Findings:

- **`µG` read as `PG`** (picogram) in 2 accepted values (rows 1023 and 1034). Both OCR readings agreed on the wrong unit. The code now sends any `PG` value to a person, but the stored output predates this rule.
- At least 5 codes among the 70 rows are visibly broken, and at least one row number is wrong.
- The second scan fills gaps well, but on the random rows the first scan did at least as well (34 correct values against 31).
- Showing a suggestion can steer the reviewer. Hide suggestions next time.
- Row 10 (code 02 B 014) prints `PURETE ≥ 99.50%`. The author confirmed it, and it is recorded in `local/validation/corrections.csv`.

### 4.4 PaddleOCR models against Tesseract (same 70 cells)

Run through RapidOCR on CPU, default settings, single cells only (not PP-Structure table recognition).

| Sample | PaddleOCR models exact | Tesseract first reading exact |
|---|---:|---:|
| Random rows | 35 of 38 | 33 of 38 |
| Conflicts | 8 of 9 | 8 of 9 |
| Suggestion rows | 20 of 23 | 2 of 23 |
| All | 63 of 70 | 43 of 70 |

Suggestion rows were selected because Tesseract had failed, so that line favours PaddleOCR. Of the 7 misses, 3 are not real reading errors. Two cells came back empty, and two were read upside down (`0,001` as `1000`, `0,003` as `000°3`). **Do not use it without a check that catches this.** Surya was not tested.

## 5. Arabic text

| Defect | Pages | Replaced |
|---|---:|---:|
| Display shapes instead of letters | 79 | 78 |
| Reversed text (one manual) | 272 | 212 |
| Broken font letters | 28 | 28 (10 only partly) |

A page can have two defects: 351 distinct pages, 290 replaced, 61 not (60 because OCR lost drug names or numbers). Each page was repaired by letter conversion or by Arabic OCR, and a replacement kept only if it read better and, for OCR, kept at least 80% of Latin words and numbers. The "recognised word" score used for this is a proxy, not an accuracy.

What did not work: flipping reversed text by page or by line gave unreadable text.

Human review of 30 repaired pages:

| Group | Pass | Unsure | Fail |
|---|---:|---:|---:|
| Reversed text, re-read with OCR | 14 | 0 | 0 |
| Display shapes or broken font, OCR | 7 | 2 | 0 |
| Display shapes or broken font, letter conversion | 4 | 3 | 0 |

Unsure pages concern layout (complex table, column-wise table, bar chart, images, reading order). Word errors remain on passed pages: مدة (duration) appears as `dow`, a string found on 9 of the 290 repaired pages. Bullets are sometimes read as the digit zero.

Search impact: 126 research passages sit on defective Arabic pages; 125 are on pages that now have a replacement. An earlier report said no defective page was used by search. That was wrong.

## 6. Language tags

All 50 flagged pages are tagged Arabic: 22 are French and 28 English (49 high confidence, 1 medium). Cause: each page inherits its document's tag, which also selects the OCR language. It is not stamps or OCR noise. A wider run flagged 247 pages tagged French that read as English and 3 the other way; none of these is verified.

## 7. Reading order

8 two-column French and English pages, scored on the relative order of short text anchors.

| Method | Pairs in order |
|---|---:|
| Docling | 288 of 288 |
| Current corpus text | 280 of 288 |
| PyMuPDF | 266 of 288 |
| PyMuPDF with sorting | 208 of 260 |

The current text failed mainly on one Journal Officiel page. Limits: small sample, reference order typed by the AI, Docling table model not available, Arabic not tested.

## 8. Diagrams

Arrows are read from the vector shapes in the PDF, with no AI model.

| Test | Correct | Wrong |
|---|---:|---:|
| Two charts used to build it | 24 of 24 | 0 |
| Three unseen charts, first run | 22 of 35 | 0 |
| Same three after adjustments | 31 of 35 | 0 |

Branch labels: 8 of 12 found, none wrong. **Failures:** a bracket-style lung cancer chart gives about 21 wrong arrows, and one ordinary table gave 4 false arrows. Every chart needs a human check. Scanned diagrams are not covered. No vision-language model was run (no suitable GPU).

## 9. How long things take

Measured on a CPU-only laptop (i5-1135G7, 16 GB).

| Task | Measured |
|---|---|
| Docling layout | about 3 s per page (first page about 20 s) |
| PaddleOCR models, one table cell | about 1.4 s |
| Register and Arabic pipelines | not recorded |

Estimate for Docling on 21,113 pages at 3 s per page: about 18 hours. Human review is likely to take longer than computing.

## 10. What to do on the whole corpus

Build a new corpus version next to R1. Never overwrite it.

| Step | Action | Condition to move on |
|---|---|---|
| 1. Triage | Type every page: born-digital or scan, language, table, columns, diagram, Arabic defect. Include the pages missing from the local export | Every page has a type |
| 2. Language | Detect per page before OCR; re-read pages that used the wrong language | A person checks a sample |
| 3. Arabic | Reversed-text repairs first, then display shapes; hold table and chart pages | Team agrees on a sample pass rate |
| 4. Dose tables | Cell extraction and workbook check; unit and code checks | No unconfirmed dose is indexed |
| 5. Other tables | Try Docling's table model or PP-Structure | Scored against typed references first |
| 6. Reading order | Run Docling; review pages that differ from current text | Larger human-checked sample, Arabic included |
| 7. Diagrams | Extract on born-digital pages; keep out of search until checked | A person confirms each chart |
| 8. Rebuild | New passages and vectors; compare search on fixed questions, R1 against new | Measurably better, then switch |

Checks for every new version: dose units from a known list; drug code matches the printed pattern and the workbook; row numbers increase; no reversed or display-shape Arabic; language tag matches the text. Doses are never corrected automatically.

## 11. Tasks still open

| Task | Amount |
|---|---|
| Register rows not checked | 161 of 231 (2 random, 40 with suggestion, 119 without) |
| Fix the 2 `PG` values and the broken codes | small |
| Arabic repaired pages not reviewed | 260 of 290 |
| Language suggestions to confirm | 50, then 250 candidates |
| Reading-order references to confirm | 8 pages |
| Prepare a fixed question set for the search comparison | not started |

A good first task for a teammate is the question set in the last row, because every later decision depends on it.

## 12. Files and setup

| Path under `experiments/extraction_eval/` | Content |
|---|---|
| `claude_run/` | Scripts, with run order in its `README.md` |
| `table_experiment.py`, `method_a_followup.py` | First table experiments |
| `text_quality_checks.py` and `test_*.py` | Corpus defect checks and tests |
| `REPORT.md` | The earlier, shorter report |
| `local/` | **Private:** annotations, extracted text, page images, review pages, results. Not in Git |

To rerun, a teammate also needs the corpus `core/` folder, the source PDFs, Python packages and Tesseract (see `claude_run/README.md`). Some old scripts expect the folder to sit at `medquery_final_corpus/experiments/`.
