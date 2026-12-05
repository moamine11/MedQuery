"""Independent regression and cross-layer contract tests for the second audit fixes."""

import csv
from hashlib import sha256
import importlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from uuid import uuid4

from psycopg.types.json import Jsonb
import pymupdf

from ingestion.academic_policy import (
    OWNER_DECLARATION,
    documented_restriction,
    manifest_processing_decision,
    processing_decision,
)
from ingestion.adapters import ADAPTERS, generic_csv
from ingestion.chunking import TokenCounter, chunk_pages, write_jsonl
from ingestion.embeddings import embed_chunks, get_model_spec
from ingestion.extraction.normalize import assemble_normalized
from ingestion.extraction.selection import build_selection_manifest, select, select_from_manifest
from ingestion.hpc_v2 import approved_assets
from ingestion.metadata import validate
from ingestion.pipeline import intake
from ingestion.storage import load_pipeline_outputs, research_retrieve
from ingestion.transfer import build_transfer_inventory
from integration_database import connect
from test_embeddings import _FakeEncoder
from test_ingestion import pdf_bytes, record


PDFINFO = shutil.which("pdfinfo")


def _make_pdf(path: Path, text: str = "Clinical guidance content for audit regression test."):
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((48, 72), text, fontsize=10)
        pdf.save(path)
    payload = path.read_bytes()
    return {"bytes": len(payload), "pages": 1, "sha256": sha256(payload).hexdigest()}


class AuditDefectRegressionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.collection = "therapeutic_guidelines"

    def _entry_and_plan(self, rec_id="REC-1", *, auth="OMIT", reuse=None, plan_extra=None, meta_extra=None):
        pdf_path = self.root / f"{rec_id}.pdf"
        obs = _make_pdf(pdf_path)
        rec = record(rec_id, f"{rec_id}.pdf", categories=[self.collection])
        if auth != "OMIT":
            rec["academic_authorization"] = auth
        if reuse is not None:
            rec["reuse"] = reuse
        if meta_extra:
            rec.update(meta_extra)
        normalized, issues = validate(rec)
        meta = normalized or rec
        entry = {
            "collection": self.collection,
            "validation_state": "valid",
            "classification": "international_clinical_candidate",
            "metadata": meta,
            "original_metadata": rec,
            "observations": {f"{rec_id}.pdf": obs},
        }
        plan_row = {
            "collection": self.collection,
            "record_id": rec_id,
            "asset_path": f"{rec_id}.pdf",
            "asset_role": "primary",
            "technical_extraction_eligible": True,
            **obs,
        }
        if plan_extra:
            plan_row.update(plan_extra)
        return entry, plan_row, obs

    def _build_manifest(self, pairs, *, batch_auth=None):
        inv = self.root / "inventory.jsonl"
        plan = self.root / "plan.json"
        manifest_path = self.root / "manifest.json"
        inv.write_text("".join(json.dumps(e) + "\n" for e, _, _ in pairs), encoding="utf-8")
        plan_obj = {"collection_roots": {self.collection: str(self.root)}, "assets": [p for _, p, _ in pairs]}
        if batch_auth is not None:
            plan_obj["academic_authorization"] = batch_auth
        plan.write_text(json.dumps(plan_obj), encoding="utf-8")
        manifest = build_selection_manifest(plan, {self.collection: inv}, root=self.root)
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return inv, manifest_path, manifest

    # --- Defect 1: .eligible vs .blockers ---

    def test_defect1_unauthorized_unknown_license_rejected_at_all_python_boundaries(self):
        entry, plan_row, obs = self._entry_and_plan("UNAUTH-1", auth="OMIT", reuse={"use_status": "unknown"})
        decision = processing_decision(entry["metadata"], entry["metadata"]["assets"][0])
        self.assertFalse(decision.eligible)
        self.assertFalse(decision.authorized)

        inv, manifest_path, manifest = self._build_manifest([(entry, plan_row, obs)])
        # select() must route unauthorized asset to review/excluded, never select it.
        selected, excluded = select(inv, None, ["UNAUTH-1"], [])
        self.assertEqual(selected, [])
        self.assertEqual(len(excluded), 1)

        # build_selection_manifest() must exclude unauthorized unknown-license asset.
        self.assertEqual(manifest["eligible_assets"], [])
        self.assertEqual(len(manifest["excluded_assets"]), 1)

        # Tampered manifest with unauthorized asset in eligible_assets must be rejected by every consumer.
        tampered = {
            "schema_version": 1,
            "v2_scope": "future_private_academic_V2_delta",
            "v2_phase": "1-academic-revision",
            "collection_roots": {self.collection: str(self.root)},
            "eligible_assets": [{
                "asset_key": "MQ-V2-UNAUTH-1",
                "record_id": "MQ-V2-UNAUTH-1",
                "primary_asset_key": "MQ-V2-UNAUTH-1",
                "annex_asset_keys": [],
                "collection": self.collection,
                "collection_root": str(self.root),
                "asset_path": "UNAUTH-1.pdf",
                "asset_role": "primary",
                "sha256": obs["sha256"],
                "bytes": obs["bytes"],
                "pages": 1,
                "language": "fr",
                "document_use_status": "unknown",
                "asset_use_status": "unknown",
                "v2_pilot_only": False,
                "v2_hpc": {"private_academic_hpc_processing": "conditional_private_academic"},
            }],
            "excluded_assets": [],
        }
        tampered_path = self.root / "tampered.json"
        tampered_path.write_text(json.dumps(tampered), encoding="utf-8")

        with self.assertRaises(ValueError):
            select_from_manifest(tampered_path, [], [], root=self.root)
        with self.assertRaises(ValueError):
            build_transfer_inventory(tampered_path, root=self.root)
        approval = {"transfer_authorized": True, "source_selection_sha256": "x",
                    "transfer_ready_assets": [{"asset_key": "MQ-V2-UNAUTH-1", "sha256": obs["sha256"]}]}
        with self.assertRaises(ValueError):
            approved_assets(tampered, approval, "x")

    def test_defect1_unauthorized_database_loading_and_retrieval_blocked(self):
        conn = connect()
        self.addCleanup(conn.close)
        self.enterContext(conn.transaction(force_rollback=True))

        # Direct SQL contract must return False when no auth and unknown reuse.
        unblocked, = conn.execute(
            "SELECT medical_rag.academic_pair_unblocked('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown')"
        ).fetchone()
        self.assertFalse(unblocked)

        entry, plan_row, obs = self._entry_and_plan(f"UNAUTH-DB-{uuid4().hex[:8]}", auth="OMIT", reuse={"use_status": "unknown"})
        rec_id = entry["metadata"]["record_id"]
        inv_path = self.root / "db_inv.jsonl"
        inv_path.write_text(json.dumps(entry) + "\n", encoding="utf-8")
        ext_dir, chk_dir, emb_dir = self.root / "ext", self.root / "chk", self.root / "emb"
        ext_dir.mkdir()
        chk_dir.mkdir()
        text = (
            "Unauthorized clinical document text used strictly for negative control testing of storage and retrieval. "
            * 10
        ).strip()
        page = {
            "asset_key": rec_id, "record_id": rec_id, "asset_sha256": obs["sha256"],
            "source_path": f"{rec_id}.pdf", "language": "fr", "physical_page": 1,
            "printed_page_label": "1", "status": "extracted", "source_text": text,
            "blocks": [{"block_key": f"{rec_id}:1:b1", "kind": "paragraph", "status": "extracted",
                        "char_start": 0, "char_end": len(text), "bbox": [0.1, 0.1, 0.8, 0.2], "text": text}],
            "tables": [], "figures": [],
        }
        assemble_normalized(page)
        write_jsonl(ext_dir / "pages.jsonl", [page])
        write_jsonl(ext_dir / "sections.jsonl", [])
        chunks, _ = chunk_pages([page], sections=[], counter=TokenCounter(fallback=True), min_tokens=5, target_tokens=20, max_tokens=100)
        write_jsonl(chk_dir / "chunks.jsonl", chunks)
        embed_chunks(chunks, emb_dir, encoder=_FakeEncoder(get_model_spec()), device="cpu", local_files_only=True)
        vec = json.loads((emb_dir / "chunk_embeddings.jsonl").read_text().splitlines()[0])["embedding"]

        manifest_path = self.root / "db_manifest.json"
        manifest_path.write_text(json.dumps({
            "schema_version": 1,
            "inventories": {self.collection: str(inv_path)},
            "eligible_assets": [{
                "asset_key": rec_id, "record_id": rec_id, "collection": self.collection,
                "asset_path": f"{rec_id}.pdf", "asset_role": "primary", "sha256": obs["sha256"],
                "bytes": obs["bytes"], "pages": 1, "language": "fr",
                "document_use_status": "unknown", "asset_use_status": "unknown",
            }],
        }), encoding="utf-8")

        with self.assertRaises(ValueError):
            load_pipeline_outputs(conn, manifest_path=manifest_path, extract_dir=ext_dir, chunk_dir=chk_dir, embed_dir=emb_dir)

        # Even if inserted directly into SQL tables without authorization, research_retrieve must NOT return it.
        src_id, = conn.execute(
            "INSERT INTO medical_rag.sources (source_key, name, kind) VALUES (%s, 'Test', 'unknown') RETURNING id",
            (f"src-{rec_id}",),
        ).fetchone()
        doc_id, = conn.execute(
            "INSERT INTO medical_rag.documents (issuer_id, identity_key, canonical_title, language_tag) VALUES (%s, %s, 'T', 'fr') RETURNING id",
            (src_id, rec_id),
        ).fetchone()
        ver_id, = conn.execute(
            "INSERT INTO medical_rag.document_versions (document_id, revision_key, title_as_published) VALUES (%s, 'r1', 'T') RETURNING id",
            (doc_id,),
        ).fetchone()
        asset_id, = conn.execute(
            "INSERT INTO medical_rag.document_assets (version_id, sha256, storage_uri, media_type, byte_size, role) VALUES (%s, decode(%s, 'hex'), 'medquery://test/u.pdf', 'application/pdf', 10, 'primary') RETURNING id",
            (ver_id, obs["sha256"]),
        ).fetchone()
        ext_id, = conn.execute(
            "INSERT INTO medical_rag.extractions (version_id, pipeline_name, pipeline_version, input_fingerprint, config_fingerprint) VALUES (%s, 'p', 'v', decode(%s, 'hex'), decode(%s, 'hex')) RETURNING id",
            (ver_id, obs["sha256"], obs["sha256"]),
        ).fetchone()
        conn.execute("INSERT INTO medical_rag.extraction_assets VALUES (%s, %s, %s)", (ext_id, asset_id, ver_id))
        page_id, = conn.execute(
            "INSERT INTO medical_rag.extracted_pages (extraction_id, asset_id, page_index, source_text) VALUES (%s, %s, 1, %s) RETURNING id",
            (ext_id, asset_id, text),
        ).fetchone()
        chk_id, = conn.execute(
            "INSERT INTO medical_rag.chunks (extraction_id, ordinal, language_tag, retrieval_text) VALUES (%s, 1, 'fr', %s) RETURNING id",
            (ext_id, text),
        ).fetchone()
        conn.execute(
            "INSERT INTO medical_rag.chunk_spans (chunk_id, span_no, extraction_id, page_id, char_start, char_end, bbox) VALUES (%s, 1, %s, %s, 0, %s, '[0.1,0.1,0.8,0.2]'::jsonb)",
            (chk_id, ext_id, page_id, len(text)),
        )
        conn.execute("UPDATE medical_rag.extractions SET status = 'completed' WHERE id = %s", (ext_id,))
        spec = get_model_spec()
        model_id, = conn.execute(
            """
            INSERT INTO medical_rag.embedding_models (provider, model_name, model_revision, input_profile, dimensions, distance_metric, is_external)
            VALUES (%s, %s, %s, %s, %s, %s, false)
            ON CONFLICT (provider, model_name, model_revision, input_profile, dimensions, distance_metric) DO UPDATE SET is_external = false
            RETURNING id
            """,
            (spec["provider"], spec["model_name"], spec["model_revision"], spec["input_profile"], spec["dimensions"], spec["distance_metric"]),
        ).fetchone()
        conn.execute(
            "INSERT INTO medical_rag.chunk_embeddings (chunk_id, model_id, dimensions, distance_metric, embedding, input_sha256) VALUES (%s, %s, %s, %s, %s::public.vector, decode(%s, 'hex'))",
            (chk_id, model_id, spec["dimensions"], spec["distance_metric"], "[" + ",".join(repr(float(x)) for x in vec) + "]", obs["sha256"]),
        )
        hits = research_retrieve(conn, vec, allow_research_only=True, limit=50)
        self.assertFalse(any(h["chunk_id"] == chk_id for h in hits))

    # --- Defect 2: Five invalid plan promotions & unrecognized exclusions ---

    def test_defect2_five_non_licensing_exclusions_and_unknown_reasons_never_promoted(self):
        for reason in (
            "unrelated_textbook",
            "administration_publicity_methodology",
            "corrupt_pdf",
            "duplicate_new_bytes",
            "not_in_reviewed_clinical_delta",
            "unrecognized_editorial_hold_xyz",
            "local_rights_unresolved|clinical_safety",
        ):
            with self.subTest(reason=reason):
                entry, plan_row, obs = self._entry_and_plan(
                    f"EXCL-{abs(hash(reason)) % 100000}",
                    auth=dict(OWNER_DECLARATION),
                    plan_extra={"technical_extraction_eligible": False, "exclusion_or_hold_reason": reason},
                )
                _, _, manifest = self._build_manifest([(entry, plan_row, obs)])
                self.assertEqual(manifest["eligible_assets"], [], f"{reason} was incorrectly promoted!")
                self.assertEqual(len(manifest["excluded_assets"]), 1)

    # --- Defect 3: Dataset generator KeyError & missing scientific_review ---

    def test_defect3_dynamic_restriction_without_key_and_inventory_shaped_readiness(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docs/ingestion"))
        try:
            revision = importlib.import_module("revise_v2_academic")
        finally:
            sys.path.pop(0)

        # 3.1: Dynamic restriction inferred via node_restrictions without materialized processing_restrictions key
        row_dyn = {
            "candidate_id": "DYN-RESTR-1",
            "catalog_only": False,
            "disposition": revision.PENDING,
            "academic_authorization": dict(OWNER_DECLARATION),
            "decision": "Pending",
            "adapter_context": {
                "original_csv_row": {
                    "document_id": "MQ-TG-NICE-CG999",
                    "rights_evidence_url": "https://www.nice.org.uk/terms-and-conditions",
                    "ai_reuse_condition": "Project AI and international use require NICE approval and licence.",
                }
            },
        }
        revision.apply_academic_policy(row_dyn)
        self.assertEqual(row_dyn["disposition"], revision.RESTRICTED)
        self.assertIn("restriction_materialization_required", row_dyn["decision"])

        # 3.1b: Explicit null or empty processing_restrictions must not crash
        row_null = {
            "candidate_id": "NULL-RESTR-1",
            "catalog_only": False,
            "disposition": revision.PENDING,
            "academic_authorization": dict(OWNER_DECLARATION),
            "decision": "Pending",
            "processing_restrictions": None,
            "prior_reasons": ["corrupt_pdf"],
        }
        revision.apply_academic_policy(row_null)
        self.assertNotEqual(row_null["disposition"], revision.SELECTED)

        # 3.2: Real inventory-shaped new candidate WITHOUT scientific_review field, WITH equivalent acceptance evidence
        accepted_inventory_row = {
            "candidate_id": "MQ-V2-INV-ACCEPTED",
            "cohort": "new_collections",
            "catalog_only": False,
            "disposition": revision.PENDING,
            "decision": "Held only for unresolved local rights",
            "academic_authorization": dict(OWNER_DECLARATION),
            "prior_reasons": ["local_rights_unresolved"],
            "technical_state": "readable",
            "corpus_lane": "current_reference",
            "title_state": "reviewed",
            "language_state": "verified_on_document",
            "source": {"issuer": {"name": "WHO", "kind": "intergovernmental"}, "evidence_level": "official_record_matches"},
            "path": "prof_resources/who/sample.pdf",
            "language": "en",
            "bytes": 1234,
            "physical_pages": 10,
            "sha256": "a" * 64,
        }
        revision.apply_academic_policy(accepted_inventory_row)
        self.assertEqual(accepted_inventory_row["disposition"], revision.SELECTED)

        # 3.2b: Candidate WITHOUT scientific acceptance evidence must route to scientific_or_technical_review
        unreviewed_row = {
            "candidate_id": "MQ-V2-INV-UNREVIEWED",
            "cohort": "new_collections",
            "catalog_only": False,
            "disposition": revision.PENDING,
            "decision": "Held for rights and unverified edition",
            "academic_authorization": dict(OWNER_DECLARATION),
            "prior_reasons": ["local_rights_unresolved"],
            "technical_state": "readable",
            "corpus_lane": "current_reference",
            "title_state": "acquisition_label",
            "language_state": "audit_hint",
            "source": {"issuer": "Unknown Society", "evidence_level": "local_audit"},
            "path": "prof_resources/other/sample.pdf",
            "language": "en",
            "bytes": 1234,
            "physical_pages": 10,
            "sha256": "b" * 64,
        }
        revision.apply_academic_policy(unreviewed_row)
        self.assertEqual(unreviewed_row["disposition"], "scientific_or_technical_review")

    def test_defect4_python_authorization_precedence_and_null_semantics(self):
        denied_auth = {**OWNER_DECLARATION, "academic_processing_allowed": False}
        out_of_scope_auth = {**OWNER_DECLARATION, "usage_scope": "COMMERCIAL_DISTRIBUTION"}
        malformed_auth = {"authorization_status": "USER_AUTHORIZED"}

        # Null asset/record auth falls through to valid batch auth
        dec = processing_decision(
            {"academic_authorization": None, "reuse": {"use_status": "unknown"}},
            {"academic_authorization": None, "reuse": {"use_status": "unknown"}},
            batch_authorization=dict(OWNER_DECLARATION),
        )
        self.assertTrue(dec.eligible)
        self.assertEqual(dec.authorization_basis, "batch_academic_authorization")

        # Explicit asset denial cannot be overridden by valid record or batch auth
        dec_denied = processing_decision(
            {"academic_authorization": dict(OWNER_DECLARATION), "reuse": {"use_status": "unknown"}},
            {"academic_authorization": denied_auth, "reuse": {"use_status": "unknown"}},
            batch_authorization=dict(OWNER_DECLARATION),
        )
        self.assertFalse(dec_denied.eligible)
        self.assertIn("authorization_denied", dec_denied.blockers)

        # Out-of-scope or malformed auth cannot be overridden by batch auth
        dec_oos = processing_decision(
            {"academic_authorization": out_of_scope_auth, "reuse": {"use_status": "unknown"}},
            {"reuse": {"use_status": "unknown"}},
            batch_authorization=dict(OWNER_DECLARATION),
        )
        self.assertFalse(dec_oos.eligible)
        self.assertIn("authorization_out_of_scope", dec_oos.blockers)

        dec_mal = processing_decision(
            {"reuse": {"use_status": "unknown"}},
            {"academic_authorization": malformed_auth, "reuse": {"use_status": "unknown"}},
            batch_authorization=dict(OWNER_DECLARATION),
        )
        self.assertFalse(dec_mal.eligible)
        self.assertIn("authorization_malformed", dec_mal.blockers)

        # Concrete restriction cannot be overridden by batch or asset auth
        dec_restr = processing_decision(
            {"academic_authorization": dict(OWNER_DECLARATION), "reuse": {"use_status": "unknown"}},
            {
                "academic_authorization": dict(OWNER_DECLARATION),
                "reuse": {"use_status": "unknown"},
                "processing_restrictions": [
                    documented_restriction("concrete_processing_restriction", "No AI processing", "page=1",
                        category="ai_tdm_reservation", evidence={"quote": "No AI processing", "source_locator": "page=1", "provenance": "synthetic fixture"},
                        affected_asset="fixture.pdf", affected_operations=["all_internal_processing"],
                        applicability="confirmed", review_status="verified")
                ],
            },
            batch_authorization=dict(OWNER_DECLARATION),
        )
        self.assertFalse(dec_restr.eligible)
        self.assertIn("permission_restricted_or_prohibited", dec_restr.blockers)

    # --- Defect 4: Python & SQL contract divergence ---

    def test_defect4_cross_layer_authorization_precedence_matrix(self):
        conn = connect()
        self.addCleanup(conn.close)

        owner = dict(OWNER_DECLARATION)
        supervisor = {**OWNER_DECLARATION, "authorization_basis": "SUPERVISOR_AUTHORIZATION"}
        denied_flag = {**OWNER_DECLARATION, "academic_processing_allowed": False}
        denied_status = {**OWNER_DECLARATION, "authorization_status": "DENIED"}
        out_of_scope = {**OWNER_DECLARATION, "usage_scope": "PUBLIC_REDISTRIBUTION"}
        malformed_int = {**OWNER_DECLARATION, "academic_processing_allowed": 1}
        malformed_str = "authorized"
        auth_ref = {"authority_reference": "Supervisor memo", "scope_reference": "Batch 1", "approved_on": "2026-12-03"}

        # Explicit contract assertions across asset, version, batch levels
        cases = [
            # (asset_auth, version_auth, batch_auth, asset_status, version_status, restricted, expected_eligible, label)
            ("ABSENT", "ABSENT", None, "unknown", "unknown", False, False, "no_auth_unknown_status"),
            ("ABSENT", "ABSENT", None, "allowed", "allowed", False, True, "publisher_allowed_both"),
            ("ABSENT", "ABSENT", None, "allowed", "unknown", False, False, "publisher_allowed_partial"),
            (None, owner, None, "unknown", "unknown", False, True, "null_asset_valid_version"),
            (None, None, owner, "unknown", "unknown", False, True, "null_asset_null_version_valid_batch"),
            (owner, None, None, "restricted", "prohibited", False, True, "valid_asset_overrides_legacy_use_status"),
            (denied_flag, None, owner, "unknown", "unknown", False, False, "asset_denial_blocks_batch"),
            (denied_status, owner, owner, "unknown", "unknown", False, False, "asset_status_denial_blocks_all"),
            (out_of_scope, owner, owner, "unknown", "unknown", False, False, "asset_out_of_scope_blocks_all"),
            (malformed_int, owner, None, "unknown", "unknown", False, False, "malformed_int_blocks"),
            (malformed_str, owner, None, "unknown", "unknown", False, False, "malformed_str_blocks"),
            ("ABSENT", "ABSENT", owner, "restricted", "unknown", False, True, "batch_authorization_overrides_descriptive_restricted_status"),
            ("ABSENT", "ABSENT", auth_ref, "unknown", "unknown", False, True, "valid_batch_reference"),
            (owner, "ABSENT", None, "unknown", "unknown", True, False, "version_restriction_blocks_asset_auth"),
        ]
        for a_auth, v_auth, b_auth, a_st, v_st, restricted, expected, label in cases:
            with self.subTest(label=label):
                asset = {"reuse": {"use_status": a_st}}
                version = {"reuse": {"use_status": v_st}}
                if a_auth != "ABSENT":
                    asset["academic_authorization"] = a_auth
                if v_auth != "ABSENT":
                    version["academic_authorization"] = v_auth
                if restricted:
                    version["processing_restrictions"] = [documented_restriction(
                        "clinical_safety", "Safety issue", "Case S1 p.1"
                    )]
                py_dec = processing_decision(version, asset, batch_authorization=b_auth)
                sql_allowed, = conn.execute(
                    "SELECT medical_rag.academic_pair_unblocked(%s, %s, %s, %s, %s)",
                    (Jsonb(asset), Jsonb(version), a_st, v_st, Jsonb(b_auth) if b_auth is not None else None),
                ).fetchone()
                self.assertEqual(py_dec.eligible, expected, f"Python mismatch for {label}: {py_dec}")
                self.assertEqual(sql_allowed, expected, f"SQL mismatch for {label}")
                self.assertEqual(py_dec.eligible, sql_allowed, f"Python/SQL divergence for {label}")

    # --- Adapter & schema coverage gaps ---

    @unittest.skipUnless(PDFINFO, "Poppler pdfinfo must be installed")
    def test_adapter_propagation_and_schema_publisher_rights(self):
        # 1. Generic CSV with supplied_local provenance propagates standing authorization; external does not
        csv_root = self.root / "csv_col"
        csv_root.mkdir()
        (csv_root / "supplied.pdf").write_bytes(pdf_bytes("s"))
        (csv_root / "external.pdf").write_bytes(pdf_bytes("e"))
        meta_csv = csv_root / "metadata.csv"
        with meta_csv.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows([
                ["record_id", "path", "title", "issuer", "origin"],
                ["SUP-1", "supplied.pdf", "Supplied Guide", "Ministry", "supplied_local"],
                ["EXT-1", "external.pdf", "External Unverified", "Third Party", ""],
            ])
        res = intake(csv_root, "therapeutic_guidelines", generic_csv, meta_csv, PDFINFO, workers=1)
        by_id = {e["metadata"]["record_id"]: e["metadata"] for e in res["inventory"]}
        self.assertEqual(by_id["SUP-1"].get("academic_authorization", {}).get("authorization_status"), "USER_AUTHORIZED")
        self.assertNotIn("academic_authorization", by_id["EXT-1"])

        # 2. Treatment protocols adapter propagates standing authorization on Tier 1/2 supplied handoffs
        tp_root = self.root / "tp_col"
        tp_path = tp_root / "1_official_algeria/oncology/DZ_onco_colon-cancer-manual_na_fr.pdf"
        tp_path.parent.mkdir(parents=True)
        tp_path.write_bytes(pdf_bytes("tp"))
        tp_res = intake(tp_root, "treatment_protocols", ADAPTERS["treatment-protocols"], None, PDFINFO, workers=1)
        tp_meta = tp_res["inventory"][0]["metadata"]
        self.assertEqual(tp_meta.get("academic_authorization", {}).get("authorization_status"), "USER_AUTHORIZED")

        # 3. Schema allows descriptive broader publisher rights alongside standing academic authorization
        rec = record("CC-BY-1", academic_authorization={
            **OWNER_DECLARATION,
            "public_redistribution_rights": "ALLOWED",
            "commercial_use": "ALLOWED",
        }, reuse={
            "use_status": "allowed",
            "public_redistribution_status": "allowed",
            "commercial_reuse_status": "allowed",
            "license_code": "CC-BY-4.0",
            "evidence_url": "https://creativecommons.org/licenses/by/4.0/",
        })
        normalized, issues = validate(rec)
        self.assertIsNotNone(normalized, f"Unexpected schema errors: {issues}")
        self.assertFalse(any(i["severity"] == "error" for i in issues))

    def test_exhaustive_cross_layer_parameterized_contract_matrix(self):
        conn = connect()
        self.addCleanup(conn.close)

        owner = dict(OWNER_DECLARATION)
        supervisor = {**OWNER_DECLARATION, "authorization_basis": "SUPERVISOR_AUTHORIZATION"}
        auth_ref = {"authority_reference": "Supervisor memo", "scope_reference": "Batch 1", "approved_on": "2026-12-03"}
        denied = {**OWNER_DECLARATION, "academic_processing_allowed": False}
        out_of_scope = {**OWNER_DECLARATION, "usage_scope": "COMMERCIAL_DISTRIBUTION"}
        malformed = {**OWNER_DECLARATION, "academic_processing_allowed": 1}

        asset_variants = [("absent", None), ("null", None), ("owner", owner), ("denied", denied), ("oos", out_of_scope), ("malformed", malformed)]
        version_variants = [("absent", None), ("null", None), ("sup", supervisor), ("denied", denied), ("oos", out_of_scope)]
        batch_variants = [("absent", None), ("owner", owner), ("ref", auth_ref), ("denied", denied), ("malformed", malformed)]

        for a_name, a_val in asset_variants:
            for v_name, v_val in version_variants:
                for b_name, b_val in batch_variants:
                    for a_st in ("unknown", "allowed", "restricted"):
                        for v_st in ("unknown", "allowed", "prohibited"):
                            for restr in ("none", "null", "valid"):
                                asset = {"reuse": {"use_status": a_st}}
                                version = {"reuse": {"use_status": v_st}}
                                if a_name == "null":
                                    asset["academic_authorization"] = None
                                elif a_name != "absent":
                                    asset["academic_authorization"] = a_val
                                if v_name == "null":
                                    version["academic_authorization"] = None
                                elif v_name != "absent":
                                    version["academic_authorization"] = v_val
                                if restr == "null":
                                    version["processing_restrictions"] = None
                                elif restr == "valid":
                                    version["processing_restrictions"] = [
                                        documented_restriction("confidentiality", "PII found", "Case P1")
                                    ]
                                py_dec = processing_decision(version, asset, batch_authorization=b_val)
                                sql_allowed, = conn.execute(
                                    "SELECT medical_rag.academic_pair_unblocked(%s, %s, %s, %s, %s)",
                                    (Jsonb(asset), Jsonb(version), a_st, v_st, Jsonb(b_val) if b_val is not None else None),
                                ).fetchone()
                                self.assertEqual(
                                    py_dec.eligible, sql_allowed,
                                    f"Divergence at ({a_name},{v_name},{b_name},{a_st},{v_st},{restr}): py={py_dec} sql={sql_allowed}",
                                )

    def test_metamorphic_21_unseen_licensing_wordings_invariant(self):
        unseen_descriptions = [
            "Unknown licensing status",
            "Missing license field",
            "Copyright (c) 2026 Editorial Board. All rights reserved.",
            "No open-source or Creative Commons license established",
            "Public redistribution not permitted without separate contract",
            "Commercial reuse prohibited; academic permission unverified",
            "Terms not found in publisher feed",
            "Unrecognized proprietary notice XZ-99",
            "Reproduction outside Algeria unverified",
            "Droit d'auteur réservé — aucun accord de redistribution publique",
            "جميع الحقوق محفوظة — الترخيص غير محدد",
            "See publisher website for commercial licensing inquiries",
            "Proprietary clinical handbook — no redistribution license on file",
            "Author retains all rights; open access not granted",
            "Subscription PDF uploaded by project owner",
            "License ledger entry missing for 2026 revision",
            "CC license unknown; third-party figures unverified",
            "All rights reserved except as permitted by fair academic research",
            "Publisher copyright claim with no TDM metadata",
            "Unverified redistribution status across institutions",
            "Custom unseen notice: Alpha-Beta-Gamma 2026 terms",
        ]
        self.assertEqual(len(unseen_descriptions), 21)
        pairs = []
        for idx, desc in enumerate(unseen_descriptions):
            rec_id = f"INVARIANT-{idx:02d}"
            entry, plan_row, obs = self._entry_and_plan(
                rec_id,
                auth={**OWNER_DECLARATION, "license_status": desc},
                reuse={"use_status": ["unknown", "restricted", "prohibited", "allowed"][idx % 4],
                       "license_note": desc, "publisher_license_status": desc},
                meta_extra={"intake_review": "hold", "intake_review_reason": "licensing_provenance"},
            )
            pairs.append((entry, plan_row, obs))
        _, manifest_path, manifest = self._build_manifest(pairs)
        self.assertEqual(len(manifest["eligible_assets"]), 21)
        selected, _, _ = select_from_manifest(manifest_path, [], [], root=self.root)
        self.assertEqual(len(selected), 21)

    def test_pharma_pdf_and_workbook_consistency_and_review_gates(self):
        conn = connect()
        self.addCleanup(conn.close)

        # Reviewed authorized PDF vs equivalent reviewed workbook vs unreviewed/unauthorized
        auth_meta = {"academic_authorization": dict(OWNER_DECLARATION)}
        pdf_ok, = conn.execute(
            "SELECT pharma.academic_evidence_allowed(%s, '{}'::jsonb, 'unknown', 'unknown', '{}'::jsonb, false)",
            (Jsonb(auth_meta),),
        ).fetchone()
        wb_ok, = conn.execute(
            "SELECT pharma.academic_evidence_allowed('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown', %s, false)",
            (Jsonb({"authorization": dict(OWNER_DECLARATION)}),),
        ).fetchone()
        unauth, = conn.execute(
            "SELECT pharma.academic_evidence_allowed('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown', '{}'::jsonb, false)"
        ).fetchone()
        denied_pdf, = conn.execute(
            "SELECT pharma.academic_evidence_allowed(%s, '{}'::jsonb, 'unknown', 'unknown', %s, false)",
            (Jsonb({"academic_authorization": {**OWNER_DECLARATION, "academic_processing_allowed": False}}),
             Jsonb({"authorization": dict(OWNER_DECLARATION)})),
        ).fetchone()
        self.assertTrue(pdf_ok)
        self.assertTrue(wb_ok)
        self.assertEqual(pdf_ok, wb_ok)
        self.assertFalse(unauth)
        self.assertFalse(denied_pdf)


if __name__ == "__main__":
    unittest.main()
