"""Synthetic, offline Stage A checks."""
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

from ingestion.academic_policy import OWNER_DECLARATION
from scripts import audit_training_readiness as audit


class ReadinessTests(unittest.TestCase):
    def test_stream_digest_and_skip_vector(self):
        with ZipFile(BytesIO(), "w") as z:
            line = b'{"vector":[1.2,-1e-5],"other":"ok"}\n'
            z.writestr("chunks.jsonl", line)
            sums = {"chunks.jsonl": audit.sha(line)}
            self.assertEqual(list(audit.rows(z, "chunks.jsonl", sums)), [dict(vector=None, other="ok")])
            self.assertFalse(sums)
            with self.assertRaises(ValueError):
                list(audit.rows(z, "chunks.jsonl", {"chunks.jsonl": "bad"}))

    def test_rights(self):
        asset = dict(asset={}, version={}, batch=OWNER_DECLARATION, asset_status="unknown",
                     version_status="unknown", eligible=True)
        self.assertEqual(audit.permissions(asset)[1], "internal_academic")
        self.assertEqual(audit.permissions(dict(asset, temporary=True))[1:], ("temporary_excluded", "deletion_trigger"))
        self.assertEqual(audit.permissions(dict(asset, eligible=False))[1], "unresolved")
        self.assertFalse(audit.permissions(dict(asset, batch=None))[0])
        denied = {"academic_authorization": dict(OWNER_DECLARATION, authorization_status="DENIED")}
        self.assertFalse(audit.permissions(dict(asset, asset=denied))[0])

    def test_prefix_boundary(self):
        idx = audit.Similarity()
        idx.add("a", set(range(10)))
        self.assertEqual(list(idx.search(set(range(2, 10)))), [("a", .8)])
        self.assertFalse(list(idx.search(set(range(3, 10)))))
        self.assertFalse(audit.shingles("short"))
        self.assertEqual(audit.normalized("A   b"), "a b")

    def test_overlap(self):
        span = dict(physical_page=1, char_start=3, char_end=6)
        self.assertFalse(audit.span_overlap(span, dict(span, char_start=6, char_end=9)))
        self.assertTrue(audit.span_overlap(span, dict(span, char_start=5, char_end=9)))
        self.assertFalse(audit.span_overlap(span, dict(span, physical_page=2)))
        a = dict(logical="a", sha="a", title="Long synthetic title 2024", publisher="P")
        e = dict(asset="a", chunk="c", text="test", pages=[1], spans=[span])
        ev = audit.Evaluation([dict(evidence=e)], {"a": a})
        other = dict(a, logical="b", sha="b", title="Long synthetic title 2025")
        hits, _ = ev.match(other, dict(retrieval_text="TEST"), set())
        self.assertEqual(set(hits), {"normalized", "family"})

    def test_citations(self):
        box = [0, 0, .4, .4]
        b = dict(block_key="b", char_start=0, char_end=4, normalized_range=[0, 4], bbox=box,
                 status="extracted", kind="paragraph", continuity_group="g")
        m = dict(block_key="b", source_start=0, source_end=4, normalized_start=0,
                 normalized_end=4, mode="identity")
        page = audit.prep(dict(asset_key="k", asset_sha256="a", physical_page=1, blocks=[b],
                              normalization_map=[m], source_text="test", normalized_text="test",
                              reviews=[], selected_candidate="native", language="en"))
        s = dict(physical_page=1, span_no=1, char_start=0, char_end=4, source_anchor="b",
                 bbox=box, table_cells=None)
        c = dict(chunk_id="x", asset_key="k", asset_sha256="a", physical_pages=[1], ordinal=1,
                 spans=[s], retrieval_text="test", text_hash=audit.sha(b"test"), language_tag="en")
        a = dict(sha="a", role="primary", evidence_role="supporting")
        self.assertFalse(audit.cite(c, {1: page}, a)[0])
        self.assertIn("missing_source_page", audit.cite(c, {}, a)[0])
        page["normalized_text"] = "tost"
        self.assertIn("identity_map", audit.cite(c, {1: page}, a)[0])
        page["normalized_text"] = "test"
        s["bbox"] = [.6, .6, 1, 1]
        self.assertIn("disjoint_box", audit.cite(c, {1: page}, a)[0])
        s["char_end"] = 5
        self.assertIn("invalid_source_offsets", audit.cite(c, {1: page}, a)[0])

    def test_independent_dimensions(self):
        base = dict(risk=[], evaluation={}, academic=True, rights="internal_academic",
                    citation=[], duplicates={}, decision="research")
        items = [base, dict(base, rights="unresolved"), dict(base, evaluation={"asset": [1]}),
                 dict(base, risk=["digits", "ocr"]), dict(base, decision="review")]
        for r in items:
            audit.assess(r)
        self.assertEqual([r["category"] for r in items], ["candidate_for_training_review",
            "targeted_verification", "blocked_or_excluded", "targeted_verification", "blocked_or_excluded"])
        self.assertTrue(items[1]["quality_qualified"])
        self.assertEqual(audit.waterfall(items[:4])["structural"], 1)
        self.assertIn("script_mismatch", audit.warnings("test", "ar"))
        self.assertIn("number_anomaly", audit.warnings("٣1", "ar"))


if __name__ == "__main__":
    unittest.main()
