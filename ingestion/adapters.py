"""Metadata adapters emit (source locator, canonical candidate) pairs."""

import csv
import io
import json
from collections import defaultdict
from typing import Iterable, Protocol

from .academic_policy import OWNER_DECLARATION, catalogue_restriction_evidence, materialize_restrictions
from .intake import IntakeError, open_local
from .metadata import code
from .treatment_protocols import treatment_protocols

CATEGORIES = {"clinical_protocols_ministry_directives", "treatment_protocols", "therapeutic_guidelines",
              "pharmaceutical_formularies", "who_guidelines"}
LANGUAGES = {"french": "fr", "français": "fr", "english": "en", "arabic": "ar", "العربية": "ar"}
CONTEXTUAL_TYPE_ALIASES = {"statistical_yearbook": "other", "yearbook": "other", "health_statistics": "other"}
TYPES = {"guideline": "clinical_guideline", "protocol": "clinical_protocol",
         "administrative": "administrative_text", "education": "educational_material",
         **CONTEXTUAL_TYPE_ALIASES}


class Adapter(Protocol):
    def __call__(self, root, metadata, category) -> Iterable[tuple[str, dict]]:
        """Yield the source locator and candidate for each source row."""


def pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def canonical(root, metadata, category):
    with metadata.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                yield f"line:{number}", json.loads(line.decode("utf-8-sig" if number == 1 else "utf-8"),
                                                   object_pairs_hook=pairs, parse_constant=reject_constant)
            except ValueError as error:
                yield f"line:{number}", {"_parse_error": str(error)}


def reject_constant(value):
    raise ValueError(f"Invalid JSON number: {value}")


def csv_rows(stream, required):
    rows = csv.DictReader(stream)
    headers = rows.fieldnames or []
    if len(headers) != len(set(headers)) or not set(required).issubset(headers):
        raise ValueError("CSV needs unique headers including " + ", ".join(sorted(required)))
    for row in rows:
        extra = row.pop(None, None)
        if extra or any(value is None for value in row.values()):
            yield rows.line_num, {"_parse_error": "CSV row has the wrong number of fields."}
            continue
        yield rows.line_num, row


def language_tag(value):
    lowered = value.strip().casefold()
    return LANGUAGES.get(lowered, lowered.replace("_", "-")) or "und"


_SUPPLIED_ORIGINS = frozenset({
    "supplied_local", "teammate_handoff_local", "owner_supplied", "owner_designated",
    "supervisor_supplied", "professor_supplied", "supervisor_designated",
})
_SUPERVISOR_ORIGINS = frozenset({"supervisor_supplied", "professor_supplied", "supervisor_designated"})
# Documented provenance methods in the owner-curated Therapeutic Guidelines collection (metadata/documents.csv).
_TG_COLLECTION_ORIGINS = frozenset({
    "manual_download", "manual_intake", "prior_v3", "prior_v3_registry",
    "publisher_discovery", "targeted_discovery", "targeted_download",
})
_EXTERNAL_ORIGINS = frozenset({
    "external", "external_scrape", "external_unverified", "external_unverified_scrape",
    "third_party_unverified", "unsolicited", "unsolicited_external",
    "unverified", "unverified_external", "web_crawl_unsolicited",
})
_TRUE_TOKENS = frozenset({"1", "true", "yes"})
_FALSE_TOKENS = frozenset({"0", "false", "no"})


def _row_academic_authorization(get, *, allowed_origins=_SUPPLIED_ORIGINS, collection_provenance=None):
    explicit_keys = (
        "authorization_status", "authorization_basis", "usage_scope", "academic_processing_allowed",
    )
    if any(get(k) for k in explicit_keys):
        auth = {}
        if get("authorization_status"):
            auth["authorization_status"] = get("authorization_status")
        if get("authorization_basis"):
            auth["authorization_basis"] = get("authorization_basis")
        if get("usage_scope"):
            auth["usage_scope"] = get("usage_scope")
        raw_allowed = get("academic_processing_allowed").casefold()
        if raw_allowed == "true":
            auth["academic_processing_allowed"] = True
        elif raw_allowed == "false":
            auth["academic_processing_allowed"] = False
        elif get("academic_processing_allowed"):
            auth["academic_processing_allowed"] = get("academic_processing_allowed")
        for opt in ("license_status", "public_redistribution_rights", "commercial_use"):
            if get(opt):
                auth[opt] = get(opt)
        return auth

    if get("authorized").casefold() in _FALSE_TOKENS:
        return None
    supervisor_keys = ("supervisor_supplied", "professor_supplied", "supervisor_designated")
    owner_keys = ("owner_supplied", "owner_designated")
    supervisor_flag = any(get(k).casefold() in _TRUE_TOKENS for k in supervisor_keys)
    owner_flag = any(get(k).casefold() in _TRUE_TOKENS for k in owner_keys)
    negative_owner = any(get(k).casefold() in _FALSE_TOKENS for k in owner_keys)
    negative_supervisor = any(get(k).casefold() in _FALSE_TOKENS for k in supervisor_keys)
    if (negative_owner and not supervisor_flag) or (negative_supervisor and not owner_flag):
        return None

    origin = code(get("origin") or get("acquisition_method"))
    if (origin in _EXTERNAL_ORIGINS or origin.startswith(("external_", "unsolicited_", "unverified_"))) and not (
        owner_flag or supervisor_flag
    ):
        return None

    basis = None
    if origin in _SUPERVISOR_ORIGINS or supervisor_flag:
        basis = "SUPERVISOR_AUTHORIZATION"
    elif origin in allowed_origins or owner_flag:
        basis = OWNER_DECLARATION["authorization_basis"]
    elif not origin and collection_provenance:
        prov = code(collection_provenance)
        if prov in _SUPERVISOR_ORIGINS:
            basis = "SUPERVISOR_AUTHORIZATION"
        elif prov in (_SUPPLIED_ORIGINS | _TG_COLLECTION_ORIGINS):
            basis = OWNER_DECLARATION["authorization_basis"]
    if not basis:
        return None

    auth = {**OWNER_DECLARATION, "authorization_basis": basis}
    for opt in ("license_status", "public_redistribution_rights", "commercial_use"):
        if get(opt):
            auth[opt] = get(opt)
    return auth


def _csv_academic_authorization(get):
    return _row_academic_authorization(get, allowed_origins=_SUPPLIED_ORIGINS)


def _tg_academic_authorization(row, *, collection_provenance=None):
    return _row_academic_authorization(
        lambda field: (row.get(field) or "").strip(),
        allowed_origins=_SUPPLIED_ORIGINS | _TG_COLLECTION_ORIGINS,
        collection_provenance=collection_provenance,
    )


def generic_csv(root, metadata, category):
    with metadata.open(encoding="utf-8-sig", newline="") as stream:
        for number, raw in csv_rows(stream, {"record_id", "path", "title", "issuer"}):
            location = f"row:{number}"
            if "_parse_error" in raw:
                yield location, raw
                continue
            row = {key: value.strip() for key, value in raw.items()}
            get = lambda field: row.get(field, "")
            kind = code(get("document_type"))
            default_authority = "contextual" if kind in CONTEXTUAL_TYPE_ALIASES else "unknown"
            categories = [code(value) for value in get("categories").split("|") if value.strip()]
            record = {
                "schema_version": 1, "record_id": get("record_id"), "title": get("title"),
                "language": language_tag(get("language")), "categories": sorted(set(categories or [category])),
                "issuer": {"name": get("issuer"), "kind": code(get("issuer_kind")) or "unknown"},
                "document_type": TYPES.get(kind, kind or "unknown"),
                "authority": code(get("authority")) or default_authority,
                "assets": [{"path": get("path"), "role": "primary"}],
                "adapter_context": {"original_csv_row": raw},
            }
            record["processing_restrictions"] = materialize_restrictions(record)
            if auth := _csv_academic_authorization(get):
                record["academic_authorization"] = auth
                record["assets"][0]["academic_authorization"] = dict(auth)
            if get("issuer_country"):
                record["issuer"]["country"] = get("issuer_country").upper()
            if get("content_languages"):
                record["content_languages"] = [language_tag(value) for value in get("content_languages").split("|")]
            for field in ("edition", "publication_date", "effective_from", "effective_until", "official_url"):
                if get(field):
                    record[field] = get(field)
            acq = {k: v for k, v in (
                ("resolved_url", get("acquisition_url")),
                ("method", get("origin") or get("acquisition_method")),
            ) if v}
            if acq:
                record["assets"][0]["acquisition"] = acq
            if get("doi"):
                record["identifiers"] = [{"scheme": "doi", "value": get("doi"), "scope": "asset"}]
            reuse = {k: v for k, v in (
                ("use_status", get("use_status")),
                ("external_embedding_status", get("external_embedding_status")),
                ("license_code", get("license_code")),
                ("license_url", get("license_url")),
                ("license_note", get("license_note")),
                ("evidence_url", get("evidence_url")),
                ("evidence_note", get("evidence_note")),
                ("public_redistribution_status", get("public_redistribution_status")),
                ("commercial_reuse_status", get("commercial_reuse_status")),
                ("publisher_license_status", get("publisher_license_status")),
            ) if v}
            if reuse:
                record["assets"][0]["reuse"] = reuse
            yield location, record


def local_csv(root, name, required):
    with open_local(root, ["metadata", name]) as stream:
        yield from csv_rows(io.TextIOWrapper(stream, encoding="utf-8-sig", newline=""), required)


def optional_local_csv(root, name, required):
    try:
        yield from local_csv(root, name, required)
    except IntakeError as error:
        if error.code != "missing_file":
            raise


ISSUER_ALIASES = {
    "haute autorité de santé": ("Haute Autorité de Santé", "public_agency", "FR"),
    "haute autorité de santé (has)": ("Haute Autorité de Santé", "public_agency", "FR"),
    "national institute for health and care excellence": ("National Institute for Health and Care Excellence", "public_agency", "GB"),
    "institut national du cancer": ("Institut National du Cancer", "public_agency", "FR"),
    "centers for disease control and prevention (cdc), mmwr": ("Centers for Disease Control and Prevention (CDC)", "public_agency", "US"),
    "u.s. preventive services task force": ("U.S. Preventive Services Task Force", "public_agency", "US"),
    "u.s. department of veterans affairs and department of defense": ("U.S. Department of Veterans Affairs and Department of Defense", "government", "US"),
    "u.s. department of health and human services panel on antiretroviral guidelines for adults and adolescents (nih oarac working group)": (
        "U.S. Department of Health and Human Services (NIH OARAC)", "government", "US"),
    "world health organization": ("World Health Organization", "intergovernmental", ""),
    "world health organization, regional office for the eastern mediterranean": (
        "World Health Organization, Regional Office for the Eastern Mediterranean", "intergovernmental", ""),
    "ministère de la santé (algérie), dgpps": ("Ministère de la Santé (Algérie), DGPPS", "government", "DZ"),
    "ministère de la santé (algérie), dgssrh, with unicef algeria": (
        "Ministère de la Santé (Algérie), DGSSRH, with UNICEF Algeria", "government", "DZ"),
    "ministère de la santé / dgssrh (cover)": ("Ministère de la Santé (Algérie), DGSSRH", "government", "DZ"),
    "ministère de la santé (cover)": ("Ministère de la Santé (Algérie)", "government", "DZ"),
    "european society of cardiology": ("European Society of Cardiology", "professional_body", ""),
    "european society of cardiology (esc)": ("European Society of Cardiology", "professional_body", ""),
    "european society of human reproduction and embryology": ("European Society of Human Reproduction and Embryology", "professional_body", ""),
    "european thyroid association": ("European Thyroid Association", "professional_body", ""),
    "kidney disease: improving global outcomes": ("Kidney Disease: Improving Global Outcomes (KDIGO)", "professional_body", ""),
    "kidney disease: improving global outcomes (kdigo)": ("Kidney Disease: Improving Global Outcomes (KDIGO)", "professional_body", ""),
    "infectious diseases society of america": ("Infectious Diseases Society of America", "professional_body", "US"),
    "world federation of hemophilia": ("World Federation of Hemophilia", "professional_body", ""),
    "resuscitation council uk": ("Resuscitation Council UK", "professional_body", "GB"),
    "uk renal association": ("UK Renal Association", "professional_body", "GB"),
    "global initiative for asthma (gina)": ("Global Initiative for Asthma (GINA)", "professional_body", ""),
    "pituitary society": ("Pituitary Society", "professional_body", ""),
    "korean society of nephrology": ("Korean Society of Nephrology", "professional_body", "KR"),
    "spilf and splf": ("SPILF and SPLF", "professional_body", "FR"),
    "sfar and collaborating societies": ("SFAR and collaborating societies", "professional_body", "FR"),
    "ecmm; isham; asm": ("ECMM, ISHAM and ASM", "professional_body", ""),
    "ada, easd, jbds, aace and diabetes technology society": ("ADA, EASD, JBDS, AACE and Diabetes Technology Society", "professional_body", ""),
    "ada/easd; diabetologia, springer nature": ("ADA/EASD", "professional_body", ""),
    "société algérienne de pneumophtisiologie": ("Société Algérienne de Pneumophtisiologie", "professional_body", "DZ"),
}
TG_ROLES = {**TYPES, "translation": "clinical_guideline", "intervention_guide": "implementation_guide"}


def tg_asset(row, role, manual, *, collection_provenance=None):
    asset = {"path": row["relative_path"], "role": role, "label": row["title"],
             "adapter_context": {"original_csv_row": row}}
    values = {"requested_url": "", "resolved_url": row.get("acquisition_url"),
              "method": row.get("origin"), "acquired_on": row.get("acquisition_date"),
              "evidence_note": row.get("access_status")}
    asset["acquisition"] = {key: value for key, value in values.items() if value}
    asset["reuse"] = {key: value for key, value in {
        "license_note": row.get("license"),
        "evidence_url": row.get("rights_evidence_url"),
        "publisher_license_status": row.get("reuse_status"),
    }.items() if value}
    if auth := _tg_academic_authorization(row, collection_provenance=collection_provenance):
        asset["academic_authorization"] = auth
    if evidence := catalogue_restriction_evidence(row):
        asset["reuse"].update(use_status="restricted", evidence_note=evidence["basis"])
        asset["processing_restrictions"] = [evidence]
    else:
        asset["processing_restrictions"] = []
    if role == "annex":
        asset["attachment_type"] = code(row["role"])
    if manual:
        asset["adapter_context"]["manual_intake"] = manual
    if row.get("sha256") or row.get("byte_count") or row.get("page_count"):
        observed = {"media_type": "application/pdf"}
        for field, source in (("sha256", "sha256"), ("bytes", "byte_count"), ("pages", "page_count")):
            value = row.get(source, "")
            if value:
                observed[field] = int(value) if field != "sha256" and value.isascii() and value.isdecimal() else value
        asset["observed"] = observed
    if row.get("doi"):
        asset["identifiers"] = [{"scheme": "doi", "value": row["doi"], "scope": "asset"}]
    return asset


def tg_record(row, assets, topics, category, *, collection_provenance=None):
    issuer = row["issuing_organization"]
    name, kind, country = ISSUER_ALIASES.get(issuer.casefold(), (issuer, "unknown", ""))
    role = code(row.get("role", ""))
    raw_type = TG_ROLES.get(role, role or "unknown")
    if row["title"].casefold().startswith("instruction"):
        raw_type = "ministerial_instruction"
    elif row["title"].casefold().startswith("protocoles"):
        raw_type = "clinical_protocol"
    authority = "unknown"
    if kind == "intergovernmental":
        authority = "international_reference"
    elif kind in {"government", "public_agency"}:
        authority = "official_national" if country == "DZ" else "international_reference"
    elif kind == "professional_body":
        authority = "national_professional_society" if country == "DZ" else "international_reference"
    if raw_type in {"policy_brief", "implementation_guide"}:
        authority = "contextual"
    record = {
        "schema_version": 1, "record_id": row["document_id"], "title": row["title"],
        "categories": [category], "language": language_tag(row["language"]),
        "issuer": {"name": name, "kind": kind}, "document_type": raw_type, "authority": authority,
        "intake_review": "pending",
        "assets": assets, "applicability": {"geography": "unknown", "population": "unknown"},
        "evidence": [{"field": "catalogue_claims", "locator": f"metadata/documents.csv#{row['document_id']}"}],
    }
    if auth := _tg_academic_authorization(row, collection_provenance=collection_provenance):
        record["academic_authorization"] = auth
    if country:
        record["issuer"]["country"] = country
    for field, column in (("scope_text", "applicability"), ("population_text", "population")):
        if row.get(column):
            record["applicability"][field] = row[column]
    for field, column in (("edition", "edition"), ("publication_date", "publication_date"),
                          ("official_url", "official_source_url")):
        if row.get(column):
            record[field] = row[column]
    if row.get("identifiers"):
        record["identifiers"] = [{"scheme": "as_recorded", "value": row["identifiers"], "scope": "unresolved"}]
    if topics:
        record["topics"] = topics
    if row.get("related_id") and row.get("relation"):
        note = row["relation"]
        folded = note.casefold()
        relation = ("translation_of" if "translation of" in folded else
                    "summary_of" if "brief of" in folded or "summary of" in folded else "related_to")
        record["relations"] = [{"type": relation, "target": row["related_id"], "state": "candidate", "note": note}]
    return record


def therapeutic_guidelines(root, metadata, category, *, collection_provenance=None):
    if metadata:
        raise ValueError("Use the Therapeutic Guidelines adapter with its local metadata/ directory.")
    entries = list(local_csv(root, "documents.csv", {"relative_path", "document_id", "title", "issuing_organization", "language"}))
    active = [(line, row) for line, row in entries if row.get("relative_path")]
    by_id = {row["document_id"]: row for _, row in active}
    manual = defaultdict(list)
    topics = defaultdict(list)
    for _, row in optional_local_csv(root, "manual_acquisitions.csv", {"document_id", "sha256"}):
        if "document_id" in row:
            manual[row["document_id"], row["sha256"]].append(row)
    labels = {r["topic_id"]: r["topic"] for _, r in optional_local_csv(root, "coverage.csv", {"topic_id", "topic"})
              if "topic_id" in r}
    for _, link in optional_local_csv(root, "topic_links.csv", {"document_id", "topic_id", "scope", "scope_evidence"}):
        if link.get("topic_id") in labels:
            topics[link["document_id"]].append({"vocabulary": "medquery_therapeutic_plan", "code": link["topic_id"],
                "label": labels[link["topic_id"]], "scope_note": f"{link['scope']}: {link['scope_evidence']}"})

    annexes = defaultdict(list)
    primary = []
    for line, row in active:
        parent = by_id.get(row.get("related_id"))
        same_work = parent and row.get("work_id") and row["work_id"] == parent.get("work_id")
        if (same_work and row["language"] == parent["language"] and
                code(row.get("role", "")) in {"correction", "supplement"} and
                code(parent.get("role", "")) not in {"correction", "supplement"}):
            annexes[parent["document_id"]].append(row)
        else:
            primary.append((line, row))

    for line, row in entries:
        if "_parse_error" in row:
            yield f"row:{line}", row
    for line, row in primary:
        key = row["document_id"]
        assets = [tg_asset(row, "primary", manual[key, row.get("sha256")],
                           collection_provenance=collection_provenance)]
        assets.extend(tg_asset(annex, "annex", manual[annex["document_id"], annex.get("sha256")],
                               collection_provenance=collection_provenance)
                      for annex in annexes[key])
        yield f"row:{line}", tg_record(row, assets, topics[key], category,
                                       collection_provenance=collection_provenance)


ADAPTERS: dict[str, Adapter] = {
    "csv": generic_csv,
    "therapeutic-guidelines": therapeutic_guidelines,
    "treatment-protocols": treatment_protocols,
}
