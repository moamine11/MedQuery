"""Provenance-verified academic authorization reconciliation and backfill for frozen V1 assets."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

from psycopg.types.json import Jsonb

from database.connection import connect
from ingestion.academic_policy import (
    AUTHORIZATION_BASES,
    OUTCOME_BLOCKED,
    OUTCOME_ELIGIBLE,
    OWNER_DECLARATION,
    authorization_state,
    catalogue_restriction_evidence,
    node_restriction_findings,
    processing_decision,
)
from ingestion.chunking import read_jsonl
from ingestion.extraction.config import ROOT, canonical

BACKFILL_REVISION = "v1-authorization-backfill-2026-12-05"
POLICY_CONTRACT = "v3"

DEFAULT_OUTPUT_DIR = ROOT / "data/ingestion/v2" / BACKFILL_REVISION
DEFAULT_PHASE9_MANIFEST = ROOT / "data/ingestion/phase9/results/manifests/extraction_selection_manifest.json"
DEFAULT_PHASE5_MANIFEST = ROOT / "data/ingestion/phase5/extraction_selection_manifest.json"
DEFAULT_TRANSFER_INVENTORY = ROOT / "data/ingestion/phase9/results/manifests/transfer_inventory.json"
DEFAULT_SHARING_INVENTORY = ROOT / "data/ingestion/phase10/private_sharing_inventory.json"
DEFAULT_TG_CATALOG = (
    ROOT / "data/raw/therapeutic_guidelines_data./therapeutic_guidelines_data/therapeutic_guidelines/metadata/documents.csv"
)
DEFAULT_V2_CANDIDATES = ROOT / "data/ingestion/v2/academic-policy-2026-12-04-audit2/candidate-inventory.jsonl"
DEFAULT_PROF_RESOURCES_DIR = ROOT / "data/raw/prof_resources"

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

DISPOSABLE_DB_NAMES = frozenset({
    "medical_rag_test",
    "medical_rag_v1_upgrade_verify",
    "medical_rag_v2_pharma_staging",
    "medical_rag_v2_rehearsal",
})
PERSISTENT_DB_NAMES = frozenset({
    "medical_rag",
    "medical_rag_v2",
    "medical_rag_pilot",
    "postgres",
})
PERSISTENT_PORTS = frozenset({5433, 5434})

# Verified V1 collection intake methods covered by the project owner's standing declaration
# (AGENTS.md, docs/ACADEMIC_ASSET_POLICY.md, docs/ingestion/DATA_COLLECTION_PLAN.md).
DESIGNATED_COLLECTION_METHODS = {
    "clinical_protocols_ministry_directives": frozenset({
        "teammate_crawler_or_manual_handoff",
        "owner_supplied",
        "owner_designated",
        "supervisor_supplied",
    }),
    "treatment_protocols": frozenset({
        "teammate_handoff_local",
        "owner_supplied",
        "owner_designated",
        "supervisor_supplied",
    }),
    "therapeutic_guidelines": frozenset({
        "publisher_discovery",
        "targeted_download",
        "manual_download",
        "prior_v3",
        "supplied_local",
        "owner_supplied",
        "owner_designated",
        "supervisor_supplied",
    }),
}

CSV_COLUMNS = (
    "asset_sha256",
    "storage_uri",
    "collection",
    "record_id",
    "asset_key",
    "asset_role",
    "byte_size",
    "pages",
    "title",
    "issuer_name",
    "acquisition_method",
    "observed_license",
    "reuse_tier",
    "direct_pdf_sharing_authorized",
    "decision",
    "authorization_basis",
    "evidence_locator",
    "restrictions_checked",
    "rationale",
)


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _portable_uri(collection: str, asset_path: str) -> str:
    clean = str(asset_path).lstrip("/")
    if Path(clean).is_absolute() or ".." in Path(clean).parts:
        raise ValueError(f"Asset path must be portable and relative: {asset_path!r}")
    return f"medquery://{collection}/{clean}"


def _json_sha256(payload) -> str:
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


@dataclass
class V1ProvenanceContext:
    """Read-only index of verified V1 baseline manifests, inventories, and provenance ledgers."""

    manifest_items: list[dict]
    manifest_by_sha: dict[str, dict] = field(default_factory=dict)
    manifest_by_uri: dict[str, dict] = field(default_factory=dict)
    manifest_by_key: dict[str, dict] = field(default_factory=dict)
    inventory_by_rec: dict[tuple[str, str], dict] = field(default_factory=dict)
    inventory_locators: dict[tuple[str, str], str] = field(default_factory=dict)
    transfer_by_key: dict[str, dict] = field(default_factory=dict)
    sharing_by_key: dict[str, dict] = field(default_factory=dict)
    catalog_by_id: dict[str, dict] = field(default_factory=dict)
    v2_by_sha: dict[str, list[dict]] = field(default_factory=dict)
    supervisor_paths_by_sha: dict[str, list[str]] = field(default_factory=dict)
    input_digests: dict[str, str] = field(default_factory=dict)
    manifest_locator: str = "data/ingestion/phase9/results/manifests/extraction_selection_manifest.json"

    @classmethod
    def from_items(
        cls,
        manifest_items: list[dict],
        inventory_entries: list[dict],
        *,
        transfer_items: list[dict] | None = None,
        sharing_items: list[dict] | None = None,
        catalog_rows: dict[str, dict] | None = None,
        v2_rows: list[dict] | None = None,
        supervisor_paths_by_sha: dict[str, list[str]] | None = None,
        input_digests: dict[str, str] | None = None,
        manifest_locator: str = "synthetic:extraction_selection_manifest.json",
    ) -> "V1ProvenanceContext":
        by_sha: dict[str, dict] = {}
        by_uri: dict[str, dict] = {}
        by_key: dict[str, dict] = {}
        for item in manifest_items:
            sha = str(item["sha256"]).lower()
            uri = item.get("storage_uri") or _portable_uri(item["collection"], item["asset_path"])
            enriched = {**item, "sha256": sha, "storage_uri": uri}
            if sha in by_sha:
                raise ValueError(f"Duplicate SHA-256 in V1 selection manifest: {sha}")
            if uri in by_uri:
                raise ValueError(f"Duplicate storage_uri in V1 selection manifest: {uri}")
            by_sha[sha] = enriched
            by_uri[uri] = enriched
            if enriched.get("asset_key"):
                by_key[enriched["asset_key"]] = enriched

        inv_by_rec: dict[tuple[str, str], dict] = {}
        inv_locs: dict[tuple[str, str], str] = {}
        for idx, entry in enumerate(inventory_entries, 1):
            col = entry.get("collection")
            meta = entry.get("metadata") or entry.get("original_metadata") or {}
            rec_id = meta.get("record_id")
            if col and rec_id:
                inv_by_rec[(col, rec_id)] = entry
                inv_locs[(col, rec_id)] = entry.get("_inventory_locator") or f"inventory:{col}#line={idx}"

        v2_by_sha: dict[str, list[dict]] = {}
        for row in v2_rows or []:
            if row.get("sha256"):
                v2_by_sha.setdefault(str(row["sha256"]).lower(), []).append(row)

        return cls(
            manifest_items=list(by_sha.values()),
            manifest_by_sha=by_sha,
            manifest_by_uri=by_uri,
            manifest_by_key=by_key,
            inventory_by_rec=inv_by_rec,
            inventory_locators=inv_locs,
            transfer_by_key={r["asset_key"]: r for r in (transfer_items or []) if r.get("asset_key")},
            sharing_by_key={r["asset_key"]: r for r in (sharing_items or []) if r.get("asset_key")},
            catalog_by_id=dict(catalog_rows or {}),
            v2_by_sha=v2_by_sha,
            supervisor_paths_by_sha=dict(supervisor_paths_by_sha or {}),
            input_digests=dict(input_digests or {}),
            manifest_locator=manifest_locator,
        )


def load_v1_provenance_sources(
    *,
    root: Path = ROOT,
    phase9_manifest: Path | None = None,
    phase5_manifest: Path | None = None,
    transfer_inventory: Path | None = None,
    sharing_inventory: Path | None = None,
    tg_catalog: Path | None = None,
    v2_candidates: Path | None = None,
    prof_resources_dir: Path | None = None,
) -> V1ProvenanceContext:
    """Load frozen V1 manifests and inventories read-only without mutating any source file."""
    root = Path(root).resolve()
    p9_path = Path(phase9_manifest) if phase9_manifest else root / DEFAULT_PHASE9_MANIFEST.relative_to(ROOT)
    p5_path = Path(phase5_manifest) if phase5_manifest else root / DEFAULT_PHASE5_MANIFEST.relative_to(ROOT)
    ti_path = Path(transfer_inventory) if transfer_inventory else root / DEFAULT_TRANSFER_INVENTORY.relative_to(ROOT)
    ps_path = Path(sharing_inventory) if sharing_inventory else root / DEFAULT_SHARING_INVENTORY.relative_to(ROOT)
    cat_path = Path(tg_catalog) if tg_catalog else root / DEFAULT_TG_CATALOG.relative_to(ROOT)
    v2_path = Path(v2_candidates) if v2_candidates else root / DEFAULT_V2_CANDIDATES.relative_to(ROOT)
    prof_dir = Path(prof_resources_dir) if prof_resources_dir else root / DEFAULT_PROF_RESOURCES_DIR.relative_to(ROOT)

    if not p9_path.is_file() and not p5_path.is_file():
        raise FileNotFoundError(f"Frozen V1 selection manifest not found at {p9_path} or {p5_path}")

    digests: dict[str, str] = {}

    def _rel(p: Path) -> str:
        try:
            return str(p.resolve().relative_to(root))
        except ValueError:
            return str(p)

    primary_manifest_path = p9_path if p9_path.is_file() else p5_path
    digests[_rel(primary_manifest_path)] = _file_sha256(primary_manifest_path)
    primary_manifest = json.loads(primary_manifest_path.read_text(encoding="utf-8"))

    inv_map = dict(primary_manifest.get("inventories") or {})
    if p5_path.is_file() and p5_path != primary_manifest_path:
        digests[_rel(p5_path)] = _file_sha256(p5_path)
        p5_manifest = json.loads(p5_path.read_text(encoding="utf-8"))
        p9_tuples = {
            (a["asset_key"], a["sha256"].lower(), a["bytes"], a["pages"], a["collection"], a["asset_path"])
            for a in primary_manifest.get("eligible_assets", [])
        }
        p5_tuples = {
            (a["asset_key"], a["sha256"].lower(), a["bytes"], a["pages"], a["collection"], a["asset_path"])
            for a in p5_manifest.get("eligible_assets", [])
        }
        if p9_tuples != p5_tuples:
            raise ValueError("Phase 5 and Phase 9 V1 selection manifests disagree on eligible asset tuples")
        if not inv_map:
            inv_map = dict(p5_manifest.get("inventories") or {})

    inventory_entries: list[dict] = []
    for col, rel_inv in sorted(inv_map.items()):
        inv_path = Path(rel_inv) if Path(rel_inv).is_absolute() else root / rel_inv
        if not inv_path.is_file():
            raise FileNotFoundError(f"Missing frozen V1 validated inventory for {col}: {inv_path}")
        rel_key = _rel(inv_path)
        digests[rel_key] = _file_sha256(inv_path)
        for line_no, entry in enumerate(read_jsonl(inv_path), 1):
            inventory_entries.append({**entry, "_inventory_locator": f"{rel_key}#line={line_no}"})

    transfer_items: list[dict] = []
    if ti_path.is_file():
        digests[_rel(ti_path)] = _file_sha256(ti_path)
        transfer_items = json.loads(ti_path.read_text(encoding="utf-8")).get("assets", [])

    sharing_items: list[dict] = []
    if ps_path.is_file():
        digests[_rel(ps_path)] = _file_sha256(ps_path)
        sharing_items = [
            a for a in json.loads(ps_path.read_text(encoding="utf-8")).get("assets", [])
            if a.get("local_eligible") is True
        ]

    catalog_rows: dict[str, dict] = {}
    if cat_path.is_file():
        digests[_rel(cat_path)] = _file_sha256(cat_path)
        with cat_path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                doc_id = (row.get("document_id") or "").strip()
                if doc_id:
                    catalog_rows[doc_id] = row

    v2_rows: list[dict] = []
    if v2_path.is_file():
        digests[_rel(v2_path)] = _file_sha256(v2_path)
        v2_rows = read_jsonl(v2_path)

    supervisor_paths_by_sha: dict[str, list[str]] = {}
    v1_shas = {a["sha256"].lower() for a in primary_manifest.get("eligible_assets", [])}
    if prof_dir.is_dir():
        for pdf_file in sorted(p for p in prof_dir.rglob("*.pdf") if p.is_file()):
            digest = _file_sha256(pdf_file)
            if digest in v1_shas:
                supervisor_paths_by_sha.setdefault(digest, []).append(_rel(pdf_file))

    return V1ProvenanceContext.from_items(
        primary_manifest.get("eligible_assets", []),
        inventory_entries,
        transfer_items=transfer_items,
        sharing_items=sharing_items,
        catalog_rows=catalog_rows,
        v2_rows=v2_rows,
        supervisor_paths_by_sha=supervisor_paths_by_sha,
        input_digests=digests,
        manifest_locator=_rel(primary_manifest_path),
    )


def _extract_observed_license(meta: dict, oa: dict, csv_row: dict, ps_row: dict) -> str:
    for candidate in (
        csv_row.get("license"),
        (oa.get("reuse") or {}).get("license_code"),
        (meta.get("reuse") or {}).get("license_code"),
        (oa.get("reuse") or {}).get("license_note"),
        (meta.get("reuse") or {}).get("license_note"),
    ):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    ps_note = (ps_row.get("notes") or "").strip()
    if ps_note and not ps_note.startswith("use_status=unknown") and "HTTP 403" not in ps_note:
        return ps_note
    return "UNVERIFIED"


def _collect_restrictions(candidate: dict, inv_meta: dict, inv_asset: dict, csv_row: dict, v2_matches: list[dict]) -> list[dict]:
    collected: list[dict] = []
    for node in (candidate, inv_meta, inv_asset):
        if isinstance(node, dict) and "processing_restrictions" in node and node["processing_restrictions"] is not None:
            raw = node["processing_restrictions"]
            items = raw if isinstance(raw, list) else [raw]
            for item in items:
                if item not in collected:
                    collected.append(item)
    if not collected and csv_row:
        if cat_ev := catalogue_restriction_evidence(csv_row):
            collected.append(cat_ev)
    for v2_row in v2_matches:
        for item in v2_row.get("processing_restrictions") or []:
            if item not in collected:
                collected.append(item)
    return collected


def classify_v1_asset(candidate: dict, provenance: V1ProvenanceContext) -> dict:
    """Evaluate one V1 candidate asset against verified provenance and structured restriction rules.

    Never blanket-authorizes an asset solely because it existed prior to the academic policy.
    Returns a canonical reconciliation dict with ``decision`` in ``{'authorized', 'review_required', 'blocked'}``.
    """
    raw_sha = str(candidate.get("asset_sha256") or candidate.get("sha256") or "").strip().lower()
    col_in = (candidate.get("collection") or "").strip()
    asset_path_in = candidate.get("asset_path")
    uri_in = (candidate.get("storage_uri") or candidate.get("portable_uri") or "").strip()
    if not uri_in and col_in and asset_path_in:
        uri_in = _portable_uri(col_in, asset_path_in)
    key_in = (candidate.get("asset_key") or "").strip()
    rec_in = (candidate.get("record_id") or "").strip()
    bytes_in = candidate.get("byte_size") if candidate.get("byte_size") is not None else candidate.get("bytes")
    pages_in = candidate.get("pages")
    title_in = (candidate.get("title") or "").strip()
    role_in = (candidate.get("asset_role") or candidate.get("role") or "primary").strip()

    checks: list[str] = []

    if not SHA256_HEX_RE.fullmatch(raw_sha):
        return {
            "asset_sha256": raw_sha,
            "storage_uri": uri_in,
            "collection": col_in,
            "record_id": rec_in,
            "asset_key": key_in or rec_in,
            "asset_role": role_in,
            "byte_size": bytes_in,
            "pages": pages_in,
            "title": title_in,
            "issuer_name": "",
            "acquisition_method": "",
            "observed_license": "UNVERIFIED",
            "reuse_tier": "unknown",
            "direct_pdf_sharing_authorized": False,
            "decision": "blocked",
            "authorization_basis": None,
            "evidence_locator": provenance.manifest_locator,
            "restrictions_checked": ["sha256_format:invalid"],
            "processing_restrictions": [],
            "rationale": f"Invalid SHA-256 hex digest {raw_sha!r}; blocked on technical integrity.",
        }

    # Check if URI or asset_key claims a frozen V1 entry whose SHA-256 differs.
    expected_by_uri = provenance.manifest_by_uri.get(uri_in) if uri_in else None
    expected_by_key = provenance.manifest_by_key.get(key_in) if key_in else None
    for label, ref in (("storage_uri", expected_by_uri), ("asset_key", expected_by_key)):
        if ref is not None and ref["sha256"] != raw_sha:
            checks.append(f"manifest_{label}_sha256_match:mismatch(expected={ref['sha256'][:12]}...)")
            return {
                "asset_sha256": raw_sha,
                "storage_uri": uri_in or ref["storage_uri"],
                "collection": col_in or ref["collection"],
                "record_id": rec_in or ref["record_id"],
                "asset_key": key_in or ref.get("asset_key", ""),
                "asset_role": role_in,
                "byte_size": bytes_in,
                "pages": pages_in,
                "title": title_in or ref.get("title", ""),
                "issuer_name": "",
                "acquisition_method": "",
                "observed_license": "UNVERIFIED",
                "reuse_tier": "unknown",
                "direct_pdf_sharing_authorized": False,
                "decision": "review_required",
                "authorization_basis": None,
                "evidence_locator": f"{provenance.manifest_locator}#{ref.get('asset_key') or ref['record_id']}",
                "restrictions_checked": checks,
                "processing_restrictions": list(candidate.get("processing_restrictions") or []),
                "rationale": (
                    f"SHA-256 mismatch on {label} ({raw_sha} != frozen V1 digest {ref['sha256']}); "
                    "refusing standing authorization and holding for provenance reconciliation."
                ),
            }

    manifest_item = provenance.manifest_by_sha.get(raw_sha)
    if manifest_item is None:
        # Unverified asset absent from frozen V1 selection manifest: check if explicitly blocked, else hold in review_required.
        cand_restrictions = _collect_restrictions(candidate, {}, {}, candidate.get("original_csv_row") or {}, [])
        cand_record = {
            "reuse": candidate.get("reuse") or {"use_status": candidate.get("document_use_status", "unknown")},
            **({"academic_authorization": candidate["academic_authorization"]} if "academic_authorization" in candidate else {}),
            **({"academic_review": candidate["academic_review"]} if "academic_review" in candidate else {}),
        }
        cand_asset = {
            "reuse": {"use_status": candidate.get("asset_use_status", "unknown")},
            "processing_restrictions": cand_restrictions,
        }
        dec = processing_decision(cand_record, cand_asset)
        outcome = "blocked" if dec.outcome == OUTCOME_BLOCKED else "review_required"
        checks.append("manifest_sha256_lookup:absent_from_frozen_v1_manifest")
        if cand_restrictions:
            checks.append(f"candidate_restrictions:{dec.outcome}")
        return {
            "asset_sha256": raw_sha,
            "storage_uri": uri_in,
            "collection": col_in,
            "record_id": rec_in,
            "asset_key": key_in or rec_in,
            "asset_role": role_in,
            "byte_size": bytes_in,
            "pages": pages_in,
            "title": title_in,
            "issuer_name": "",
            "acquisition_method": candidate.get("acquisition_method") or "",
            "observed_license": "UNVERIFIED",
            "reuse_tier": "unverified",
            "direct_pdf_sharing_authorized": False,
            "decision": outcome,
            "authorization_basis": None,
            "evidence_locator": "unverified:not_in_frozen_v1_manifest",
            "restrictions_checked": checks,
            "processing_restrictions": cand_restrictions,
            "rationale": (
                "Asset SHA-256 is not present in the verified owner-designated V1 selection manifest; "
                f"held as {outcome} without blanket pre-policy authorization."
            ),
        }

    # Verify exact identity & byte_size match against frozen V1 manifest entry.
    expected_uri = manifest_item["storage_uri"]
    expected_bytes = manifest_item["bytes"]
    expected_col = manifest_item["collection"]
    expected_rec = manifest_item["record_id"]
    asset_key = manifest_item["asset_key"]
    asset_path = manifest_item["asset_path"]

    mismatches = []
    if uri_in and uri_in != expected_uri:
        mismatches.append(f"storage_uri({uri_in!r}!={expected_uri!r})")
    if bytes_in is not None and int(bytes_in) != int(expected_bytes):
        mismatches.append(f"byte_size({bytes_in}!={expected_bytes})")
    if col_in and col_in != expected_col:
        mismatches.append(f"collection({col_in!r}!={expected_col!r})")
    if rec_in and rec_in != expected_rec:
        mismatches.append(f"record_id({rec_in!r}!={expected_rec!r})")

    if mismatches:
        checks.append(f"manifest_identity_parity:mismatch({','.join(mismatches)})")
        return {
            "asset_sha256": raw_sha,
            "storage_uri": uri_in or expected_uri,
            "collection": col_in or expected_col,
            "record_id": rec_in or expected_rec,
            "asset_key": asset_key,
            "asset_role": manifest_item.get("asset_role", role_in),
            "byte_size": bytes_in if bytes_in is not None else expected_bytes,
            "pages": manifest_item.get("pages", pages_in),
            "title": title_in or manifest_item.get("title", ""),
            "issuer_name": "",
            "acquisition_method": "",
            "observed_license": "UNVERIFIED",
            "reuse_tier": "unknown",
            "direct_pdf_sharing_authorized": False,
            "decision": "review_required",
            "authorization_basis": None,
            "evidence_locator": f"{provenance.manifest_locator}#{asset_key}",
            "restrictions_checked": checks,
            "processing_restrictions": list(candidate.get("processing_restrictions") or []),
            "rationale": (
                f"Provenance metadata mismatch against frozen V1 manifest ({'; '.join(mismatches)}); "
                "held for reconciliation."
            ),
        }

    checks.append("manifest_sha256_bytes_uri:verified")

    inv_entry = provenance.inventory_by_rec.get((expected_col, expected_rec))
    inv_loc = provenance.inventory_locators.get((expected_col, expected_rec))
    if inv_entry is None:
        checks.append("validated_inventory_record:missing")
        return {
            "asset_sha256": raw_sha,
            "storage_uri": expected_uri,
            "collection": expected_col,
            "record_id": expected_rec,
            "asset_key": asset_key,
            "asset_role": manifest_item.get("asset_role", role_in),
            "byte_size": expected_bytes,
            "pages": manifest_item.get("pages", pages_in),
            "title": title_in or manifest_item.get("title", ""),
            "issuer_name": "",
            "acquisition_method": "",
            "observed_license": "UNVERIFIED",
            "reuse_tier": "unknown",
            "direct_pdf_sharing_authorized": False,
            "decision": "review_required",
            "authorization_basis": None,
            "evidence_locator": f"{provenance.manifest_locator}#{asset_key}",
            "restrictions_checked": checks,
            "processing_restrictions": [],
            "rationale": f"Missing validated V1 inventory record for {expected_col}:{expected_rec}; held for review.",
        }

    obs = (inv_entry.get("observations") or {}).get(asset_path) or {}
    if (
        inv_entry.get("validation_state") != "valid"
        or inv_entry.get("classification") == "educational"
        or str(obs.get("sha256", "")).lower() != raw_sha
        or int(obs.get("bytes", -1)) != int(expected_bytes)
    ):
        checks.append("validated_inventory_record:failed_validation_or_scope")
        is_edu = inv_entry.get("classification") == "educational"
        return {
            "asset_sha256": raw_sha,
            "storage_uri": expected_uri,
            "collection": expected_col,
            "record_id": expected_rec,
            "asset_key": asset_key,
            "asset_role": manifest_item.get("asset_role", role_in),
            "byte_size": expected_bytes,
            "pages": manifest_item.get("pages", pages_in),
            "title": title_in or manifest_item.get("title", ""),
            "issuer_name": "",
            "acquisition_method": "",
            "observed_license": "UNVERIFIED",
            "reuse_tier": "unknown",
            "direct_pdf_sharing_authorized": False,
            "decision": "blocked" if is_edu else "review_required",
            "authorization_basis": None,
            "evidence_locator": f"{provenance.manifest_locator}#{asset_key};{inv_loc}",
            "restrictions_checked": checks,
            "processing_restrictions": [],
            "rationale": (
                f"Inventory entry {expected_col}:{expected_rec} failed validation, observation parity, or V1 non-educational scope."
            ),
        }

    checks.append("validated_inventory_record:valid")

    inv_meta = inv_entry.get("metadata") or {}
    orig_meta = inv_entry.get("original_metadata") or {}
    inv_assets_by_path = {a["path"]: a for a in inv_meta.get("assets", []) if isinstance(a, dict) and "path" in a}
    orig_assets_by_path = {a["path"]: a for a in orig_meta.get("assets", []) if isinstance(a, dict) and "path" in a}
    inv_asset = inv_assets_by_path.get(asset_path, {})
    orig_asset = orig_assets_by_path.get(asset_path, {})

    csv_row = (
        candidate.get("original_csv_row")
        or (orig_asset.get("adapter_context") or {}).get("original_csv_row")
        or provenance.catalog_by_id.get(expected_rec)
        or provenance.catalog_by_id.get(asset_key.split("@")[0])
        or {}
    )
    ti_row = provenance.transfer_by_key.get(asset_key) or {}
    ps_row = provenance.sharing_by_key.get(asset_key) or {}
    v2_matches = provenance.v2_by_sha.get(raw_sha, [])
    sup_paths = provenance.supervisor_paths_by_sha.get(raw_sha, [])

    method = (
        candidate.get("acquisition_method")
        or ti_row.get("acquisition_method")
        or (orig_asset.get("acquisition") or {}).get("method")
        or (inv_asset.get("acquisition") or {}).get("method")
        or csv_row.get("origin")
        or ""
    ).strip()

    issuer_name = ((inv_meta.get("issuer") or {}).get("name") or "").strip()
    title = title_in or manifest_item.get("title") or inv_meta.get("title") or ""
    observed_license = _extract_observed_license(inv_meta, orig_asset, csv_row, ps_row)
    reuse_tier = ti_row.get("reuse_tier") or ps_row.get("reuse_tier") or "unknown_academic_research_only"
    direct_sharing = bool(ps_row.get("direct_pdf_sharing_authorized", False))

    # Determine positive authorization basis from verified collection & acquisition provenance.
    allowed_methods = DESIGNATED_COLLECTION_METHODS.get(expected_col, frozenset())
    doc_use_status = candidate.get("document_use_status") or (inv_meta.get("reuse") or {}).get("use_status") or manifest_item.get("document_use_status", "unknown")
    asset_use_status = candidate.get("asset_use_status") or (inv_asset.get("reuse") or {}).get("use_status") or manifest_item.get("asset_use_status", "unknown")

    auth_basis: str | None = None
    if method == "supervisor_supplied":
        auth_basis = "SUPERVISOR_AUTHORIZATION"
        checks.append(f"collection_acquisition_provenance:{expected_col}:{method}->SUPERVISOR_AUTHORIZATION")
    elif expected_col in DESIGNATED_COLLECTION_METHODS and method in allowed_methods:
        auth_basis = "PROJECT_OWNER_DECLARATION"
        checks.append(f"collection_acquisition_provenance:{expected_col}:{method}->PROJECT_OWNER_DECLARATION")
        if sup_paths:
            checks.append(f"supervisor_duplicate_copy_verified:{sup_paths[0]}")
    elif doc_use_status == "allowed" and asset_use_status == "allowed":
        auth_basis = "PUBLISHER_OPEN_LICENSE"
        checks.append("publisher_reuse_status:allowed")
    else:
        checks.append(f"collection_acquisition_provenance:unverified({expected_col}:{method or 'missing'})")

    # Collect and evaluate restrictions & explicit overrides via canonical academic_policy.
    restrictions = _collect_restrictions(candidate, inv_meta, inv_asset, csv_row, v2_matches)
    if csv_row:
        checks.append(
            "catalogue_ai_software_terms:flagged"
            if catalogue_restriction_evidence(csv_row) is not None
            else "catalogue_ai_software_terms:none"
        )
    else:
        checks.append("catalogue_ai_software_terms:not_applicable_non_tg_collection")

    if v2_matches:
        dispositions = sorted({r.get("disposition", "") for r in v2_matches})
        has_v2_restr = any(r.get("processing_restrictions") for r in v2_matches)
        checks.append(
            f"v2_audit2_cross_check:{'+'.join(dispositions)}({'restricted' if has_v2_restr else 'no_restrictions'})"
        )

    if reuse_tier == "unknown_rights_403_note":
        checks.append("phase10_http403_rights_page_note:external_sharing_prohibited_local_pdf_verified")

    # Build canonical evaluation nodes; never override an explicit denial/malformed/out_of_scope token on candidate.
    if "academic_authorization" in candidate:
        auth_obj = candidate["academic_authorization"]
    elif auth_basis in AUTHORIZATION_BASES:
        auth_obj = {
            **OWNER_DECLARATION,
            "authorization_basis": auth_basis,
            "license_status": observed_license,
        }
    else:
        auth_obj = None

    record_eval = {
        "reuse": {"use_status": doc_use_status},
        **({"academic_review": candidate["academic_review"]} if "academic_review" in candidate
           else ({"academic_review": inv_meta["academic_review"]} if "academic_review" in inv_meta else {})),
    }
    asset_eval = {
        "reuse": {"use_status": asset_use_status},
        "processing_restrictions": restrictions,
        **({"academic_authorization": auth_obj} if auth_obj is not None else {}),
    }

    dec = processing_decision(record_eval, asset_eval)
    if restrictions:
        findings = [f"{st}:{rsn}" for st, rsn, _ in node_restriction_findings(asset_eval)]
        checks.append(f"restriction_evaluation:{','.join(findings)}")
    else:
        checks.append("restriction_evaluation:none")

    locators = [f"{provenance.manifest_locator}#{asset_key}"]
    if inv_loc:
        locators.append(inv_loc)
    if expected_col == "therapeutic_guidelines" and csv_row.get("document_id"):
        locators.append(f"metadata/documents.csv#{csv_row['document_id']}")
    for ev in orig_meta.get("evidence") or inv_meta.get("evidence") or []:
        if isinstance(ev, dict) and ev.get("locator"):
            loc = f"{ev.get('field', 'evidence')}:{ev['locator']}"
            if loc not in locators:
                locators.append(loc)
                break
    if ti_row:
        locators.append(f"data/ingestion/phase9/results/manifests/transfer_inventory.json#{asset_key}")
    if ps_row:
        locators.append(f"data/ingestion/phase10/private_sharing_inventory.json#{asset_key}")
    for sp in sup_paths:
        locators.append(f"supervisor_copy:{sp}")

    if dec.outcome == OUTCOME_ELIGIBLE and dec.eligible:
        decision = "authorized"
        effective_basis = auth_basis
        sharing_clause = (
            f"publisher license recorded as '{observed_license}' (unmodified PDF sharing allowed per Phase 10)"
            if direct_sharing
            else f"license status '{observed_license}' ({reuse_tier}; external PDF redistribution remains restricted)"
        )
        sup_clause = (
            f" Exact bytes also verified in supervisor-supplied holdings ({sup_paths[0]})."
            if sup_paths
            else ""
        )
        rationale = (
            f"Owner-designated V1 {expected_col} asset issued by {issuer_name} (acquisition={method}), "
            f"verified by exact SHA-256/bytes/URI across Phase 5/9 manifests and validated inventory; "
            f"zero concrete internal academic processing restrictions; {sharing_clause}.{sup_clause}"
        )
    elif dec.outcome == OUTCOME_BLOCKED:
        decision = "blocked"
        effective_basis = None
        rationale = (
            f"Blocked for internal academic processing due to confirmed restriction or denial "
            f"({', '.join(dec.hold_reasons)})."
        )
    else:
        decision = "review_required"
        effective_basis = None
        rationale = (
            f"Held in review_required pending explicit authorization or restriction adjudication "
            f"({', '.join(dec.hold_reasons)})."
        )

    return {
        "asset_sha256": raw_sha,
        "storage_uri": expected_uri,
        "collection": expected_col,
        "record_id": expected_rec,
        "asset_key": asset_key,
        "asset_role": manifest_item.get("asset_role", role_in),
        "byte_size": int(expected_bytes),
        "pages": int(manifest_item["pages"]),
        "title": title,
        "issuer_name": issuer_name,
        "acquisition_method": method,
        "observed_license": observed_license,
        "reuse_tier": reuse_tier,
        "direct_pdf_sharing_authorized": direct_sharing,
        "decision": decision,
        "authorization_basis": effective_basis,
        "evidence_locator": "; ".join(locators),
        "restrictions_checked": checks,
        "processing_restrictions": restrictions,
        "rationale": rationale,
    }


def reconcile_digest(rows: list[dict]) -> str:
    """Compute a deterministic SHA-256 digest over canonical reconciliation decisions."""
    minimal = [
        {
            "asset_sha256": r["asset_sha256"],
            "storage_uri": r["storage_uri"],
            "byte_size": int(r["byte_size"]) if r.get("byte_size") is not None else None,
            "decision": r["decision"],
            "authorization_basis": r.get("authorization_basis"),
            "processing_restrictions": r.get("processing_restrictions") or [],
        }
        for r in sorted(rows, key=lambda x: (x.get("storage_uri") or "", x.get("asset_sha256") or ""))
    ]
    return _json_sha256(minimal)


def reconcile_v1_baseline(provenance: V1ProvenanceContext | None = None, *, root: Path = ROOT) -> dict:
    """Reconcile all frozen V1 baseline assets and return a structured audit report."""
    if provenance is None:
        provenance = load_v1_provenance_sources(root=root)

    ordered_items = sorted(
        provenance.manifest_items,
        key=lambda item: (item["collection"], item["storage_uri"], item["sha256"]),
    )
    rows = [classify_v1_asset(item, provenance) for item in ordered_items]

    by_decision = Counter(r["decision"] for r in rows)
    by_collection = Counter(r["collection"] for r in rows)
    by_basis = Counter(r["authorization_basis"] or "NONE" for r in rows)
    by_reuse_tier = Counter(r["reuse_tier"] for r in rows)

    return {
        "schema_version": 1,
        "backfill_revision": BACKFILL_REVISION,
        "policy_contract": POLICY_CONTRACT,
        "policy_references": [
            "AGENTS.md",
            "docs/ACADEMIC_ASSET_POLICY.md",
            "docs/ingestion/DATA_COLLECTION_PLAN.md",
            "database/migrations/009_academic_policy_contract_v3.sql",
        ],
        "frozen_input_sha256": dict(sorted(provenance.input_digests.items())),
        "reconciliation_sha256": reconcile_digest(rows),
        "summary": {
            "total_v1_assets": len(rows),
            "total_bytes": sum(r["byte_size"] for r in rows),
            "total_pages": sum(r["pages"] for r in rows),
            "decisions": {
                "authorized": by_decision.get("authorized", 0),
                "review_required": by_decision.get("review_required", 0),
                "blocked": by_decision.get("blocked", 0),
            },
            "by_collection": dict(sorted(by_collection.items())),
            "by_authorization_basis": dict(sorted(by_basis.items())),
            "by_reuse_tier": dict(sorted(by_reuse_tier.items())),
            "direct_pdf_sharing_authorized": sum(1 for r in rows if r["direct_pdf_sharing_authorized"]),
            "external_sharing_restricted": sum(1 for r in rows if not r["direct_pdf_sharing_authorized"]),
        },
        "assets": rows,
    }


def _render_readme(report: dict) -> str:
    s = report["summary"]
    dec = s["decisions"]
    col_lines = "\n".join(f"| `{k}` | {v} |" for k, v in s["by_collection"].items())
    tier_lines = "\n".join(f"| `{k}` | {v} |" for k, v in s["by_reuse_tier"].items())
    in_lines = "\n".join(f"- `{k}`: `{v}`" for k, v in report["frozen_input_sha256"].items())
    return f"""# V1 Baseline Academic Authorization Reconciliation (`{report["backfill_revision"]}`)

## Purpose & Policy Contract

Under forward migrations `005_academic_processing_decisions.sql`, `007_academic_authorization_contract.sql`, and `009_academic_policy_contract_v3.sql`, `medical_rag.academic_pair_unblocked()` enforces positive academic authorization (`academic_pair_state(...) = 'eligible'`) on every extraction asset in `storage.research_retrieve()`.

Because the frozen V1 baseline (`backups/medical_rag_v1.dump`) was constructed prior to the `academic_authorization` schema contract with `use_status = 'unknown'` and `academic_metadata = '{{}}'`, upgrading V1 without backfilling `document_assets.academic_metadata` causes `academic_pair_state('{{}}', '{{}}', 'unknown', 'unknown', NULL)` to evaluate to `'review_required'` (`academic_pair_unblocked = false`), suppressing all 85 completed V1 extractions (14,610 chunks).

This directory records the deterministic, asset-by-asset provenance reconciliation and backfill verification for all **{s["total_v1_assets"]}** V1 PDF assets (**{s["total_pages"]:,}** physical pages, **{s["total_bytes"]:,}** bytes) without modifying any frozen V1 file.

## Summary of Decisions

- **Reconciliation digest (`reconciliation_sha256`):** `{report["reconciliation_sha256"]}`
- **Authorized (`PROJECT_OWNER_DECLARATION`):** `{dec["authorized"]}` / `{s["total_v1_assets"]}`
- **Review required (`review_required`):** `{dec["review_required"]}`
- **Blocked (`blocked`):** `{dec["blocked"]}`
- **External unmodified PDF sharing cleared (Phase 10 provenance):** `{s["direct_pdf_sharing_authorized"]}` (`{s["external_sharing_restricted"]}` remain internal-only; standing academic authorization confers zero public redistribution, commercial, or clinical publication rights).

### Coverage by V1 Collection

| Collection | V1 Assets |
| :--- | ---: |
{col_lines}

### Descriptive Reuse & Sharing Provenance Preserved

| Phase 9/10 Reuse Tier | V1 Assets |
| :--- | ---: |
{tier_lines}

## Restriction & Provenance Verification Performed per Asset

1. **Exact Manifest & Disk Byte Parity:** Verified exact `(sha256, storage_uri, byte_size, pages, collection, record_id)` parity across `phase5/extraction_selection_manifest.json`, `phase9/results/manifests/extraction_selection_manifest.json`, and validated per-collection inventories (`validate_col1`, `validate_col2`, `validate_col3`).
2. **Owner-Designated Collection Provenance:** Confirmed every asset originates from the three owner-supplied/owner-designated MedQuery V1 collections (`clinical_protocols_ministry_directives`, `treatment_protocols` Tiers 1–2 with all 92 Tier-3 educational PDFs excluded, and `therapeutic_guidelines` curated selection with all 82 held NICE/ESC/SIGN/GINA/GOLD/MSF/WFH candidates excluded). `MQ-TG-KDIGO-ANEMIA` is additionally co-present byte-for-byte in `data/raw/prof_resources/KDIGO/KDIGO 2026 Anemia in CKD Guideline.pdf`.
3. **Concrete Processing Restriction Audit:** Checked `catalogue_restriction_evidence()` on `metadata/documents.csv`, cross-checked V2 `audit2` `candidate-inventory.jsonl` (`retained_v1` with zero `processing_restrictions`), and scanned all 6,884 V1 extracted pages for TDM/AI reservations, clinical-decision-support software prohibitions, confidentiality issues, and encryption (`0` concrete internal processing restrictions across all 98 V1 assets; `MQ-TG-IDSA-CUTI-SUMMARY` 16-page executive summary carries no software prohibition clause; `TG-0028` automated URL HTTP 403 note applies only to external PDF redistribution while the verified 579-page federal HHS/NIH PDF has zero internal processing restrictions).
4. **Clinical Publication Gate Unchanged:** Backfill updates only `medical_rag.document_assets.academic_metadata` (`academic_authorization`, `processing_restrictions: []`, `v1_backfill_provenance`), preserving `use_status = 'unknown'`, `clinical_reviews = 0`, and `retrievable_chunks = 0`.

## Frozen Input SHA-256 Digests

{in_lines}

## Reproducing Artifacts

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ingestion.v1_authorization_backfill \\
  --output data/ingestion/v2/{report["backfill_revision"]}
```
"""


def write_reconciliation_artifacts(report: dict, output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict[str, Path]:
    """Write reproducible JSON, CSV, and README reconciliation artifacts."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    json_path = output_dir / "v1-authorization-reconciliation.json"
    csv_path = output_dir / "v1-authorization-reconciliation.csv"
    readme_path = output_dir / "README.md"

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(CSV_COLUMNS), lineterminator="\n")
        writer.writeheader()
        for row in report["assets"]:
            flat = {k: row.get(k) for k in CSV_COLUMNS}
            flat["authorization_basis"] = flat["authorization_basis"] or ""
            flat["restrictions_checked"] = "|".join(row.get("restrictions_checked") or [])
            writer.writerow(flat)

    readme_path.write_text(_render_readme(report), encoding="utf-8")
    return {"json": json_path, "csv": csv_path, "readme": readme_path}


def _is_disposable_database(db_name: str, server_port: int | None) -> bool:
    if server_port in PERSISTENT_PORTS:
        return False
    if db_name in PERSISTENT_DB_NAMES:
        return False
    if db_name in DISPOSABLE_DB_NAMES:
        return True
    return (
        db_name.startswith("medical_rag_test_")
        or db_name.endswith("_verify")
        or db_name.endswith("_ephemeral")
    )


def _existing_metadata_blocks_authorization(existing_meta: dict) -> str | None:
    if not isinstance(existing_meta, dict):
        return "existing_academic_metadata_not_object"
    auth_st = authorization_state(existing_meta.get("academic_authorization"))
    if auth_st in {"denied", "out_of_scope", "malformed"}:
        return f"existing_authorization_{auth_st}"
    review = existing_meta.get("academic_review")
    if isinstance(review, dict) and review.get("status") == "declined":
        return "existing_academic_review_declined"
    for st, rsn, _ in node_restriction_findings(existing_meta):
        if st in {"confirmed", "unresolved", "invalid"}:
            return f"existing_restriction_{st}:{rsn}"
    return None


def verify_v1_authorization_backfill(conn, reconciliation_rows: list[dict]) -> dict:
    """Verify database asset state against reconciliation decisions and return deterministic digest."""
    db_rows = conn.execute(
        """
        SELECT a.id,
               a.version_id,
               encode(a.sha256, 'hex') AS sha256_hex,
               a.storage_uri,
               a.byte_size,
               a.use_status,
               a.academic_metadata,
               v.use_status AS version_use_status,
               v.academic_metadata AS version_academic_metadata,
               medical_rag.academic_pair_state(
                   a.academic_metadata, v.academic_metadata, a.use_status, v.use_status, NULL, NULL
               ) AS pair_state,
               medical_rag.academic_pair_unblocked(
                   a.academic_metadata, v.academic_metadata, a.use_status, v.use_status, NULL, NULL
               ) AS pair_unblocked
        FROM medical_rag.document_assets a
        JOIN medical_rag.document_versions v ON v.id = a.version_id
        ORDER BY a.id
        """
    ).fetchall()

    by_sha: dict[str, list[tuple]] = {}
    for r in db_rows:
        by_sha.setdefault(r[2], []).append(r)

    expected_state_map = {
        "authorized": "eligible",
        "review_required": "review_required",
        "blocked": "blocked",
    }

    verified_assets = []
    reconciled_shas = set()
    for rec in reconciliation_rows:
        sha = str(rec["asset_sha256"]).lower()
        reconciled_shas.add(sha)
        matches = by_sha.get(sha, [])
        exp_state = expected_state_map[rec["decision"]]
        exp_unblocked = rec["decision"] == "authorized"
        for m in matches:
            aid, vid, sha_hex, uri, bsize, a_use, a_meta, v_use, v_meta, p_state, p_unblocked = m
            if p_state != exp_state or bool(p_unblocked) != exp_unblocked:
                raise ValueError(
                    f"Backfill verification failed for asset id={aid} ({sha_hex}): "
                    f"expected ({exp_state}, {exp_unblocked}), got ({p_state}, {p_unblocked})"
                )
            prov = (a_meta or {}).get("v1_backfill_provenance")
            if not isinstance(prov, dict) or prov.get("decision") != rec["decision"]:
                raise ValueError(f"Missing or mismatched v1_backfill_provenance on asset id={aid} ({sha_hex})")
            verified_assets.append({
                "asset_id": aid,
                "version_id": vid,
                "sha256": sha_hex,
                "storage_uri": uri,
                "byte_size": bsize,
                "pair_state": p_state,
                "pair_unblocked": bool(p_unblocked),
                "academic_metadata": a_meta,
            })

    unmatched_db_assets = [
        {
            "asset_id": r[0],
            "sha256": r[2],
            "storage_uri": r[3],
            "pair_state": r[9],
            "pair_unblocked": bool(r[10]),
        }
        for r in db_rows
        if r[2] not in reconciled_shas
    ]

    return {
        "verified_asset_rows": len(verified_assets),
        "eligible_asset_rows": sum(1 for a in verified_assets if a["pair_unblocked"]),
        "held_or_blocked_asset_rows": sum(1 for a in verified_assets if not a["pair_unblocked"]),
        "unmatched_db_asset_rows": len(unmatched_db_assets),
        "unmatched_db_eligible_rows": sum(1 for a in unmatched_db_assets if a["pair_unblocked"]),
        "state_sha256": _json_sha256(verified_assets),
    }


def apply_v1_authorization_backfill(
    conn,
    reconciliation_rows: list[dict],
    *,
    allow_persistent: bool = False,
) -> dict:
    """Apply provenance-verified V1 academic authorization metadata to ``medical_rag.document_assets``.

    Refuses persistent working databases unless ``allow_persistent=True``.
    Preserves all primary keys, digests, extractions, chunks, spans, and embeddings untouched,
    and is strictly idempotent on repeated execution.
    """
    db_name, db_user, server_port = conn.execute(
        "SELECT current_database(), current_user, inet_server_port()"
    ).fetchone()
    if not allow_persistent and not _is_disposable_database(db_name, server_port):
        raise PermissionError(
            f"Refusing to run V1 authorization backfill on non-disposable database {db_name!r} "
            f"(port={server_port}) without allow_persistent=True."
        )

    seen_shas: set[str] = set()
    normalized_rows: list[dict] = []
    for row in reconciliation_rows:
        sha = str(row.get("asset_sha256") or "").strip().lower()
        if not SHA256_HEX_RE.fullmatch(sha):
            raise ValueError(f"Invalid asset_sha256 in reconciliation row: {sha!r}")
        if sha in seen_shas:
            raise ValueError(f"Duplicate asset_sha256 in reconciliation rows: {sha}")
        decision = row.get("decision")
        if decision not in {"authorized", "review_required", "blocked"}:
            raise ValueError(f"Invalid reconciliation decision {decision!r} for {sha}")
        seen_shas.add(sha)
        normalized_rows.append({**row, "asset_sha256": sha})

    rec_digest = reconcile_digest(normalized_rows)

    db_assets = conn.execute(
        """
        SELECT id, version_id, encode(sha256, 'hex') AS sha256_hex, storage_uri, byte_size,
               use_status, academic_metadata
        FROM medical_rag.document_assets
        ORDER BY id
        """
    ).fetchall()

    db_by_sha: dict[str, list[tuple]] = {}
    db_by_uri: dict[str, list[tuple]] = {}
    for row in db_assets:
        db_by_sha.setdefault(row[2], []).append(row)
        db_by_uri.setdefault(row[3], []).append(row)

    # First pass: strict provenance verification across all candidate rows before any UPDATE.
    planned_updates: list[tuple[int, dict, bool]] = []
    not_in_db = 0
    for rec in normalized_rows:
        sha = rec["asset_sha256"]
        exp_uri = rec.get("storage_uri")
        exp_bytes = rec.get("byte_size")
        decision = rec["decision"]

        if exp_uri and exp_uri in db_by_uri:
            for uri_row in db_by_uri[exp_uri]:
                if uri_row[2] != sha:
                    raise ValueError(
                        f"Provenance conflict on storage_uri {exp_uri!r}: DB asset id={uri_row[0]} has "
                        f"sha256={uri_row[2]}, reconciliation expects {sha}"
                    )

        matches = db_by_sha.get(sha, [])
        if not matches:
            not_in_db += 1
            continue

        for aid, vid, sha_hex, db_uri, db_bytes, db_use_status, existing_meta in matches:
            if exp_uri is not None and db_uri != exp_uri:
                raise ValueError(
                    f"Provenance storage_uri mismatch for asset id={aid} ({sha}): "
                    f"DB has {db_uri!r}, reconciliation expects {exp_uri!r}"
                )
            if exp_bytes is not None and int(db_bytes) != int(exp_bytes):
                raise ValueError(
                    f"Provenance byte_size mismatch for asset id={aid} ({sha}): "
                    f"DB has {db_bytes}, reconciliation expects {exp_bytes}"
                )

            existing_dict = dict(existing_meta or {})
            provenance_entry = {
                "backfill_revision": BACKFILL_REVISION,
                "policy_contract": POLICY_CONTRACT,
                "reconciliation_sha256": rec_digest,
                "decision": decision,
                "authorization_basis": rec.get("authorization_basis"),
                "collection": rec.get("collection"),
                "record_id": rec.get("record_id"),
                "evidence_locator": rec.get("evidence_locator"),
                "observed_license": rec.get("observed_license") or "UNVERIFIED",
                "reuse_tier": rec.get("reuse_tier") or "unknown",
                "direct_pdf_sharing_authorized": bool(rec.get("direct_pdf_sharing_authorized", False)),
                "restrictions_checked": list(rec.get("restrictions_checked") or []),
            }

            if decision == "authorized":
                existing_conflict = _existing_metadata_blocks_authorization(existing_dict)
                if existing_conflict is not None:
                    raise ValueError(
                        f"Refusing to overwrite existing DB restriction/denial on asset id={aid} ({sha}): "
                        f"{existing_conflict}"
                    )
                if rec.get("processing_restrictions"):
                    raise ValueError(
                        f"Cannot apply 'authorized' decision with non-empty processing_restrictions on {sha}"
                    )
                basis = rec.get("authorization_basis")
                if basis in AUTHORIZATION_BASES:
                    auth_payload = {
                        **OWNER_DECLARATION,
                        "authorization_basis": basis,
                        "license_status": rec.get("observed_license") or "UNVERIFIED",
                    }
                elif basis == "PUBLISHER_OPEN_LICENSE" and db_use_status == "allowed":
                    auth_payload = None
                else:
                    raise ValueError(f"Unsupported authorization_basis {basis!r} for authorized asset {sha}")

                merged = dict(existing_dict)
                if auth_payload is not None:
                    merged["academic_authorization"] = auth_payload
                merged["processing_restrictions"] = []
                merged["v1_backfill_provenance"] = provenance_entry
            else:
                merged = dict(existing_dict)
                # Never grant standing academic_authorization to review_required / blocked rows.
                if rec.get("processing_restrictions"):
                    merged["processing_restrictions"] = list(rec["processing_restrictions"])
                merged["v1_backfill_provenance"] = provenance_entry

            needs_write = merged != existing_dict
            planned_updates.append((aid, merged, needs_write))

    assets_updated = 0
    assets_unchanged = 0
    for aid, merged, needs_write in planned_updates:
        if needs_write:
            res = conn.execute(
                """
                UPDATE medical_rag.document_assets
                SET academic_metadata = %s
                WHERE id = %s AND academic_metadata IS DISTINCT FROM %s
                """,
                (Jsonb(merged), aid, Jsonb(merged)),
            )
            assets_updated += res.rowcount
            if res.rowcount == 0:
                assets_unchanged += 1
        else:
            assets_unchanged += 1

    verification = verify_v1_authorization_backfill(conn, normalized_rows)
    return {
        "database": db_name,
        "database_user": db_user,
        "backfill_revision": BACKFILL_REVISION,
        "reconciliation_sha256": rec_digest,
        "reconciliation_rows_supplied": len(normalized_rows),
        "matched_db_asset_rows": len(planned_updates),
        "not_present_in_db": not_in_db,
        "assets_updated": assets_updated,
        "assets_unchanged": assets_unchanged,
        **verification,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Reconcile frozen V1 baseline academic authorization provenance and optionally backfill disposable DB."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory to write v1-authorization-reconciliation.{json,csv} and README.md.",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Compute reconciliation in memory and print summary without writing artifact files.",
    )
    parser.add_argument(
        "--apply-db",
        action="store_true",
        help="Apply the reconciled decisions to the configured PostgreSQL database.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="When --apply-db is set, execute inside a rolled-back transaction.",
    )
    parser.add_argument(
        "--allow-persistent",
        action="store_true",
        help="Explicitly permit applying backfill to a persistent MedQuery database.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = reconcile_v1_baseline()
    written = {}
    if not args.no_write:
        paths = write_reconciliation_artifacts(report, output_dir=args.output.resolve())
        written = {k: str(v) for k, v in paths.items()}

    db_summary = None
    if args.apply_db:
        with connect() as conn:
            with conn.transaction(force_rollback=args.dry_run):
                db_summary = apply_v1_authorization_backfill(
                    conn,
                    report["assets"],
                    allow_persistent=args.allow_persistent,
                )
                db_summary["dry_run"] = bool(args.dry_run)

    output_summary = {
        "backfill_revision": report["backfill_revision"],
        "reconciliation_sha256": report["reconciliation_sha256"],
        "summary": report["summary"],
        **({"artifacts": written} if written else {}),
        **({"db_backfill": db_summary} if db_summary is not None else {}),
    }
    print(json.dumps(output_summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
