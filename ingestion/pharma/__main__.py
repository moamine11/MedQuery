"""Plan the held workbook pilot or load an explicitly cleared local staging scope."""

import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re

import psycopg
from psycopg.rows import dict_row

from ingestion.academic_policy import OWNER_DECLARATION

from .importer import import_workbook, validate_date_evidence
from .normalization import date_value

MAPPINGS = Path(__file__).with_name("workbook_mappings.json")
STAGING = "medical_rag_v2_pharma_staging"


def planned_workbooks(mapping, cohort):
    if mapping.get("format_version") != 1:
        raise ValueError("Unsupported workbook mapping version")
    for path, entry in mapping["workbooks"].items():
        if cohort == "pilot" and not entry["pilot_role"]:
            continue
        yield path, {**entry, "sheets": {
            name: {**sheet, "columns": mapping["layouts"][sheet["layout"]]}
            for name, sheet in entry["sheets"].items()
        }}


def authorized_plans(mapping_bytes, cohort, approval):
    mapping = json.loads(mapping_bytes)
    wanted = dict(planned_workbooks(mapping, cohort))
    if (approval.get("format_version") != 1 or approval.get("operation") != "local_structured_staging"
            or approval.get("mapping_sha256") != sha256(mapping_bytes).hexdigest()
            or not isinstance(approval.get("authority_reference"), str)
            or not approval["authority_reference"].strip()
            or not date_value(approval.get("approved_on"))):
        raise ValueError("Exact local database staging authorization is required")
    assets = approval.get("workbooks", {})
    if not wanted or set(assets) != set(wanted):
        raise ValueError("Authorization must match the selected workbook cohort exactly")
    for path, entry in wanted.items():
        approved = assets[path]
        if (approved.get("sha256") != entry["sha256"]
                or not isinstance(approved.get("scope_reference"), str)
                or not approved["scope_reference"].strip()
                or set(approved.get("sheets", {})) != set(entry["sheets"])):
            raise ValueError(f"Missing digest or exact worksheet authorization for {path}")
        for name, sheet in entry["sheets"].items():
            metadata = approved["sheets"][name]
            if not isinstance(metadata, dict) or set(metadata) - {"observed_on", "date_evidence"}:
                raise ValueError(f"Invalid approval metadata for {path}/{name}")
            validate_date_evidence(metadata)
            sheet.update(metadata)
        entry["authorization"] = {
            "authority_reference": approval["authority_reference"],
            "approved_on": approval["approved_on"],
            "scope_reference": approved["scope_reference"],
        }
    return wanted


def owner_authorized_plans(mapping_bytes, cohort):
    """Use the standing declaration for the exact locally designated workbook mapping."""
    return {
        path: {**entry, "authorization": {
            **OWNER_DECLARATION,
            "authority_reference": "AGENTS.md#academic-asset-authorization",
            "mapping_sha256": sha256(mapping_bytes).hexdigest(),
        }}
        for path, entry in planned_workbooks(json.loads(mapping_bytes), cohort)
    }


def local_source(root, name):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".xlsx":
        raise ValueError(f"Invalid workbook path: {name}")
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Workbook path escapes the local source tree: {name}")
    return path


def staging_connection():
    port = os.environ.get("PGPORT", "")
    role = os.environ.get("PGUSER", "")
    cluster_id = os.environ.get("MEDQUERY_PHARMA_STAGING_CLUSTER_ID", "")
    if (os.environ.get("PGDATABASE") != STAGING or os.environ.get("PGHOST") != "127.0.0.1"
            or not re.fullmatch("[0-9]{1,5}", port) or not 1024 <= int(port) <= 65535
            or int(port) in {5432, 5433, 5434} or not role or not re.fullmatch("[0-9]+", cluster_id)):
        raise ValueError("An explicit disposable V2 pharma staging cluster identity is required")
    conn = psycopg.connect(host="127.0.0.1", hostaddr="127.0.0.1", port=port, dbname=STAGING,
                           user=role, connect_timeout=5, options="-c search_path=pg_catalog",
                           gssencmode="disable", sslmode="disable")
    try:
        if conn.execute("""
            SELECT current_database(), session_user, current_user, system_identifier::text
            FROM pg_catalog.pg_control_system()
            """).fetchone() != (STAGING, role, role, cluster_id):
            raise ValueError("Connected cluster, role or database differs from approved staging")
        conn.rollback()
    except BaseException:
        conn.close()
        raise
    return conn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "import"))
    parser.add_argument("--cohort", choices=("pilot", "all"), default="pilot")
    parser.add_argument("--raw-root", type=Path)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--approval-template", action="store_true", help="Print a blank authorization form with plan")
    parser.add_argument("--atomic-workbook", action="store_true", help="Roll back the entire workbook on failure")
    args = parser.parse_args()
    mapping = MAPPINGS.read_bytes()
    if args.action == "plan":
        items = dict(planned_workbooks(json.loads(mapping), args.cohort))
        report = {
            "mapping_sha256": sha256(mapping).hexdigest(),
            "workbook_count": len(items),
            "sheet_count": sum(len(w["sheets"]) for w in items.values()),
            "record_like_rows": sum(s["expected_record_like_rows"]
                                    for w in items.values() for s in w["sheets"].values()),
            "workbooks": {path: {"sha256": w["sha256"], "sheets": list(w["sheets"])}
                          for path, w in items.items()},
        }
        if args.approval_template:
            report = {
                "format_version": 1, "operation": "local_structured_staging",
                "mapping_sha256": report["mapping_sha256"], "authority_reference": "", "approved_on": "",
                "workbooks": {path: {"sha256": w["sha256"], "scope_reference": "",
                                     "sheets": {name: {} for name in w["sheets"]}}
                              for path, w in items.items()},
            }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    if args.approval_template:
        parser.error("--approval-template is only available with plan")
    if not args.raw_root:
        parser.error("import requires --raw-root")
    entries = (authorized_plans(mapping, args.cohort, json.loads(args.approval.read_bytes()))
               if args.approval else owner_authorized_plans(mapping, args.cohort))
    root = args.raw_root.resolve(strict=True)
    # Verify the full scope before registering any asset. The importer rechecks the loaded bytes.
    paths = {name: local_source(root, name) for name in entries}
    for name, entry in entries.items():
        with paths[name].open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entry["sha256"] or paths[name].stat().st_size != entry["bytes"]:
                raise ValueError(f"Workbook bytes differ from reviewed mapping: {name}")
    with staging_connection() as conn:
        for name, entry in entries.items():
            batch_id = import_workbook(conn, paths[name].read_bytes(), name, entry, synthetic=False,
                                       atomic=args.atomic_workbook)
            with conn.cursor(row_factory=dict_row) as cursor:
                rows = cursor.execute("""
                    SELECT s.name AS worksheet, count(o.id) AS preserved_rows,
                           count(o.id) FILTER (WHERE o.review_state = 'unresolved') AS unresolved_rows,
                           count(o.id) FILTER (WHERE o.registration_number IS NOT NULL OR o.dci_code IS NOT NULL
                               OR o.dci_name IS NOT NULL OR o.brand_name IS NOT NULL) AS rows_with_identity_signal
                    FROM pharma.source_sections s LEFT JOIN pharma.observations o ON o.section_id = s.id
                    WHERE s.batch_id = %s GROUP BY s.id ORDER BY s.id
                    """, (batch_id,)).fetchall()
            conn.rollback()  # Close the reporting read before the next checkpointed import.
            for row in rows:
                row["audited_record_like_rows"] = entry["sheets"][row["worksheet"]]["expected_record_like_rows"]
            print(json.dumps({"workbook": name, "batch_id": batch_id, "worksheets": rows}, ensure_ascii=False))


if __name__ == "__main__":
    main()
