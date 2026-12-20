# MedQuery: annotation and extraction quality report

**Newer results (20 December 2026):** see `DETAILED_REPORT.md`. It supersedes the figures and the "not run" items below.

## Summary

We annotated 100 pages of the R1 corpus to find where text extraction fails. 59 pages were good, 19 acceptable and 22 bad. The worst cases are drug-register tables, where names, forms and strengths lose their link, and Arabic pages whose text is stored in an unsearchable or reversed form.

Recommended next steps:

1. Repair Arabic display glyphs at normalisation time (safe, automatic).
2. Re-extract the reversed and broken-font Arabic pages with OCR.
3. Correct the wrong language tags.
4. For drug registers, extract cell by cell with automatic deskew, and send uncertain strengths to a person.
5. Test PaddleOCR PP-Structure and Surya on the same annotated pages.

The R1 data, the annotations and the ingestion pipeline were not modified. All experiments are separate.

## 1. Method

- **Sample:** 100 pages, seed 20261214: 40 tagged Arabic, 35 French, 25 English.
- **Annotation:** each original PDF page was compared with its extracted text. Quality (good, acceptable, bad), error categories, severity and notes were recorded.
- **Experiments:** run on selected problem pages only.

## 2. Annotation results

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

4 of the pages tagged Arabic are French register pages, all rated bad. Without them the Arabic pages are 21 good, 4 acceptable and 11 bad out of 36.

Error categories were recorded on 20 pages: reading order 16, table or figure 11, missing or corrupted text 10, drug names 8, numbers or units 4.

### Gaps in the annotations

- 21 pages rated acceptable or bad have no error category, 8 of them bad.
- Every recorded severity is `low`, so severity cannot be used to rank problems.

### AI-assisted second review (not verified by a person)

An AI model reviewed 34 of the 41 non-good pages, using the page image and the first 700 characters of the extracted text. The other 7 source PDFs were not available. 14 of the reviewed pages had no category before. The suggestions are kept apart from the human annotations.

| Suggested category | Pages (of 34) |
|---|---:|
| Reading order | 25 |
| Table or figure | 21 |
| Missing or corrupted text | 15 |
| Drug names | 7 |
| Numbers or units | 6 |

Suggested severity: 14 high, 16 medium, 4 low. These figures are not comparable with the human counts above and should be checked before use.

## 3. Problems found

1. **Tables are read column by column.** Drug names, forms and strengths are no longer attached to each other.
2. **Doses are misread**, for example `SO00MG` for 500MG, `250MG/SML` for 250MG/5ML, `600000101` for 600 000 UI.
3. **Stamps add noise** next to drug names on scanned pages.
4. **Codes and row numbers break**, for example `13 6 4`.
5. **Arabic text is unusable on some pages** (section 4).
6. **Language tags are wrong on some pages** (section 4).
7. **Reading order is mixed** on multi-column pages, slides and infographics.
8. **Diagrams keep their labels but lose arrows and relations.**

## 4. Corpus-wide checks

`text_quality_checks.py` scanned the 16,646 page records in the local `core/pages.jsonl`.

| Defect | Pages | Documents | Cause seen | Fix |
|---|---:|---:|---|---|
| Arabic display glyphs (presentation forms) | 79 | 6 | Text holds glyph shapes, not letters, so search cannot match it. 66 pages still have them in `normalized_text` | `fold_presentation_forms()` |
| Reversed Arabic | 272 | 1 | Characters stored in visual order | OCR re-extraction |
| Broken font mapping | 28 | 1 | Latin letters such as `Ǽ` replace Arabic letter pairs | OCR re-extraction |
| Wrong language tag | 50 | 4 | Tag says one language, the script is another | Correct the metadata |

A page can have more than one defect. **Some of these pages are used by research search** (passages marked `research`). An earlier version of this report said none were; that was wrong. See `claude_run/` for the repair experiments.

The checks are heuristics. The glyph fold is tested, but it has not been applied to the corpus.

## 5. Table experiments (3 register pages, 154 annotated strength cells)

Pipeline: whiten red pixels, upscale, detect grid lines with OpenCV, OCR each cell with Tesseract, rebuild rows.

### 5.1 Exact strengths per page

| Page | Before deskew | After deskew |
|---|---:|---:|
| 4 | 46 of 59 (78%), best setting | not applied |
| 6 | 32 of 43 (74%) | not applied |
| 15 | 9 of 52 (17%) | 41 of 52 (79%) |

### 5.2 Deskew

Page 15 was tilted by about 0.5 degrees although its PDF rotation is zero. Correcting it raised rows matched from 30 to 52 of 52, and correct row numbers from 13 to 52.

### 5.3 Agreement between two OCR settings

A strength is accepted only when two settings agree and the value matches an allowed format.

| Measure | Result |
|---|---|
| Accepted | 113 of 154 (73.4%) |
| Accepted and exactly correct | 112 of 113 (99.1%) |
| Marked uncertain, needs a person | 41 |

Settings were chosen on page 4, and page 15 has its own deskew step, so this is not an independent test. Nothing is auto-corrected.

## 6. Other experiments

- **Stamp removal:** removing all red pixels also deleted real red headings. A circle-based mask found both stamps on page 54 and left the control page untouched, but exact strength matches did not improve.
- **Script detection:** correct on 7 of 7 pages. It cannot tell French from English.
- **Reading order and diagrams:** candidate pages chosen and code written. Not run: it needs GPU resources.
- **PaddleOCR (table method B):** code written, not run. Surya was not part of this experiment.

## 7. Plan

| Priority | Action | How we will know it worked |
|---|---|---|
| 1 | Apply the glyph fold in normalisation | No presentation forms left in `normalized_text` |
| 2 | OCR the reversed and broken-font documents | Both checks report 0 pages |
| 3 | Fix language tags | Wrong-tag check reports 0 pages |
| 4 | Automatic deskew on all table pages | Row alignment on new register pages |
| 5 | Test the agreement rule on unseen register pages | Precision and coverage |
| 6 | Compare PaddleOCR PP-Structure and Surya with Tesseract | Same pages and gold: correct values, alignment, time |
| 7 | Type gold labels for language, reading order and diagrams | Templates filled |
| 8 | Keep human review for uncertain dosages | No unverified strength enters the database |

## 8. Limits

- One annotator, 100 pages, so rates are indicative.
- The table results come from one document.
- Gold labels for language, reading order and diagrams are still blank.
- No before and after comparison has been annotated.
