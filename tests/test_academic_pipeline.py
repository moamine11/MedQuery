"""Exercise the public ingestion stages and their isolated PostgreSQL outputs."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import pymupdf
from psycopg.types.json import Jsonb

from ingestion.academic_policy import OWNER_DECLARATION, processing_decision
from ingestion.chunking import TokenCounter, chunk_pages, read_jsonl, validate_chunk_citations, write_jsonl
from ingestion.embeddings import embed_chunks, get_model_spec
from ingestion.extraction.config import load_profile, local_tools
from ingestion.extraction.runner import run
from ingestion.extraction.selection import build_selection_manifest, select, select_from_manifest, verify_manifest_assets
from ingestion.pipeline import intake
from ingestion.storage import load_pipeline_outputs, research_retrieve
from integration_database import connect
from test_embeddings import _FakeEncoder


class AcademicPipelineTests(unittest.TestCase):
    def test_unverified_pdf_reaches_cited_research_retrieval(self):
        collection = "therapeutic_guidelines"
        conn = connect()
        self.addCleanup(conn.close)
        self.enterContext(conn.transaction(force_rollback=True))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = root / "raw"
            raw.mkdir()
            name = "independent-imprint.pdf"
            record_id = f"audit-{uuid4().hex}"
            text = [
                "This synthetic clinical reference describes how an editorial committee documents evidence quality.",
                "The review committee records source provenance and confirms the date of each bibliographic entry.",
            ]
            with pymupdf.open() as pdf:
                for line in text:
                    pdf.new_page().insert_text((48, 72), line, fontsize=9)
                pdf.save(raw / name)
            record = {
                "schema_version": 1, "record_id": record_id, "categories": [collection],
                "title": "Fixture clinical guidance", "document_type": "clinical_guideline", "language": "en",
                "issuer": {"name": "Independent University Review Committee", "kind": "academic"},
                "authority": "international_reference", "intake_review": "hold",
                "intake_review_reason": "licensing_provenance", "academic_authorization": OWNER_DECLARATION,
                "reuse": {"use_status": "restricted", "license_note": "Imprint permissions ledger unavailable"},
                "assets": [{"path": name, "role": "primary",
                            "reuse": {"use_status": "prohibited", "evidence_note": "© Unknown imprint"}}],
            }
            result = intake(raw, collection, lambda *_: iter([(name, record)]), None, "pdfinfo", workers=1)
            self.assertEqual(result["summary"]["valid_records"], 1)
            entry, = result["inventory"]
            observed = entry["observations"][name]
            inventory = root / "inventory.jsonl"
            write_jsonl(inventory, [entry])
            direct, excluded = select(inventory, None, [record_id], [])
            self.assertFalse(excluded)
            self.assertEqual(direct[0].selected_pages, (1, 2))

            plan = root / "plan.json"
            plan.write_text(json.dumps({
                "collection_roots": {collection: str(raw)}, "assets": [{
                    "record_id": record_id, "collection": collection, "asset_path": name, "asset_role": "primary",
                    "technical_extraction_eligible": False,
                    "exclusion_or_hold_reason": "The imprint database has no reuse entry for this edition.",
                    "exclusion_codes": ["licensing_provenance"], "exclusion_category": "licensing_provenance",
                    **observed,
                }],
            }))
            manifest = root / "selection.json"
            manifest.write_text(json.dumps(build_selection_manifest(plan, {collection: inventory})))
            self.assertTrue(verify_manifest_assets(manifest)["ok"])
            assets, exclusions, roots = select_from_manifest(manifest, [], [])
            self.assertEqual(assets[0].sha256, observed["sha256"])
            extract = root / "extract"
            profile = load_profile(workers=1)
            paths, versions = local_tools(profile)
            summary = run(raw, assets, exclusions, extract, profile, paths, versions,
                          resume=False, progress=lambda _: None, asset_roots=roots)
            self.assertEqual(summary["page_count"], len(text))
            pages = read_jsonl(extract / "pages.jsonl")
            for page, expected in zip(pages, text, strict=True):
                self.assertEqual(page["source_text"].strip(), expected)
            chunks, summary = chunk_pages(pages, sections=read_jsonl(extract / "sections.jsonl"),
                                          counter=TokenCounter(fallback=True))
            self.assertEqual(summary["documents_chunked"], 1)
            self.assertFalse(validate_chunk_citations(chunks, pages))
            self.assertEqual({span["physical_page"] for chunk in chunks for span in chunk["spans"]}, {1, 2})
            chunk_dir, embed_dir = root / "chunk", root / "embed"
            chunk_dir.mkdir()
            write_jsonl(chunk_dir / "chunks.jsonl", chunks)
            encoder = None if os.getenv("MEDQUERY_TEST_LOCAL_E5") == "1" else _FakeEncoder(get_model_spec())
            embed_chunks(chunks, embed_dir, encoder=encoder, device="cpu", local_files_only=True)
            vectors = read_jsonl(embed_dir / "chunk_embeddings.jsonl")
            self.assertEqual(len(vectors), len(chunks))
            counts = load_pipeline_outputs(conn, manifest_path=manifest, extract_dir=extract,
                                           chunk_dir=chunk_dir, embed_dir=embed_dir)
            self.assertEqual(counts["chunks_inserted"], len(chunks))
            retrieved = research_retrieve(conn, vectors[0]["embedding"], allow_research_only=True)
            cited = [s for item in retrieved for s in item["spans"] if s["asset_sha256"] == observed["sha256"]]
            self.assertEqual({span["page_index"] for span in cited}, {1, 2})
            self.assertTrue(all(span["cited_text"] in " ".join(text) for span in cited))
            conn.execute("""
                UPDATE medical_rag.document_assets SET academic_metadata = %s WHERE sha256 = decode(%s, 'hex')
                """, (Jsonb({"processing_restrictions": [{
                    "code": "confidentiality", "scope": OWNER_DECLARATION["usage_scope"],
                    "basis": "Reviewer identified identifiable patient details within the registered asset.",
                    "locator": "Internal privacy case P1, page 2",
                }]}), observed["sha256"]))
            self.assertFalse(research_retrieve(conn, vectors[0]["embedding"], allow_research_only=True))

    def test_application_database_contract(self):
        conn = connect()
        self.addCleanup(conn.close)
        authorizations = [None, OWNER_DECLARATION,
                          {**OWNER_DECLARATION, "authorization_basis": "SUPERVISOR_AUTHORIZATION"},
                          {**OWNER_DECLARATION, "usage_scope": "PUBLIC_REDISTRIBUTION"},
                          {**OWNER_DECLARATION, "academic_processing_allowed": 1}]
        for authorization_level in ("asset", "version"):
            for auth in authorizations:
                for asset_status in ("unknown", "allowed", "restricted", "prohibited"):
                    for version_status in ("unknown", "restricted"):
                        for restricted in (False, True):
                            asset = {"reuse": {"use_status": asset_status}}
                            version = {"reuse": {"use_status": version_status}}
                            if auth is not None:
                                node = asset if authorization_level == "asset" else version
                                node["academic_authorization"] = auth
                            if restricted:
                                version["processing_restrictions"] = [{
                                    "code": "clinical_safety", "scope": OWNER_DECLARATION["usage_scope"],
                                    "basis": "Clinical review found a dangerous transcription error.",
                                    "locator": "Safety case CS01 page 2",
                                }]
                            sql_allowed, = conn.execute("""
                                SELECT medical_rag.academic_pair_unblocked(%s, %s, %s, %s)
                                """, (Jsonb(asset), Jsonb(version), asset_status, version_status)).fetchone()
                            self.assertEqual(sql_allowed, processing_decision(version, asset).eligible,
                                             (asset, version))
