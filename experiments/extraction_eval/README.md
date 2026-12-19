# Extraction quality evaluation (R1 corpus)

**Goal:** measure how well the R1 text extraction preserves medical documents, and test fixes before changing the ingestion pipeline. The R1 data and pipeline are not modified.

This folder holds code and aggregate results only. Annotations, gold labels, page images and OCR text live in `local/`, which is git-ignored.

## Layout

| Path | Content |
|---|---|
| `data_quality_audit.ipynb` | Draws the 100-page sample, collects annotations, summarises them |
| `table_experiment.py` | Cell-level table OCR (Method A: Tesseract, Method B: PaddleOCR) |
| `method_a_followup.py` | Error analysis, OCR settings, deskew and agreement policy for Method A |
| `text_quality_checks.py` | Read-only corpus checks for Arabic and language-tag defects |
| `test_table_experiment.py`, `test_text_quality_checks.py` | Unit tests |
| `REPORT.md` | Full report of the annotation work |
| `non_table/` | Stamps, language tags, reading order and diagram experiments |
| `local/` | Private inputs and outputs (not in Git) |

## Setup

Run from a checkout that also has the restored `core/` files. Source PDFs default to a `data` folder beside the checkout; set `MEDQUERY_SOURCE_ROOT` to override.

```bash
pip install -r experiments/extraction_eval/requirements.txt
cd experiments/extraction_eval
python -m unittest test_table_experiment test_text_quality_checks
python text_quality_checks.py
```

Method A also needs Tesseract with French and English data.

## Annotation results (100 pages)

Sample: 40 pages tagged Arabic, 35 French, 25 English (seed 20261214).

| Quality | All | Tagged Arabic | French | English |
|---|---:|---:|---:|---:|
| Good | 59 | 21 | 23 | 15 |
| Acceptable | 19 | 4 | 7 | 8 |
| Bad | 22 | 15 | 5 | 2 |

| Extraction method | Pages | Bad |
|---|---:|---:|
| Native | 71 | 15 |
| Tesseract | 25 | 4 |
| Paddle | 4 | 3 |

Error categories, recorded on 20 pages: reading order 16, table or figure 11, missing or corrupted text 10, drug names 8, numbers or units 4.

**Language tag defect:** 4 of the 40 pages tagged Arabic are French register pages (Latin script), all rated bad. Without them, the Arabic-script pages are 21 good, 4 acceptable and 11 bad out of 36.

## Table experiment (3 register pages, 154 gold rows)

| Measure | Result |
|---|---|
| Method A cell accuracy by page (4, 6, 15) | 73.9%, 77.2%, 33.5% |
| Method A exact strength match | 53.2% |
| Agreement policy: strength cells accepted | 113 of 154 (73.4%) |
| Agreement policy: accepted cells that are exact | 112 of 113 |

The agreement policy accepts a strength only when two OCR settings agree and the value matches the strength pattern. The other cells are marked uncertain and nothing is auto-corrected. Settings were chosen on page 4 and page 15 has its own deskew step, so these figures are not an independent test. Method B has not been run.

## Other experiments

- **Stamp masking:** no change in exact strength matches on register pages, and the stamp was not fully removed on the test page.
- **Language detection:** only the script (Latin or Arabic) was checked, on 7 pages. French versus English is untested.
- **Reading order, diagrams, language models:** code is ready, not yet run or scored.

## Still to do

1. Add error categories to the 21 non-good pages that have none (8 of them rated bad).
2. Set severity properly: every recorded severity is `low`.
3. Fill the gold labels: language (100 pages), reading order (307 blocks), diagrams (3 pages).
4. Fill the page verdicts in the table experiment, then annotate the improved output to get a before/after comparison.
5. Test the agreement policy on register pages not used for tuning.
6. Fix the Arabic tag on the French register in ingestion metadata.
