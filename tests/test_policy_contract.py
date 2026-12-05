"""Independent expected-outcome checks against the written v3 contract."""
from itertools import product
import unittest

from psycopg.types.json import Jsonb
from integration_database import connect
from ingestion.academic_policy import processing_decision

OWNER = {"authorization_status": "USER_AUTHORIZED",
         "authorization_basis": "PROJECT_OWNER_DECLARATION",
         "usage_scope": "INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH",
         "academic_processing_allowed": True}
SUPERVISOR = {**OWNER, "authorization_basis": "SUPERVISOR_AUTHORIZATION"}
DENIED = {**OWNER, "academic_processing_allowed": False}
OUTSIDE = {**OWNER, "usage_scope": "PUBLIC_REDISTRIBUTION"}
MALFORMED = {**OWNER, "academic_processing_allowed": 1}
REFERENCE = {"authority_reference": "Synthetic supervisor memo",
             "scope_reference": "Synthetic batch", "approved_on": "2026-12-05"}
ABSENT = object()

def node(auth, status="unknown", **extra):
    data = {"reuse": {"use_status": status}, **extra}
    if auth is not ABSENT:
        data["academic_authorization"] = auth
    return data

class PolicyContractTests(unittest.TestCase):
    def check_cases(self, cases):
        conn = connect()
        self.addCleanup(conn.close)
        for label, asset, version, batch, expected in cases:
            with self.subTest(label=label):
                py = processing_decision(version, asset, batch_authorization=batch)
                self.assertEqual(py.outcome, expected)
                sql, = conn.execute(
                    "SELECT medical_rag.academic_pair_state(%s,%s,%s,%s,%s)",
                    (Jsonb(asset), Jsonb(version), asset["reuse"]["use_status"],
                     version["reuse"]["use_status"], Jsonb(batch) if batch is not None else None)
                ).fetchone()
                self.assertEqual(sql, expected)

    def test_authorization_location_and_publisher_labels(self):
        cases = []
        for auth, level, a, v in product((OWNER, SUPERVISOR), ("asset", "version", "batch"),
                                        ("unknown", "allowed", "restricted", "prohibited"),
                                        ("unknown", "allowed", "restricted", "prohibited")):
            cases.append(((auth["authorization_basis"], level, a, v),
                          node(auth if level == "asset" else None, a),
                          node(auth if level == "version" else ABSENT, v),
                          auth if level == "batch" else None, "eligible"))
        for a, v in product(("unknown", "allowed", "restricted", "prohibited"), repeat=2):
            cases.append((("no positive grant", a, v), node(ABSENT, a), node(None, v), None,
                          "eligible" if (a, v) == ("allowed", "allowed") else "review_required"))
        for a, v in product(("unknown", "restricted", "prohibited"), repeat=2):
            cases.append((("batch reference", a, v), node(None, a), node(ABSENT, v), REFERENCE, "eligible"))
        self.check_cases(cases)

    def test_scoped_vetoes(self):
        cases = []
        for bad, expected in ((DENIED, "blocked"), (OUTSIDE, "blocked"), (MALFORMED, "review_required")):
            for level in ("asset", "version", "batch"):
                cases.append(((level, expected), node(bad if level == "asset" else OWNER),
                              node(bad if level == "version" else OWNER),
                              bad if level == "batch" else OWNER, expected))
        self.check_cases(cases)

    def test_restriction_evidence(self):
        restriction = {
            "code": "concrete_processing_restriction", "scope": OWNER["usage_scope"],
            "basis": "Synthetic prohibition of internal AI extraction", "locator": "fixture p.1",
            "category": "ai_tdm_reservation", "affected_asset": "fixture.pdf",
            "affected_operations": ["extraction"],
            "evidence": {"quote": "No AI extraction", "source_locator": "fixture p.1",
                         "provenance": "synthetic test"},
            "applicability": "confirmed", "review_status": "verified",
        }
        cases = []
        for changes, expected in (
            ({}, "blocked"),
            ({"applicability": "unresolved"}, "review_required"),
            ({"review_status": "unverified"}, "review_required"),
            ({"category": "generic_copyright", "applicability": "not_applicable"}, "eligible"),
            ({"category": "generic_copyright"}, "review_required"),
            ({"evidence": {}}, "review_required"),
        ):
            cases.append((changes, node(OWNER, "restricted", processing_restrictions=[{**restriction, **changes}]),
                          node(None, "unknown"), None, expected))
        self.check_cases(cases)
