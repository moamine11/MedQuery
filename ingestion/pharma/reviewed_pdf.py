"""Import explicitly adjudicated essential-list rows from an existing PDF asset."""

from collections import defaultdict
from hashlib import sha256
import math

from psycopg.types.json import Jsonb

from .importer import batch, import_lock, observation, require_academic_clearance, require_staging, validate_date_evidence, write_rows
from .normalization import date_value, text_value

PDF_FIELDS = {"dci_name", "dci_code", "form", "strength_original", "packaging"}


def validate_manifest(manifest):
    if manifest.get("format_version") != 1 or not manifest.get("rows"):
        raise ValueError("A versioned, nonempty visual review manifest is required")
    if not text_value(manifest.get("list_key")):
        raise ValueError("Essential list identity is required")
    evidence = validate_date_evidence(manifest)
    if evidence and not evidence.get("reference"):
        raise ValueError("A PDF observation date needs a reviewed document locator")
    groups = defaultdict(list)
    seen = set()
    for row in manifest["rows"]:
        review = row.get("review", {})
        if review.get("state") != "accepted" or review.get("method") != "visual_cell_review" or any(
            not text_value(review.get(field)) for field in ("reviewer", "reference")
        ) or not date_value(review.get("reviewed_on")):
            raise ValueError("Every PDF row must have a completed visual adjudication")
        page, table, row_no = row["physical_page"], row["table"], row["row"]
        if (type(page) is not int or page < 1 or type(row_no) is not int or row_no < 1
                or not text_value(table) or (page, table, row_no) in seen):
            raise ValueError("Invalid or repeated PDF row locator")
        seen.add((page, table, row_no))
        cells = row["cells"]
        fields = row["field_cells"]
        if (not cells or set(fields) - PDF_FIELDS or set(fields.values()) - set(cells)
                or not text_value(cells.get(fields.get("dci_name"), {}).get("value"))):
            raise ValueError("A reviewed DCI cell and valid PDF field locators are required")
        for coordinate, cell in cells.items():
            box = cell.get("bbox")
            if (not text_value(coordinate) or not isinstance(cell.get("value"), str)
                    or not isinstance(box, list) or len(box) != 4
                    or any(type(n) not in (int, float) or not math.isfinite(n) or n < 0 for n in box)
                    or not (box[0] < box[2] and box[1] < box[3])):
                raise ValueError("PDF cells require a table coordinate, verbatim value and valid page box")
        groups[page, table].append(row)
    return groups


def import_essential_pdf(conn, manifest, pdf_bytes, *, synthetic):
    require_staging(conn, synthetic)
    groups = validate_manifest(manifest)
    digest = bytes.fromhex(manifest["sha256"])
    if sha256(pdf_bytes).digest() != digest:
        raise ValueError("The reviewed PDF bytes do not match the manifest digest")

    import pymupdf

    with import_lock(conn, digest), conn.transaction():
        asset = conn.execute("""
            SELECT d.issuer_id, a.id
            FROM medical_rag.document_assets a
            JOIN medical_rag.document_versions v ON v.id = a.version_id
            JOIN medical_rag.documents d ON d.id = v.document_id
            WHERE a.id = %s AND a.sha256 = %s AND a.byte_size = %s AND a.media_type = 'application/pdf'
            """, (manifest["asset_id"], digest, len(pdf_bytes))).fetchone()
        if not asset:
            raise ValueError("The PDF asset digest and byte count must match MedQuery")
        issuer_id, asset_id = asset
        require_academic_clearance(conn, asset_id, manifest, synthetic)
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
            if pdf.is_encrypted or max(page for page, _ in groups) > pdf.page_count:
                raise ValueError("Reviewed page locators do not match the PDF")
            for (page, _), rows in groups.items():
                extent = pdf[page - 1].rect
                if any(pymupdf.Rect(cell["bbox"]) not in extent
                       for row in rows for cell in row["cells"].values()):
                    raise ValueError("A reviewed cell box is outside its physical page")
        batch_id, completed = batch(conn, asset_id, "reviewed_pdf", manifest, synthetic)
        if completed is not None:
            return batch_id

        for (page, table), rows in sorted(groups.items()):
            labels = {row.get("printed_page") for row in rows}
            if len(labels) != 1:
                raise ValueError("Inconsistent printed page labels")
            section_id, = conn.execute("""
                INSERT INTO pharma.source_sections
                    (batch_id, name, role, physical_page, printed_page, observed_on,
                     date_evidence, header_cells, completed, last_committed_row)
                VALUES (%s, %s, 'essential_membership', %s, %s, %s, %s, '{}', true, %s)
                RETURNING id
                """, (batch_id, table, page, labels.pop(), date_value(manifest.get("observed_on")),
                      Jsonb(manifest["date_evidence"]) if manifest.get("date_evidence") else None,
                      max(row["row"] for row in rows))).fetchone()
            spec = {"role": "essential_membership", "list_key": manifest["list_key"],
                    "observed_on": manifest.get("observed_on")}
            structured = [
                observation(section_id, row["row"], {k: {**v, "type": "text", "format": None}
                                                    for k, v in row["cells"].items()},
                            row["field_cells"], spec, issuer_id, review=row["review"])
                for row in rows
            ]
            write_rows(conn, issuer_id, structured)
        conn.execute("UPDATE pharma.import_batches SET completed_at = clock_timestamp() WHERE id = %s",
                     (batch_id,))
        return batch_id
