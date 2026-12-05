import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import Barrier
import unittest

import pymupdf
from unittest.mock import patch
from uuid import uuid4

from psycopg.errors import CheckViolation, ForeignKeyViolation, InsufficientPrivilege

from ingestion.academic_policy import OWNER_DECLARATION
from ingestion.pharma import importer, retrieval
from ingestion.pharma.__main__ import MAPPINGS, authorized_plans, planned_workbooks, staging_connection
from ingestion.pharma.normalization import strength_parts
from ingestion.pharma.reviewed_pdf import import_essential_pdf
from integration_database import connect

FIXTURES = Path(__file__).parent / "fixtures" / "pharma"
LAYOUTS = json.loads((FIXTURES / "layouts.json").read_text())
REGISTRY_FIELDS = [
    ("N°ENREGISTREMENT", "registration_number"), ("CODE", "dci_code"),
    ("DENOMINATION COMMUNE INTERNATIONALE", "dci_name"), ("NOM DE MARQUE", "brand_name"),
    ("FORME", "form"), ("DOSAGE", "strength_original"), ("COND", "packaging"),
    ("DÉTENTEUR", "registration_holder"), ("PAYS", "holder_country"),
    ("DATE INITIALE", "initial_registration_on"), ("DATE DE RETRAIT", "event_on"),
    ("STATUT", "status_raw"), ("ALIAS", "brand_aliases"),
]
AVAILABILITY_FIELDS = [REGISTRY_FIELDS[i] for i in (1, 2, 4, 5, 6, 3)]


class PharmaMappingTests(unittest.TestCase):
    def test_frozen_cohorts(self):
        mapping = json.loads(MAPPINGS.read_bytes())
        for scope, expected in (("pilot", (5, 10, 23673)), ("all", (22, 74, 141367))):
            workbooks = dict(planned_workbooks(mapping, scope))
            sheets = [s for w in workbooks.values() for s in w["sheets"].values()]
            self.assertEqual((len(workbooks), len(sheets),
                              sum(s["expected_record_like_rows"] for s in sheets)), expected)
            self.assertTrue(all("columns" in s for s in sheets))
        layouts = mapping["layouts"].values()
        self.assertTrue(all(set(field for _, field in layout.values() if field) <= importer.FIELDS
                            for layout in layouts))

    def test_authorization_bound_to_exact_scope_and_sheets(self):
        mapping_bytes = MAPPINGS.read_bytes()
        pilot = dict(planned_workbooks(json.loads(mapping_bytes), "pilot"))
        with self.assertRaisesRegex(ValueError, "authorization"):
            authorized_plans(mapping_bytes, "pilot", {})
        approval = {
            "format_version": 1, "operation": "local_structured_staging",
            "mapping_sha256": sha256(mapping_bytes).hexdigest(),
            "authority_reference": "Synthetic gate test only", "approved_on": "2026-12-02",
            "workbooks": {
                path: {"sha256": spec["sha256"], "scope_reference": "Synthetic test",
                       "sheets": dict.fromkeys(spec["sheets"], {})}
                for path, spec in pilot.items()
            },
        }
        self.assertEqual(set(authorized_plans(mapping_bytes, "pilot", approval)), set(pilot))
        with self.assertRaisesRegex(ValueError, "cohort"):
            authorized_plans(mapping_bytes, "all", approval)
        file = next(iter(approval["workbooks"].values()))
        file["sheets"].pop(next(iter(file["sheets"])))
        with self.assertRaisesRegex(ValueError, "worksheet"):
            authorized_plans(mapping_bytes, "pilot", approval)

    def test_compound_strength_stays_unparsed(self):
        self.assertEqual(strength_parts("5 mg + 2 mg"), (None, None))
        self.assertEqual(strength_parts("1,50 µg/mL"), (Decimal("1.50"), "µg/mL"))
        self.assertEqual(strength_parts("25 UI"), (Decimal("25"), "UI"))


class PharmaDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.conn = connect()
        self.addCleanup(self.conn.close)
        self.issuer = f"synthetic-{uuid4().hex}"
        self.addCleanup(self.clear)

    def clear(self, conn=None):
        conn = conn or self.conn
        if conn.closed:
            return
        conn.rollback()
        with conn.transaction():
            source_ids = [row[0] for row in conn.execute(
                "SELECT id FROM medical_rag.sources WHERE source_key = %s", (self.issuer,)
            )]
            if not source_ids:
                return
            doc_ids = [row[0] for row in conn.execute(
                "SELECT id FROM medical_rag.documents WHERE issuer_id = ANY(%s)", (source_ids,)
            )]
            ver_ids = [row[0] for row in conn.execute(
                "SELECT id FROM medical_rag.document_versions WHERE document_id = ANY(%s)", (doc_ids,)
            )]
            asset_ids = [row[0] for row in conn.execute(
                "SELECT id FROM medical_rag.document_assets WHERE version_id = ANY(%s)", (ver_ids,)
            )]
            ids = [row[0] for row in conn.execute(
                "SELECT id FROM pharma.import_batches WHERE asset_id = ANY(%s)", (asset_ids,)
            )]
            conn.execute("""
                DELETE FROM pharma.observations
                WHERE section_id IN (SELECT id FROM pharma.source_sections WHERE batch_id = ANY(%s))
                """, (ids,))
            conn.execute("DELETE FROM pharma.source_sections WHERE batch_id = ANY(%s)", (ids,))
            conn.execute("DELETE FROM pharma.import_batches WHERE id = ANY(%s)", (ids,))
            conn.execute("DELETE FROM pharma.medicine_concepts WHERE issuer_id = ANY(%s)", (source_ids,))
            conn.execute("DELETE FROM medical_rag.document_assets WHERE id = ANY(%s)", (asset_ids,))
            conn.execute("DELETE FROM medical_rag.document_versions WHERE id = ANY(%s)", (ver_ids,))
            conn.execute("DELETE FROM medical_rag.document_categories WHERE document_id = ANY(%s)", (doc_ids,))
            conn.execute("DELETE FROM medical_rag.documents WHERE id = ANY(%s)", (doc_ids,))
            conn.execute("DELETE FROM medical_rag.sources WHERE id = ANY(%s)", (source_ids,))

    def open_staging(self):
        staging_env = {"PGDATABASE": "medical_rag_v2_pharma_staging",
                       "MEDQUERY_PHARMA_STAGING_CLUSTER_ID": os.environ["MEDQUERY_TEST_CLUSTER_ID"]}
        with patch.dict(os.environ, staging_env):
            conn = staging_connection()
        self.addCleanup(conn.close)
        self.addCleanup(self.clear, conn)
        return conn

    def fixture(self, name):
        payload = (FIXTURES / f"{name}.xlsx").read_bytes()
        config = LAYOUTS[name]
        sheets = {}
        for sheet, (header, role, observed) in config["sheets"].items():
            availability = role == "availability_observation"
            fields = AVAILABILITY_FIELDS if availability else REGISTRY_FIELDS
            first = ord("A" if sheet == "Spécialité " else "B")
            sheets[sheet] = {
                "header_row": header, "role": role, "observed_on": observed,
                "date_evidence": {"reference": "Synthetic fixture layout"} if observed else None,
                "columns": {chr(first + i): pair for i, pair in enumerate(fields)},
                "status_values": {"suspendu": "suspended"},
            }
        return payload, f"{name}.xlsx", {
            "sha256": sha256(payload).hexdigest(), "bytes": len(payload), "language": "fr",
            "issuer": {"key": self.issuer, "name": "Synthetic issuer", "kind": "fixture"},
            "title": name, "series_title": config["series"], "series_key": config["series"],
            "edition": config["edition"], "sheets": sheets,
        }

    def load(self, name, *, approve=True):
        batch_id = importer.import_workbook(self.conn, *self.fixture(name), synthetic=True, chunk_size=2)
        if approve:
            self.approve(batch_id)
        return batch_id

    def approve(self, batch_id):
        with self.conn.transaction():
            self.conn.execute("""
                UPDATE pharma.observations SET review_state = 'reviewed',
                    review_evidence = '{"reference":"Synthetic test review"}'
                WHERE review_state = 'pending' AND section_id IN
                    (SELECT id FROM pharma.source_sections WHERE batch_id = %s)
                """, (batch_id,))
            self.conn.execute("""
                UPDATE pharma.import_batches SET review_state = 'approved', reviewed_by = current_user,
                    review_note = 'Synthetic tests', reviewed_at = now() WHERE id = %s
                """, (batch_id,))

    def test_duplicate_and_repeated_registration_provenance(self):
        self.load("registry")
        rows = retrieval.search(self.conn, registration="00042")
        self.assertEqual(len(rows), 6)
        self.assertEqual(len({r["candidate_key"] for r in rows}), 2)
        raw1, raw2, numeric = rows[:3]
        self.assertEqual((raw1["source_row"], raw2["source_row"]), (14, 15))
        self.assertEqual(raw1["source_asset"], "registry.xlsx")
        self.assertEqual(raw1["source_sha256"], self.fixture("registry")[2]["sha256"])
        self.assertEqual(raw1["observation_date"], date(2026, 10, 31))
        self.assertEqual(raw1["source_section"], "Nomenclature synthétique")
        self.assertIn("A1", raw1["masthead_cells"])
        self.assertEqual(raw1["field_cells"]["registration_number"], "B14")
        self.assertEqual(raw1["cells"]["B14"]["value"], "00042")
        self.assertEqual(raw1["cells"]["O14"]["formula"], "1+2")
        self.assertEqual(raw1["cells"]["O14"]["serialized"], "3")
        self.assertEqual(numeric["cells"]["B16"]["type"], "n")
        self.assertEqual(numeric["cells"]["B16"]["format"], "00000")
        self.assertEqual(numeric["registration_number"], "00042")
        self.assertEqual(numeric["initial_registration_on"], date(2025, 2, 12))
        self.assertEqual(numeric["cells"]["K16"]["serialized"], "45700")
        self.assertEqual(raw1["strength_original"], " 5,250 mg ")
        self.assertEqual(raw1["strength_value"], Decimal("5.250"))
        self.assertEqual(numeric["strength_unit"], "µg/mL")
        self.assertEqual(retrieval.search(self.conn, registration="42"), [])
        self.assertEqual(len(retrieval.search(self.conn, registration="00042", after_id=raw1["id"],
                                              limit=1)), 1)

    def test_dci_brand_form_strength_and_unresolved_rows(self):
        self.load("registry")
        self.assertEqual(len(retrieval.search(self.conn, dci="mole\u0301cule-échantillon",
                                              brand="ماركة مثال", form="COMPRIMÉ", strength="5.25 mg")), 6)
        self.assertEqual(len(retrieval.search(self.conn, brand="exemple alias")), 6)
        row, = retrieval.search(self.conn, dci="مركب تجريبي")
        self.assertIsNone(row["initial_registration_on"])
        self.assertIsNone(row["strength_value"])
        self.assertIsNone(row["candidate_key"])
        self.assertIn("invalid_date:initial_registration_on", row["issues"])
        self.assertEqual(row["cells"]["K17"]["value"], "31/02/2025")
        footer, = self.conn.execute("""
            SELECT cells FROM pharma.research_evidence WHERE source_row = 20 AND source_key = %s
            """, (self.issuer,)).fetchone()
        self.assertIn("P20", footer)
        self.assertEqual(retrieval.search(self.conn, dci="' OR true --"), [])

    def test_conflicts_dates_events_and_edition_overlap(self):
        self.load("historical")
        self.load("registry")
        now = retrieval.registration_as_of(self.conn, "00042", "2026-10-31")
        self.assertEqual(now["status"], "conflicting")
        conflict = next(x for x in now["presentations"] if x["status"] == "conflicting")
        self.assertEqual({r["registration_status"] for r in conflict["latest_evidence"]},
                         {"registered", "suspended", "withdrawn"})
        self.assertEqual(conflict["undated_evidence"][0]["registration_status"], "non_renewed")
        self.assertEqual(retrieval.registration_as_of(self.conn, "00042", "2026-08-31")["status"], "unknown")
        historical = retrieval.registration_as_of(self.conn, "00042", "2026-08-31")
        self.assertIn("registered", {r["registration_status"] for r in historical["presentations"][0]["latest_evidence"]})
        self.assertEqual(retrieval.registration_as_of(self.conn, "999", "2026-10-31")["status"], "unknown")
        self.assertEqual(retrieval.registration_as_of(self.conn, "00060", "2026-10-31")["status"], "conflicting")
        adverse = retrieval.registration_evidence(self.conn, "00042", adverse_only=True)
        self.assertEqual({r["registration_status"] for r in adverse}, {"withdrawn", "suspended", "non_renewed"})
        self.assertEqual(next(r["event_on"] for r in adverse if r["role"] == "withdrawal"), date(2026, 10, 15))
        ids = {r["version_id"] for r in retrieval.registration_evidence(self.conn, "00042")}
        self.assertEqual(sorted(map(len, retrieval.compare_editions(self.conn, "00042", ids).values())), [1, 6])

    def test_annual_registration_activity_is_date_evidence_without_snapshot_status(self):
        payload, _, plan = self.fixture("historical")
        plan["series_key"] = "annual"
        plan["edition"] = "2025"
        sheet = next(iter(plan["sheets"].values()))
        sheet["role"] = "registration_activity"
        sheet["observed_on"] = "2025-12-31"
        batch_id = importer.import_workbook(self.conn, payload, "annual-fixture.xlsx", plan, synthetic=True)
        self.approve(batch_id)
        row, = retrieval.registration_evidence(self.conn, "00042")
        self.assertEqual(row["initial_registration_on"], date(2025, 2, 1))
        self.assertEqual(row["observation_date"], date(2025, 12, 31))
        self.assertEqual(retrieval.registration_as_of(self.conn, "00042", "2026-10-31")["status"], "unknown")

    def test_availability_observations_remain_separate(self):
        self.load("availability")
        rows = retrieval.search(self.conn, dci="Molécule-Échantillon")
        self.assertEqual({r["source_section"] for r in rows}, {"Liste Globale", "Spécialité "})
        self.assertEqual({r["availability"] for r in rows}, {"listed"})
        self.assertEqual(len({r["product_key"] for r in rows}), 1)
        self.assertEqual({r["registration_status"] for r in rows}, {None})
        self.assertEqual({r["observation_date"] for r in rows}, {None})

    def test_chunk_rollback_and_resume(self):
        params = self.fixture("registry")
        write_rows = importer.write_rows

        def fail_second_chunk(conn, issuer, rows):
            if rows[0]["source_row"] == 16:
                rows[-1]["registration_status"] = "invalid"
            write_rows(conn, issuer, rows)

        with patch.object(importer, "write_rows", side_effect=fail_second_chunk):
            with self.assertRaises(CheckViolation):
                importer.import_workbook(self.conn, *params, synthetic=True, chunk_size=2)
        result = self.conn.execute("""
            SELECT b.completed_at, s.last_committed_row, count(o.id)
            FROM pharma.import_batches b JOIN pharma.source_sections s ON s.batch_id = b.id
            JOIN pharma.observations o ON o.section_id = s.id
            WHERE b.mapping #>> '{issuer,key}' = %s
            GROUP BY b.completed_at, s.last_committed_row
            """, (self.issuer,)).fetchone()
        self.assertEqual(result, (None, 15, 2))
        self.conn.rollback()
        batch_id = importer.import_workbook(self.conn, *params, synthetic=True, chunk_size=3)
        self.assertEqual(batch_id, importer.import_workbook(self.conn, *params, synthetic=True))
        self.approve(batch_id)
        self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 6)

    def test_atomic_mode_rolls_back_workbook_registration_and_rows(self):
        params = self.fixture("registry")
        write_rows = importer.write_rows

        def fail_second_chunk(conn, issuer, rows):
            if rows[0]["source_row"] == 16:
                rows[-1]["registration_status"] = "invalid"
            write_rows(conn, issuer, rows)

        with patch.object(importer, "write_rows", side_effect=fail_second_chunk):
            with self.assertRaises(CheckViolation):
                importer.import_workbook(self.conn, *params, synthetic=True, chunk_size=2, atomic=True)
        self.assertIsNone(self.conn.execute("SELECT id FROM medical_rag.sources WHERE source_key = %s",
                                            (self.issuer,)).fetchone())
        self.conn.rollback()
        batch = importer.import_workbook(self.conn, *params, synthetic=True, chunk_size=2, atomic=True)
        self.approve(batch)
        self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 6)

    def test_concurrent_same_workbook_and_distinct_edition(self):
        gate = Barrier(3)

        def load(name):
            with connect() as conn:
                gate.wait(timeout=10)
                return importer.import_workbook(conn, *self.fixture(name), synthetic=True, chunk_size=1)

        with ThreadPoolExecutor(max_workers=3) as pool:
            pending = [pool.submit(load, name) for name in ("registry", "historical", "registry")]
            first, old, second = (future.result(timeout=20) for future in pending)
        self.assertEqual(first, second)
        self.assertNotEqual(first, old)
        self.approve(first)
        self.approve(old)
        self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 7)

    def test_source_integrity_header_and_foreign_key(self):
        payload, name, plan = self.fixture("registry")
        with self.assertRaisesRegex(ValueError, "digest"):
            importer.import_workbook(self.conn, payload + b"x", name, plan, synthetic=True)
        plan["sheets"]["Suspension fictive"]["columns"]["B"] = ("Unexpected", "registration_number")
        with self.assertRaisesRegex(ValueError, "Header mismatch"):
            importer.import_workbook(self.conn, payload, name, plan, synthetic=True)
        with self.assertRaises(ForeignKeyViolation), self.conn.transaction():
            self.conn.execute("""
                INSERT INTO pharma.source_sections (batch_id, name, role, header_row, header_cells)
                VALUES (-1, 'Missing batch', 'main_registry', 1, '{}')
                """)
        self.load("registry")
        with self.assertRaises(CheckViolation), self.conn.transaction():
            self.conn.execute("""
                UPDATE pharma.observations SET field_cells = '{"form":"Z999"}'
                WHERE section_id IN (SELECT id FROM pharma.source_sections
                    WHERE name = 'Nomenclature synthétique')
                """)

    def test_unauthorized_and_pending_retrieval(self):
        batch_id = self.load("registry", approve=False)
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(retrieval.search(self.conn, registration="00042"), [])
        self.approve(batch_id)
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 6)
            with self.assertRaises(InsufficientPrivilege), self.conn.transaction():
                self.conn.execute("SELECT * FROM pharma.observations")
            with self.assertRaises(InsufficientPrivilege), self.conn.transaction():
                self.conn.execute("UPDATE pharma.import_batches SET review_state = 'pending'")
        with self.assertRaises(InsufficientPrivilege), self.conn.transaction():
            self.conn.execute("CREATE ROLE pharma_test_untrusted NOLOGIN")
            self.conn.execute("SET LOCAL ROLE pharma_test_untrusted")
            retrieval.search(self.conn, registration="00042")

    def test_research_view_requires_real_asset_and_version_permission(self):
        batch_id = self.load("registry")
        with self.conn.transaction():
            self.conn.execute("UPDATE pharma.import_batches SET synthetic = false WHERE id = %s", (batch_id,))
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(retrieval.search(self.conn, registration="00042"), [])
        with self.conn.transaction():
            version_id, = self.conn.execute("""
                UPDATE medical_rag.document_assets SET use_status = 'allowed'
                WHERE id = (SELECT asset_id FROM pharma.import_batches WHERE id = %s)
                RETURNING version_id
                """, (batch_id,)).fetchone()
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(retrieval.search(self.conn, registration="00042"), [])
        with self.conn.transaction():
            self.conn.execute("UPDATE medical_rag.document_versions SET use_status = 'allowed' WHERE id = %s",
                              (version_id,))
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 6)

    def test_research_view_accepts_standing_academic_authorization_after_review(self):
        from ingestion.academic_policy import OWNER_DECLARATION

        batch_id = self.load("registry", approve=False)
        with self.conn.transaction():
            asset_id, = self.conn.execute("""
                UPDATE pharma.import_batches
                SET synthetic = false,
                    mapping = mapping || jsonb_build_object('authorization', %s::jsonb)
                WHERE id = %s RETURNING asset_id
                """, (json.dumps(OWNER_DECLARATION), batch_id)).fetchone()
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(retrieval.search(self.conn, registration="00042"), [])
        self.approve(batch_id)
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 6)
        with self.conn.transaction():
            prior_approval = {"authority_reference": "Supervisor record", "scope_reference": "Exact synthetic workbook",
                              "approved_on": "2026-12-02"}
            self.conn.execute("""
                UPDATE pharma.import_batches
                SET mapping = mapping || jsonb_build_object('authorization', %s::jsonb) WHERE id = %s
                """, (json.dumps(prior_approval), batch_id))
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 6)
        # Historical test correction (Policy Contract v3): legacy use_status = 'restricted'
        # records descriptive source/licensing provenance only and MUST NOT override valid
        # in-scope batch authorization (including authority_reference).
        with self.conn.transaction():
            self.conn.execute("UPDATE medical_rag.document_assets SET use_status = 'restricted' WHERE id = %s",
                              (asset_id,))
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 6)
        # Conversely, (a) an explicit denial blocks even when batch authorization is present...
        with self.conn.transaction():
            self.conn.execute("""
                UPDATE medical_rag.document_assets
                SET academic_metadata = '{"academic_authorization": {"academic_processing_allowed": false}}'::jsonb
                WHERE id = %s
                """, (asset_id,))
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(retrieval.search(self.conn, registration="00042"), [])
        # ...and (b) a confirmed or unresolved concrete processing restriction also blocks.
        confirmed_restriction = {
            "code": "concrete_processing_restriction",
            "scope": "INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH",
            "basis": "Binding data-use agreement clause barring automated indexing",
            "locator": "DUA §4.2",
            "category": "contractual_processing_prohibition",
            "evidence": {
                "quote": "Recipient shall not index or extract structured tables.",
                "source_locator": "DUA §4.2, page 2",
                "provenance": "signed_dua",
            },
            "affected_asset": "registry.xlsx",
            "affected_operations": ["all_internal_processing"],
            "applicability": "confirmed",
            "review_status": "verified",
        }
        unresolved_restriction = {
            **confirmed_restriction,
            "applicability": "unresolved",
            "review_status": "unverified",
        }
        for entry in (confirmed_restriction, unresolved_restriction):
            with self.conn.transaction():
                self.conn.execute("""
                    UPDATE medical_rag.document_assets
                    SET academic_metadata = jsonb_build_object('processing_restrictions', jsonb_build_array(%s::jsonb))
                    WHERE id = %s
                    """, (json.dumps(entry), asset_id))
                self.conn.execute("SET LOCAL ROLE pharma_research")
                self.assertEqual(retrieval.search(self.conn, registration="00042"), [])
        with self.conn.transaction():
            self.conn.execute("UPDATE medical_rag.document_assets SET academic_metadata = '{}'::jsonb WHERE id = %s",
                              (asset_id,))
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(len(retrieval.search(self.conn, registration="00042")), 6)

    def reviewed_pdf_fixture(self):
        workbook_batch = self.load("historical", approve=False)
        with pymupdf.open() as pdf:
            pdf.new_page()
            pdf.new_page()
            page = pdf.new_page()
            page.insert_text((10, 35), "Agent fictif", fontsize=8)
            page.insert_text((65, 35), "0,5 mg", fontsize=8)
            payload = pdf.tobytes(no_new_id=True)
        digest = sha256(payload).digest()
        with self.conn.transaction():
            asset_id, = self.conn.execute("""
                INSERT INTO medical_rag.document_assets (version_id, sha256, storage_uri, media_type,
                    byte_size, role)
                SELECT a.version_id, %s, 'synthetic.pdf', 'application/pdf', %s, 'annex'
                FROM pharma.import_batches b JOIN medical_rag.document_assets a ON a.id = b.asset_id
                WHERE b.id = %s RETURNING id
                """, (digest, len(payload), workbook_batch)).fetchone()
        manifest = {"format_version": 1, "asset_id": asset_id, "sha256": digest.hex(),
                    "list_key": "synthetic-list", "rows": [
            {"physical_page": 3, "printed_page": "2", "table": "Table A", "row": 4,
             "field_cells": {"dci_name": "R4C1", "strength_original": "R4C2"},
             "cells": {"R4C1": {"value": "Agent fictif", "bbox": [10, 20, 58, 40]},
                       "R4C2": {"value": "0,5 mg", "bbox": [65, 20, 100, 40]}},
             "review": {"state": "accepted", "method": "visual_cell_review", "reviewer": "Fixture",
                        "reference": "Test adjudication", "reviewed_on": "2026-12-02"}}
        ]}
        return manifest, payload

    def test_standing_authorized_reviewed_pdf_imports_without_open_grant(self):
        conn = self.open_staging()
        with patch.object(self, "conn", conn):
            manifest, payload = self.reviewed_pdf_fixture()
            manifest["authorization"] = dict(OWNER_DECLARATION)
            batch_id = import_essential_pdf(conn, manifest, payload, synthetic=False)
            workbook, name, plan = self.fixture("registry")
            plan["authorization"] = dict(OWNER_DECLARATION)
            workbook_batch = importer.import_workbook(conn, workbook, name, plan, synthetic=False)
            self.assertEqual(retrieval.search(conn, dci="Agent fictif"), [])
            self.assertEqual(retrieval.search(conn, registration="00042"), [])
            for approved in (batch_id, workbook_batch):
                self.approve(approved)
            with conn.transaction():
                conn.execute("SET LOCAL ROLE pharma_research")
                self.assertEqual(len(retrieval.search(conn, dci="Agent fictif")), 1)
                self.assertEqual(len(retrieval.search(conn, registration="00042")), 6)

    def test_batch_authorized_workbook_and_pdf_across_all_use_statuses_and_copyright_note(self):
        copyright_note = "© 2026 Publisher. All rights reserved."
        supervisor_auth = {**OWNER_DECLARATION, "authorization_basis": "SUPERVISOR_AUTHORIZATION"}
        authority_ref = {
            "authority_reference": "Supervisor approval",
            "scope_reference": "In-scope academic batch",
            "approved_on": "2026-12-02",
        }
        authorizations = (
            ("owner", OWNER_DECLARATION),
            ("supervisor", supervisor_auth),
            ("authority_reference", authority_ref),
        )
        conn = self.open_staging()
        with patch.object(self, "conn", conn):
            for _, auth in authorizations:
                for status in ("allowed", "unknown", "restricted", "prohibited"):
                    manifest, pdf_payload = self.reviewed_pdf_fixture()
                    workbook, name, plan = self.fixture("registry")
                    digest = sha256(workbook).digest()
                    with conn.transaction():
                        _, wb_asset_id = importer.register_workbook(conn, plan, name, digest, len(workbook))
                        conn.execute("""
                            UPDATE medical_rag.document_versions
                            SET use_status = %s, license_note = %s
                            WHERE id IN (
                                SELECT version_id FROM medical_rag.document_assets WHERE id = ANY(%s)
                            )
                            """, (status, copyright_note, [manifest["asset_id"], wb_asset_id]))
                        conn.execute("""
                            UPDATE medical_rag.document_assets
                            SET use_status = %s, license_note = %s
                            WHERE id = ANY(%s)
                            """, (status, copyright_note, [manifest["asset_id"], wb_asset_id]))
                    manifest["authorization"] = copy.deepcopy(auth)
                    plan["authorization"] = copy.deepcopy(auth)
                    pdf_batch = import_essential_pdf(conn, manifest, pdf_payload, synthetic=False)
                    wb_batch = importer.import_workbook(conn, workbook, name, plan, synthetic=False)
                    self.approve(pdf_batch)
                    self.approve(wb_batch)
                    with conn.transaction():
                        conn.execute("SET LOCAL ROLE pharma_research")
                        self.assertEqual(len(retrieval.search(conn, dci="Agent fictif")), 1)
                        self.assertEqual(len(retrieval.search(conn, registration="00042")), 6)
                    self.clear(conn)

    def test_synthetic_and_non_synthetic_consistency_for_restricted_authorized_assets(self):
        copyright_note = "© 2026 Publisher. All rights reserved."
        conn = self.open_staging()
        with patch.object(self, "conn", conn):
            for synthetic in (True, False):
                manifest, pdf_payload = self.reviewed_pdf_fixture()
                workbook, name, plan = self.fixture("registry")
                digest = sha256(workbook).digest()
                with conn.transaction():
                    _, wb_asset_id = importer.register_workbook(conn, plan, name, digest, len(workbook))
                    conn.execute("""
                        UPDATE medical_rag.document_versions
                        SET use_status = 'restricted', license_note = %s
                        WHERE id IN (
                            SELECT version_id FROM medical_rag.document_assets WHERE id = ANY(%s)
                        )
                        """, (copyright_note, [manifest["asset_id"], wb_asset_id]))
                    conn.execute("""
                        UPDATE medical_rag.document_assets
                        SET use_status = 'restricted', license_note = %s,
                            academic_metadata = jsonb_build_object('academic_authorization', %s::jsonb)
                        WHERE id = ANY(%s)
                        """, (copyright_note, json.dumps(OWNER_DECLARATION), [manifest["asset_id"], wb_asset_id]))
                manifest["authorization"] = dict(OWNER_DECLARATION)
                plan["authorization"] = dict(OWNER_DECLARATION)
                pdf_batch = import_essential_pdf(conn, manifest, pdf_payload, synthetic=synthetic)
                wb_batch = importer.import_workbook(conn, workbook, name, plan, synthetic=synthetic)
                self.approve(pdf_batch)
                self.approve(wb_batch)
                with conn.transaction():
                    conn.execute("SET LOCAL ROLE pharma_research")
                    self.assertEqual(len(retrieval.search(conn, dci="Agent fictif")), 1)
                    self.assertEqual(len(retrieval.search(conn, registration="00042")), 6)
                with conn.transaction():
                    conn.execute("""
                        UPDATE medical_rag.document_assets
                        SET academic_metadata = '{"academic_authorization": {"academic_processing_allowed": false}}'::jsonb
                        WHERE id = ANY(%s)
                        """, ([manifest["asset_id"], wb_asset_id],))
                    conn.execute("SET LOCAL ROLE pharma_research")
                    self.assertEqual(retrieval.search(conn, dci="Agent fictif"), [])
                    self.assertEqual(retrieval.search(conn, registration="00042"), [])
                self.clear(conn)

    def test_research_view_exposes_approved_standing_authorized_pdf(self):
        manifest, payload = self.reviewed_pdf_fixture()
        manifest["authorization"] = dict(OWNER_DECLARATION)
        batch_id = import_essential_pdf(self.conn, manifest, payload, synthetic=True)
        with self.conn.transaction():
            self.conn.execute("UPDATE pharma.import_batches SET synthetic = false WHERE id = %s", (batch_id,))
        self.assertEqual(retrieval.search(self.conn, dci="Agent fictif"), [])
        self.approve(batch_id)
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE pharma_research")
            self.assertEqual(len(retrieval.search(self.conn, dci="Agent fictif")), 1)

    def test_only_visually_reviewed_essential_pdf_rows(self):
        manifest, payload = self.reviewed_pdf_fixture()
        digest = sha256(payload).digest()
        bad = copy.deepcopy(manifest)
        bad["rows"][0]["review"]["state"] = "ocr_candidate"
        with self.assertRaisesRegex(ValueError, "visual adjudication"):
            import_essential_pdf(self.conn, bad, payload, synthetic=True)
        bad = copy.deepcopy(manifest)
        bad["rows"][0]["cells"]["R4C2"]["bbox"][2] = 10000
        with self.assertRaisesRegex(ValueError, "outside"):
            import_essential_pdf(self.conn, bad, payload, synthetic=True)
        with self.assertRaisesRegex(ValueError, "manifest digest"):
            import_essential_pdf(self.conn, manifest, payload + b"different bytes", synthetic=True)
        batch_id = import_essential_pdf(self.conn, manifest, payload, synthetic=True)
        self.assertEqual(import_essential_pdf(self.conn, manifest, payload, synthetic=True), batch_id)
        self.approve(batch_id)
        row, = retrieval.search(self.conn, dci="Agent fictif")
        self.assertEqual((row["physical_page"], row["printed_page"], row["source_row"]), (3, "2", 4))
        self.assertEqual(row["source_sha256"], digest.hex())
        self.assertEqual(row["essential_list"], "synthetic-list")
        self.assertIsNone(row["registration_status"])
        self.assertIsNone(row["availability"])
        self.assertEqual(row["cells"]["R4C2"]["bbox"], [65, 20, 100, 40])
