"""Benchmark case schema and validation (stdlib only)."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field, asdict

ORIGINS = {"real_evidence", "synthetic"}
SPLITS = {"dev", "final", "reserved"}
LANGS = {"fr", "ar", "en", "mixed"}
ANSWERABILITY = {"answerable", "insufficient", "conflicting", "jurisdiction_mismatch"}
RISK = {"standard", "numeric_dosage", "restriction"}
VERIFICATION = {"draft", "ai_drafted", "ai_reviewed", "human_reviewed", "human_verified", "clinician_verified"}
REVIEWER_KINDS = {"ai", "human", "clinician", "none"}
TRACKS = {"evidence_based", "knowledge_generated", "synthetic_query"}
LEVELS = ["ai_drafted", "ai_reviewed", "human_reviewed", "clinician_verified"]
HIGH_RISK_RISKS = {"numeric_dosage", "restriction"}
HIGH_RISK_ANSWERABILITY = {"conflicting", "jurisdiction_mismatch"}


@dataclass
class Evidence:
    asset_sha256: str
    chunk_id: str
    issuer: str
    edition: str | None
    published_on: str | None
    jurisdiction: str | None
    page: int
    section: str | None
    source_url: str | None
    language: str
    quote_sha256: str  # hash of the evidence text; text itself stays private


@dataclass
class Verification:
    status: str = "draft"
    reviewer_kind: str = "none"
    reviewer: str | None = None
    date: str | None = None
    notes: str = ""


@dataclass
class Case:
    case_id: str
    origin: str
    split: str
    language: str
    question: str
    group_key: str
    specialty: str | None = None
    history: list[dict] = field(default_factory=list)
    answerability: str = "answerable"
    risk: str = "standard"
    algerian_applicability: bool | None = None
    cross_language: bool = False
    expected_facts: list[str] = field(default_factory=list)
    expected_citations: list[str] = field(default_factory=list)  # chunk_ids
    evidence: list[Evidence] = field(default_factory=list)
    extra_group_keys: list[str] = field(default_factory=list)  # conflicting cases span >1 source group
    known_defects: list[str] = field(default_factory=list)  # e.g. reversed_digits in the source text
    track: str = "evidence_based"
    ground_truth: str | None = None  # "unverified" for knowledge_generated
    independent_review: bool = False
    high_risk_topic: bool = False  # pediatric, pregnancy, etc.
    paraphrase_of: str | None = None  # same evidence/facts as another case, different surface form
    notes: str = ""
    split_unit: str | None = None  # defaults to group_key; page-range unit only for single-source languages
    verification: Verification = field(default_factory=Verification)

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_title(title: str) -> str:
    t = unicodedata.normalize("NFKD", title or "").casefold()
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\b(19|20)\d{2}\b|\bv(ersion)?\s*\d+(\.\d+)*\b|\bed(ition)?\b|\bupdate[d]?\b", " ", t)
    return re.sub(r"[^\w]+", " ", t).strip()


def group_key(issuer: str, title: str) -> str:
    """Source group: issuer + title with years/versions removed (all editions share it)."""
    raw = f"{normalize_title(issuer)}|{normalize_title(title)}"
    return "g_" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate_case(c: dict) -> list[str]:
    """Return a list of problems; empty means valid."""
    p: list[str] = []
    for k in ("case_id", "origin", "split", "language", "question", "group_key"):
        if not c.get(k):
            p.append(f"missing {k}")
    if c.get("origin") not in ORIGINS:
        p.append("bad origin")
    if c.get("split") not in SPLITS:
        p.append("bad split")
    if c.get("language") not in LANGS:
        p.append("bad language")
    if c.get("answerability", "answerable") not in ANSWERABILITY:
        p.append("bad answerability")
    if c.get("risk", "standard") not in RISK:
        p.append("bad risk")
    v = c.get("verification") or {}
    if v.get("status") not in VERIFICATION:
        p.append("bad verification status")
    if v.get("reviewer_kind", "none") not in REVIEWER_KINDS:
        p.append("bad reviewer_kind")
    if v.get("status") in {"ai_reviewed", "human_verified"} and not (v.get("reviewer") and v.get("date")):
        p.append("reviewed case needs reviewer and date")
    ev = c.get("evidence") or []
    if c.get("origin") == "real_evidence":
        if c.get("answerability") in {"answerable", "conflicting"} and not ev:
            p.append("real answerable case needs evidence")
        for i, e in enumerate(ev):
            for k in ("asset_sha256", "chunk_id", "issuer", "page", "quote_sha256"):
                if e.get(k) in (None, ""):
                    p.append(f"evidence[{i}] missing {k}")
            if not (e.get("edition") or e.get("published_on")):
                p.append(f"evidence[{i}] needs edition or published_on")
    tr = track_of(c)
    if tr not in TRACKS:
        p.append("bad track")
    if tr == "knowledge_generated":
        if ev or c.get("expected_citations"):
            p.append("knowledge_generated case must not carry evidence or citations")
        if c.get("ground_truth") != "unverified":
            p.append("knowledge_generated case must set ground_truth='unverified'")
        if c.get("split") == "final":
            p.append("knowledge_generated case cannot be in the final split")
    if tr == "evidence_based" and c.get("origin") != "real_evidence":
        p.append("evidence_based track requires origin real_evidence")
    if c.get("origin") == "synthetic" and ev and any(e.get("asset_sha256") for e in ev):
        p.append("synthetic case must not reference real assets")
    if c.get("answerability") == "answerable" and not c.get("expected_facts"):
        p.append("answerable case needs expected_facts")
    if c.get("answerability") == "conflicting" and len({e.get("edition") or e.get("issuer") for e in ev}) < 2:
        p.append("conflicting case needs two distinct sources/editions")
    return p


def split_unit(c: dict) -> str:
    return c.get("split_unit") or c["group_key"]


def all_groups(c: dict) -> set[str]:
    return {c["group_key"], *c.get("extra_group_keys", [])}


def track_of(c: dict) -> str:
    """Explicit track if present, else derived (older records predate the field)."""
    return c.get("track") or ("evidence_based" if c.get("origin") == "real_evidence" else "synthetic_query")


def effective_level(c: dict) -> str:
    """Validation level actually earned.

    A case drafted and checked by the same AI reader is only `ai_drafted`, whatever its
    stored status says; `ai_reviewed` needs `independent_review: true` (a different reader/pass).
    """
    v = c.get("verification") or {}
    status, kind = v.get("status", "draft"), v.get("reviewer_kind", "none")
    if status == "clinician_verified" or kind == "clinician":
        return "clinician_verified"
    if status == "human_verified" or status == "human_reviewed" or kind == "human":
        return "human_reviewed"
    if status == "ai_reviewed" and c.get("independent_review"):
        return "ai_reviewed"
    return "ai_drafted"


def needs_independent_review(c: dict) -> bool:
    return (c.get("risk") in HIGH_RISK_RISKS or c.get("answerability") in HIGH_RISK_ANSWERABILITY
            or bool(c.get("high_risk_topic")))


def final_eligible(c: dict) -> bool:
    """May count in the sealed final score: evidence-based, and human-reviewed if high-risk."""
    if track_of(c) != "evidence_based":
        return False
    need = "human_reviewed" if needs_independent_review(c) else "ai_reviewed"
    return LEVELS.index(effective_level(c)) >= LEVELS.index(need)


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
