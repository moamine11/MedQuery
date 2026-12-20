# OCR repair experiments

Experimental code. Nothing here changes the corpus, the database or the ingestion pipeline.
All output goes to `../local/claude_run/`, which holds document text and must not be committed (the repository is public).

## Setup

- Python packages: `pymupdf opencv-python numpy pytesseract` for the register, Arabic and diagram scripts.
- Tesseract, with the `tessdata_best` models `ara`, `fra`, `eng` in `../local/claude_run/tessdata/`.
- Separate environment for reading order, language check and PaddleOCR trial: `docling lingua-language-detector rapidocr onnxruntime`.
- The corpus folder `core/` and the source PDFs.

## Run (from this folder)

```
python make_pdf_index.py PDF_FOLDER ../local/claude_run/pdf_index.json
```

`INDEX` below is that file.

| Step | Script | Arguments |
|---|---|---|
| Register extraction | `register_pipeline.py` | `REGISTER_PDF` (optional `--workers N`) |
| Score against reference cells | `score_register.py` | none |
| Compare the two scans | `second_scan_check.py` | `SECOND_SCAN_PDF` |
| Arabic repair | `arabic_repair.py` | `INDEX` |
| Combined outputs | `build_outputs.py` | none |
| Human review pages | `build_review.py` | `INDEX` |
| Score the exported reviews | `score_validation.py` | `register_review.csv arabic_review.csv` |
| PaddleOCR trial (after scoring) | `paddle_trial.py` | `INDEX` |
| Language check | `language_check.py` | none (needs `language_tag_fixes.csv` from `build_outputs.py`) |
| Reading order | `reading_order.py` | `INDEX --docling` |
| Diagrams | `diagram_extract.py`, then `diagram_score_unseen.py` | `INDEX` |

Rebuilding the review pages overwrites them; export any review in progress first.

## Known limits

- The stored register output predates the rule that sends a `PG` unit to human review.
- The reading-order and diagram references were typed by the AI and are not human-verified.
- Diagram extraction gives wrong arrows on bracket-style charts.
- Doses are never corrected automatically.

Tests for the text checks: `python -m unittest test_text_quality_checks test_table_experiment` from the parent folder.
