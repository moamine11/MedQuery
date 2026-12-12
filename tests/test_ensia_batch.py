from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ingestion import ensia_batch, hpc_v2
from ingestion.academic_policy import OWNER_DECLARATION


class EnsiaBatchTests(unittest.TestCase):
    def test_approval_binds_smoke_to_exact_pages_and_corpus_to_quality_release(self):
        key = "MQ-V2-test"
        collection = "therapeutic_guidelines"
        asset = {
            "asset_key": key, "record_id": key, "primary_asset_key": key, "annex_asset_keys": [],
            "collection": collection, "collection_root": f"raw/{collection}", "pages": 8,
            "sha256": "a" * 64, "v2_pilot_only": False,
            "academic_authorization": dict(OWNER_DECLARATION),
            "v2_hpc": {"private_academic_hpc_processing": "conditional_private_academic"},
        }
        with TemporaryDirectory() as temporary:
            selection, approval = (Path(temporary) / name for name in ("selection.json", "approval.json"))
            hpc_v2.write_json(selection, {
                "v2_scope": "future_private_academic_V2_delta", "v2_phase": "1-academic-revision",
                "eligible_assets": [asset],
            })
            smoke = {
                "transfer_authorized": True, "processing_authorized": True, "purpose": "quality_smoke",
                "source_selection_sha256": hpc_v2.file_hash(selection), "ensia_controls_reference": "Test",
                "quality_smoke_reference": "Test", "artifact_return_reference": "Test",
                "transfer_ready_assets": [
                    {"asset_key": key, "sha256": asset["sha256"], "source_scope_reference": "Test"},
                ],
                "sample_pages": {key: [1, 4]}, "estimated_required_free_bytes": ensia_batch.storage_reserve(2),
            }
            hpc_v2.write_json(approval, smoke)
            self.assertEqual(ensia_batch.decision(selection, approval), (
                {key: asset}, ensia_batch.storage_reserve(2), {key: [1, 4]},
            ))
            failures = (
                ({"transfer_authorized": False}, "transfer approval is pending"),
                ({"processing_authorized": False}, "processing authorization"),
                ({"source_selection_sha256": "0" * 64}, "reviewed selection digest"),
                ({"sample_pages": {key: [1, 9]}}, "Invalid sample pages"),
                ({"sample_pages": {key: [1, 1]}}, "Invalid sample pages"),
                ({"sample_pages": {"another-asset": [1]}}, "exactly the cleared assets"),
                ({"estimated_required_free_bytes": ensia_batch.storage_reserve(2) - 1}, "run reserve"),
                ({"purpose": "corpus"}, "quality_release_reference"),
                ({"purpose": "corpus", "quality_release_reference": "Test"}, "must cover all pages"),
            )
            for overrides, error in failures:
                with self.subTest(overrides=overrides):
                    hpc_v2.write_json(approval, {**smoke, **overrides})
                    with self.assertRaisesRegex(ValueError, error):
                        ensia_batch.decision(selection, approval)

            corpus = {**smoke, "purpose": "corpus", "quality_release_reference": "Test",
                      "estimated_required_free_bytes": ensia_batch.storage_reserve(8)}
            del corpus["sample_pages"]
            del corpus["quality_smoke_reference"]
            hpc_v2.write_json(approval, corpus)
            self.assertIsNone(ensia_batch.decision(selection, approval)[2])

    def test_expanded_collections_preserve_authorization_gate(self):
        key = "MQ-V2-collection-test"
        selection = {"v2_scope": "future_private_academic_V2_delta",
                     "v2_phase": "1-academic-revision"}
        approval = {"transfer_authorized": True, "source_selection_sha256": "test-digest",
                    "transfer_ready_assets": [{"asset_key": key, "sha256": "a" * 64}]}
        for collection in ("therapeutic_guidelines", "pharmaceutical_formularies",
                           "treatment_protocols", "clinical_protocols_ministry_directives"):
            with self.subTest(collection=collection):
                asset = {"asset_key": key, "record_id": key, "primary_asset_key": key,
                         "annex_asset_keys": [], "collection": collection, "sha256": "a" * 64,
                         "v2_pilot_only": False, "academic_authorization": dict(OWNER_DECLARATION),
                         "v2_hpc": {"private_academic_hpc_processing": "conditional_private_academic"}}
                selection["eligible_assets"] = [asset]
                self.assertEqual(hpc_v2.approved_assets(selection, approval, "test-digest"), {key: asset})
                denied = {**asset, "academic_authorization": {
                    **OWNER_DECLARATION, "academic_processing_allowed": False}}
                selection["eligible_assets"] = [denied]
                with self.assertRaisesRegex(ValueError, "Outside the approved V2 delta"):
                    hpc_v2.approved_assets(selection, approval, "test-digest")
        selection["eligible_assets"] = [{**asset, "collection": "unknown_collection"}]
        with self.assertRaisesRegex(ValueError, "Outside the approved V2 delta"):
            hpc_v2.approved_assets(selection, approval, "test-digest")

    def test_validate_exact_noncontiguous_page_identities(self):
        item = {"record_id": "test", "sha256": "a" * 64, "pages": 4}
        assets = {"test": item}
        rows = [{"asset_key": "test", "record_id": item["record_id"], "asset_sha256": item["sha256"],
                 "physical_page": number, "status": "extracted"} for number in (2, 4)]
        hpc_v2.check_pages(rows, assets, sample_pages={"test": [2, 4]})
        with self.assertRaisesRegex(ValueError, "page set"):
            hpc_v2.check_pages(rows, assets)
        with self.assertRaisesRegex(ValueError, "page set"):
            hpc_v2.check_pages(rows + [dict(rows[0])], assets, sample_pages={"test": [2, 4]})
