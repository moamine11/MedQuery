"""Checkpointed XLSX loading into isolated PostgreSQL staging."""

from contextlib import closing, contextmanager, nullcontext
from datetime import datetime
from hashlib import sha256
import json

from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb

from .normalization import STATUSES, date_value, identifier, key, strength_key, strength_parts, text_value

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TEXT_FIELDS = ("dci_name", "brand_name", "form", "strength_original", "packaging",
               "registration_holder", "holder_country", "status_raw")
DATE_FIELDS = ("initial_registration_on", "final_registration_on", "event_on", "observation_date")
FIELDS = {*TEXT_FIELDS, *DATE_FIELDS, "registration_number", "dci_code", "brand_aliases",
          "availability", "essential_list"}
OBS_COLUMNS = ("section_id", "source_row", "cells", "field_cells", "concept_id", "dci_name",
               "dci_code", "dci_key", "brand_name", "brand_key", "brand_aliases", "brand_alias_keys",
               "registration_number", "registration_key", "form", "form_key", "strength_original",
               "strength_key", "strength_value", "strength_unit", "packaging", "registration_holder",
               "holder_country", "product_key", "candidate_key", *DATE_FIELDS, "status_raw", "registration_status",
               "availability", "essential_list", "review_state", "issues", "review_evidence")
INSERT_OBSERVATION = (
    f"INSERT INTO pharma.observations ({', '.join(OBS_COLUMNS)}) "
    f"VALUES ({', '.join('%(' + name + ')s' for name in OBS_COLUMNS)})"
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def fingerprint(value):
    return sha256(canonical(value)).digest()


@contextmanager
def import_lock(conn, digest):
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise ValueError("Importer needs an idle connection to commit its own checkpoints")
    previous_autocommit = conn.autocommit
    conn.autocommit = True
    lock = int.from_bytes(digest[:8], "big", signed=True)
    try:
        conn.execute("SELECT pg_catalog.pg_advisory_lock(%s)", (lock,))
        try:
            yield
        finally:
            if not conn.closed:
                conn.execute("SELECT pg_catalog.pg_advisory_unlock(%s)", (lock,))
    finally:
        if not conn.closed:
            conn.autocommit = previous_autocommit


def register_workbook(conn, plan, source_name, digest, size):
    issuer = plan["issuer"]
    conn.execute("""
        INSERT INTO medical_rag.sources (source_key, name, kind, homepage_url, country_code)
        VALUES (%s, %s, %s, %s, %s) ON CONFLICT (source_key) DO NOTHING
        """, (issuer["key"], issuer["name"], issuer["kind"], issuer.get("homepage"), issuer.get("country")))
    issuer_id, = conn.execute("SELECT id FROM medical_rag.sources WHERE source_key = %s",
                              (issuer["key"],)).fetchone()
    conn.execute("""
        INSERT INTO medical_rag.documents (issuer_id, identity_key, canonical_title, language_tag)
        VALUES (%s, %s, %s, %s) ON CONFLICT (issuer_id, identity_key, language_tag) DO NOTHING
        """, (issuer_id, plan["series_key"], plan["series_title"], plan["language"]))
    document_id, = conn.execute("""
        SELECT id FROM medical_rag.documents WHERE issuer_id = %s AND identity_key = %s AND language_tag = %s
        """, (issuer_id, plan["series_key"], plan["language"])).fetchone()
    conn.execute("""
        INSERT INTO medical_rag.document_categories (document_id, category_code)
        VALUES (%s, 'pharmaceutical_formularies') ON CONFLICT DO NOTHING
        """, (document_id,))
    conn.execute("""
        INSERT INTO medical_rag.document_versions (document_id, revision_key, edition_label, title_as_published)
        VALUES (%s, %s, %s, %s) ON CONFLICT (document_id, revision_key) DO NOTHING
        """, (document_id, plan["edition"], plan["edition"], plan["title"]))
    version_id, = conn.execute("""
        SELECT id FROM medical_rag.document_versions WHERE document_id = %s AND revision_key = %s
        """, (document_id, plan["edition"])).fetchone()
    conn.execute("""
        INSERT INTO medical_rag.document_assets (version_id, sha256, storage_uri, media_type, byte_size, role)
        VALUES (%s, %s, %s, %s, %s, 'primary') ON CONFLICT (version_id, sha256) DO NOTHING
        """, (version_id, digest, source_name, XLSX, size))
    asset_id, = conn.execute("""
        SELECT id FROM medical_rag.document_assets WHERE version_id = %s AND sha256 = %s
        """, (version_id, digest)).fetchone()
    return issuer_id, asset_id


def require_academic_clearance(conn, asset_id, plan, synthetic):
    allowed, = conn.execute("""
        SELECT pharma.academic_evidence_allowed(a.academic_metadata, v.academic_metadata,
            a.use_status, v.use_status, %s, %s)
        FROM medical_rag.document_assets a
        JOIN medical_rag.document_versions v ON v.id = a.version_id
        WHERE a.id = %s
        FOR SHARE OF a, v
        """, (Jsonb(plan), synthetic, asset_id)).fetchone()
    if not allowed:
        raise ValueError("The asset lacks in-scope academic authorization or has a processing restriction")


def batch(conn, asset_id, kind, plan, synthetic):
    plan_digest = fingerprint({"importer_version": 1, "mapping": plan, "synthetic": synthetic, "kind": kind})
    conn.execute("""
        INSERT INTO pharma.import_batches (asset_id, source_kind, plan_sha256, mapping, synthetic)
        VALUES (%s, %s, %s, %s, %s) ON CONFLICT (asset_id, plan_sha256) DO NOTHING
        """, (asset_id, kind, plan_digest, Jsonb(plan), synthetic))
    return conn.execute("""
        SELECT id, completed_at FROM pharma.import_batches WHERE asset_id = %s AND plan_sha256 = %s
        """, (asset_id, plan_digest)).fetchone()


def observation(section_id, row_no, cells, field_cells, spec, issuer_id, review=None):
    issues = []

    def value(field):
        cell = cells.get(field_cells.get(field), {})
        cell_type = cell.get("type")
        if (cell_type in {"f", "e", "b"} or (cell_type == "d" and field not in DATE_FIELDS)):
            issues.append(f"unsupported_cell:{field}")
            return None
        return cell.get("value")

    result = {field: text_value(value(field)) for field in TEXT_FIELDS}
    source_strength = cells.get(field_cells.get("strength_original"), {}).get("value")
    if result["strength_original"] is not None and isinstance(source_strength, str):
        result["strength_original"] = source_strength
    for field in ("registration_number", "dci_code"):
        address = field_cells.get(field)
        cell = cells.get(address)
        result[field] = identifier(cell) if cell else None
        if cell and cell["value"] is not None and result[field] is None:
            issues.append(f"unresolved_identifier:{field}")
    for field in DATE_FIELDS:
        original = value(field)
        typed_cell = cells.get(field_cells.get(field), {})
        if isinstance(original, str) and typed_cell.get("type") == "d" and "T" in original:
            original = datetime.fromisoformat(original)
        result[field] = date_value(original)
        if original is not None and result[field] is None:
            issues.append(f"invalid_date:{field}")
    if "observation_date" not in field_cells:
        result["observation_date"] = date_value(spec.get("observed_on"))
    if result["observation_date"] is None:
        issues.append("unknown_observation_date")

    if not any(result[field] for field in ("registration_number", "dci_code", "dci_name", "brand_name")):
        issues.append("unidentified_row")
    if spec["role"] in STATUSES and not result["registration_number"]:
        issues.append("missing_registration_identifier")
    for field in ("dci_name", "brand_name"):
        result[field.split("_")[0] + "_key"] = key(result[field])
    alias = text_value(value("brand_aliases"))
    # A mapped cell is one alias unless the edition explicitly declares a separator.
    aliases = [alias] if alias else []
    if alias and spec.get("alias_separator"):
        aliases = [part.strip() for part in alias.split(spec["alias_separator"]) if part.strip()]
    result["brand_aliases"] = aliases
    result["brand_alias_keys"] = [key(part) for part in aliases]
    result["form_key"] = key(result["form"])
    result["registration_key"] = key(result["registration_number"])
    result["strength_key"] = strength_key((result["strength_original"] or "").strip())
    result["strength_value"], result["strength_unit"] = strength_parts((result["strength_original"] or "").strip())
    product = (result["dci_key"], key(result["dci_code"]), result["brand_key"],
               result["form_key"], result["strength_key"], key(result["packaging"]))
    result["product_key"] = fingerprint([issuer_id, *product]) if all(
        product[i] for i in (0, 2, 3, 4, 5)
    ) else None
    result["candidate_key"] = fingerprint([issuer_id, result["registration_key"], *product]) if (
        result["product_key"] and result["registration_key"]
    ) else None

    role = spec["role"]
    explicit = spec.get("status_values", {}).get(key(result["status_raw"]))
    inferred = STATUSES.get(role) if result["registration_number"] else None
    if explicit and not result["registration_number"]:
        explicit = None
    result["registration_status"] = explicit or inferred
    if explicit and inferred not in (None, "unknown", explicit):
        issues.append("sheet_status_conflict")
        result["registration_status"] = "unknown"
    result["availability"] = (text_value(value("availability")) or "listed") if (
        role == "availability_observation" and "unidentified_row" not in issues) else None
    result["essential_list"] = spec["list_key"] if role == "essential_membership" else None
    result.update(section_id=section_id, source_row=row_no, cells=Jsonb(cells), field_cells=Jsonb(field_cells),
                  review_state="reviewed" if review else ("unresolved" if issues else "pending"),
                  issues=issues, review_evidence=Jsonb(review) if review else None)
    return result


def write_rows(conn, issuer_id, rows):
    names = sorted({row["dci_key"] for row in rows if row["dci_key"]})
    if names:
        conn.execute("""
            INSERT INTO pharma.medicine_concepts (issuer_id, name_key)
            SELECT %s, name FROM unnest(%s::text[]) WITH ORDINALITY AS n(name, ordering)
            ORDER BY ordering ON CONFLICT (issuer_id, name_key) DO NOTHING
            """, (issuer_id, names))
    concept_ids = dict(conn.execute("""
        SELECT name_key, id FROM pharma.medicine_concepts WHERE issuer_id = %s AND name_key = ANY(%s)
        """, (issuer_id, names)))
    for row in rows:
        row["concept_id"] = concept_ids.get(row["dci_key"])
    with conn.cursor() as cursor:
        cursor.executemany(INSERT_OBSERVATION, rows)


def validate_date_evidence(spec):
    observed, evidence = spec.get("observed_on"), spec.get("date_evidence")
    if observed is None and evidence is None:
        return None
    if not date_value(observed) or not isinstance(evidence, dict):
        raise ValueError("A valid observation date requires source evidence")
    has_reference = isinstance(evidence.get("reference"), str) and evidence["reference"].strip()
    has_cell = isinstance(evidence.get("cell"), str) and "raw_value" in evidence
    if not (has_reference or has_cell):
        raise ValueError("Observation date evidence requires a reference or cell and raw value")
    return evidence


def prepare_sheets(workbook, plan):
    specs = plan["sheets"]
    if set(workbook.book.sheetnames) != set(specs):
        raise ValueError("Worksheet names differ from the mapped edition")
    for name, spec in specs.items():
        columns = spec["columns"]
        fields = [field for _, field in columns.values() if field]
        if not columns or len(fields) != len(set(fields)) or set(fields) - FIELDS:
            raise ValueError(f"Invalid field mapping for {name!r}")
        if spec["role"] not in {*STATUSES, "availability_observation"}:
            raise ValueError(f"Invalid workbook role for {name!r}")
        evidence = validate_date_evidence(spec)
        row_no = spec["header_row"]
        header, masthead = {}, {}
        with closing(workbook.rows(name, max_row=row_no)) as rows:
            for number, cells in rows:
                if number == row_no:
                    header = cells
                else:
                    masthead.update(cells)
        for col, (label, _) in columns.items():
            found = header.get(f"{col}{row_no}", {}).get("value")
            if not isinstance(found, str) or key(found) != key(label):
                raise ValueError(f"Header mismatch in {name!r} at {col}{row_no}")
        if evidence and evidence.get("cell"):
            cell = masthead.get(evidence["cell"])
            if not cell or cell["value"] != evidence.get("raw_value"):
                raise ValueError(f"Observation date evidence differs from the mapped masthead in {name!r}")
        yield name, (header, masthead)


def load_sheet(conn, workbook, batch_id, issuer_id, name, spec, heading, chunk_size):
    header, masthead = heading
    with conn.transaction():
        conn.execute("""
            INSERT INTO pharma.source_sections
                (batch_id, name, role, header_row, observed_on, date_evidence, header_cells, masthead_cells)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (batch_id, name, physical_page) DO NOTHING
            """, (batch_id, name, spec["role"], spec["header_row"], date_value(spec.get("observed_on")),
                  Jsonb(spec["date_evidence"]) if spec.get("date_evidence") else None, Jsonb(header), Jsonb(masthead)))
        section_id, last_row, completed = conn.execute("""
            SELECT id, last_committed_row, completed FROM pharma.source_sections
            WHERE batch_id = %s AND name = %s AND physical_page IS NULL
            """, (batch_id, name)).fetchone()
    if completed:
        return
    fields = {field: col for col, (_, field) in spec["columns"].items() if field}
    pending = []
    with closing(workbook.rows(name, spec["columns"])) as source:
        for row_no, cells in source:
            if row_no <= max(last_row, spec["header_row"]):
                continue
            field_cells = {field: f"{col}{row_no}" for field, col in fields.items()}
            pending.append(observation(section_id, row_no, cells, field_cells, spec, issuer_id))
            if len(pending) == chunk_size:
                commit_rows(conn, issuer_id, section_id, pending)
                pending.clear()
    with conn.transaction():
        if pending:
            commit_rows(conn, issuer_id, section_id, pending)
        conn.execute("UPDATE pharma.source_sections SET completed = true WHERE id = %s", (section_id,))


def commit_rows(conn, issuer_id, section_id, rows):
    with conn.transaction():
        write_rows(conn, issuer_id, rows)
        conn.execute("UPDATE pharma.source_sections SET last_committed_row = %s WHERE id = %s",
                     (rows[-1]["source_row"], section_id))


def require_staging(conn, synthetic):
    permitted = {"medical_rag_v2_pharma_staging"}
    if synthetic:
        permitted.add("medical_rag_test")
    if conn.info.dbname not in permitted:
        raise ValueError("Phase 3 loading requires an isolated staging or test database")


def import_workbook(conn, payload, source_name, plan, *, synthetic, chunk_size=500, atomic=False):
    """Load already authorized bytes; the CLI verifies real scope before opening files."""
    from .xlsx import Workbook

    require_staging(conn, synthetic)
    digest = sha256(payload).digest()
    if digest.hex() != plan["sha256"] or len(payload) != plan["bytes"]:
        raise ValueError("Workbook digest or byte count differs from the mapped edition")
    if type(chunk_size) is not int or not 1 <= chunk_size <= 5000:
        raise ValueError("chunk_size must be between 1 and 5000")
    with import_lock(conn, digest), Workbook(payload) as workbook:
        headers = dict(prepare_sheets(workbook, plan))
        with (conn.transaction() if atomic else nullcontext()):
            with conn.transaction():
                issuer_id, asset_id = register_workbook(conn, plan, source_name, digest, len(payload))
                require_academic_clearance(conn, asset_id, plan, synthetic)
                batch_id, completed_at = batch(conn, asset_id, "xlsx", {**plan, "source": source_name}, synthetic)
            if completed_at is None:
                if atomic and conn.execute(
                    "SELECT 1 FROM pharma.source_sections WHERE batch_id = %s LIMIT 1", (batch_id,)
                ).fetchone():
                    raise ValueError("Resume the existing checkpointed batch without atomic mode")
                for name, spec in plan["sheets"].items():
                    load_sheet(conn, workbook, batch_id, issuer_id, name, spec, headers[name], chunk_size)
                conn.execute("UPDATE pharma.import_batches SET completed_at = clock_timestamp() WHERE id = %s",
                             (batch_id,))
            return batch_id
