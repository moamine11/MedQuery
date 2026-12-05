"""Metadata adapter for the Treatment Protocols collection (Collection 2)."""

import json
from pathlib import Path, PurePosixPath
import re

from .academic_policy import OWNER_DECLARATION
from .intake import IntakeError, discover, open_local

# Cover-verified metadata overrides for Tier 1 (Official Algeria) and Tier 2 (International).
# Missing URLs and missing copy_log.csv provenance remain explicitly unresolved.
TIER12_OVERRIDES = {
    "1_official_algeria/context_strategy/DZ_ncd_strategic-plan_2015-2019_fr.pdf": {
        "record_id": "MQ-TP-DZ-NCD-PLAN-2015",
        "title": "Plan stratégique national multisectoriel de lutte intégrée contre les facteurs de risque des maladies non transmissibles 2015–2019",
        "language": "fr",
        "content_languages": ["fr", "ar"],
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie)", "kind": "government", "country": "DZ"},
        "document_type": "public_health_guidance",
        "authority": "contextual",
        "publication_date": "2015",
        "edition": "2015-2019",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "general"},
        "evidence": [{"field": "cover_and_preface", "locator": "1_official_algeria/context_strategy/DZ_ncd_strategic-plan_2015-2019_fr.pdf#page=1-3"}],
    },
    "1_official_algeria/context_strategy/DZ_ncd_targets_en.pdf": {
        "record_id": "MQ-TP-DZ-NCD-TARGETS",
        "title": "National NCD Targets for Algeria",
        "language": "en",
        "issuer": {"name": "Ministère de la Santé (Algérie) (WHO NCD Country Capacity profile)", "kind": "government", "country": "DZ"},
        "document_type": "public_health_guidance",
        "authority": "contextual",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "general"},
        "evidence": [{"field": "page_text_and_report", "locator": "1_official_algeria/context_strategy/DZ_ncd_targets_en.pdf#page=1"}],
    },
    "1_official_algeria/endocrinology/DZ_endocrino_diabetes-good-practice-guide_2014_fr.pdf": {
        "record_id": "MQ-TP-DZ-DIABETES-2014",
        "title": "Guide de bonnes pratiques en diabétologie",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie)", "kind": "government", "country": "DZ"},
        "document_type": "clinical_guideline",
        "authority": "official_national",
        "publication_date": "2014",
        "edition": "2e édition (2014)",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "general"},
        "evidence": [{"field": "cover_and_foreword", "locator": "1_official_algeria/endocrinology/DZ_endocrino_diabetes-good-practice-guide_2014_fr.pdf#page=1-2"}],
    },
    "1_official_algeria/endocrinology/DZ_endocrino_diabetes-ministerial-instruction_2015_fr.pdf": {
        "record_id": "MQ-TP-DZ-DIABETES-INSTR-2015",
        "title": "Instruction n° 425 du 13 mars 2015 relative à l'application des directives nationales concernant les bonnes pratiques en diabétologie",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie), DGPPS", "kind": "government", "country": "DZ"},
        "document_type": "ministerial_instruction",
        "authority": "official_national",
        "publication_date": "2015-03-13",
        "edition": "Instruction n° 425 (2015-03-13)",
        "identifiers": [{"scheme": "ministerial_instruction", "value": "Instruction n° 425", "namespace": "dz_msprh", "scope": "document", "verified": True, "evidence": "Page 1 header"}],
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "general"},
        "relations": [{"type": "related_to", "target": "MQ-TP-DZ-DIABETES-2014", "state": "candidate", "note": "Directs application of national diabetes good-practice guidelines."}],
        "evidence": [{"field": "document_header", "locator": "1_official_algeria/endocrinology/DZ_endocrino_diabetes-ministerial-instruction_2015_fr.pdf#page=1"}],
    },
    "1_official_algeria/obstetrics/DZ_obstetrics_pregnancy-childbirth-postnatal-protocols_2025_frar.pdf": {
        "record_id": "MQ-TP-DZ-MATERNITY-2025",
        "title": "Protocoles et procédures de prise en charge de la grossesse, de l’accouchement et de la période postnatale",
        "language": "fr",
        "content_languages": ["fr", "ar"],
        "issuer": {"name": "Ministère de la Santé (Algérie), DGSSRH, with UNICEF Algeria", "kind": "government", "country": "DZ"},
        "document_type": "clinical_protocol",
        "authority": "official_national",
        "publication_date": "2025",
        "edition": "2025 edition (UNICEF Algeria distribution)",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "restricted", "population_text": "Pregnant, birthing, and postnatal women", "rules": [{"effect": "include", "population_label": "Pregnant, birthing, and postnatal women", "sex": "female", "pregnancy_status": "pregnant_or_postnatal"}]},
        "evidence": [{"field": "cover_and_imprint", "locator": "1_official_algeria/obstetrics/DZ_obstetrics_pregnancy-childbirth-postnatal-protocols_2025_frar.pdf#page=1"}],
    },
    "1_official_algeria/oncology/DZ_onco_breast-cancer-manual_na_fr.pdf": {
        "record_id": "MQ-TP-DZ-ONCO-BREAST-2016",
        "title": "Manuel de prise en charge du cancer du sein",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie), DGSS", "kind": "government", "country": "DZ"},
        "document_type": "clinical_protocol",
        "authority": "official_national",
        "publication_date": "2016-02",
        "edition": "Février 2016",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "unknown"},
        "evidence": [{"field": "cover_date", "locator": "1_official_algeria/oncology/DZ_onco_breast-cancer-manual_na_fr.pdf#page=1"}],
    },
    "1_official_algeria/oncology/DZ_onco_colon-cancer-guide_na_fr.pdf": {
        "record_id": "MQ-TP-DZ-ONCO-COLON-2016",
        "title": "Manuel de prise en charge du cancer du colon",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie), DGSS", "kind": "government", "country": "DZ"},
        "document_type": "clinical_protocol",
        "authority": "official_national",
        "publication_date": "2016-02",
        "edition": "Février 2016",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "unknown"},
        "evidence": [{"field": "cover_date", "locator": "1_official_algeria/oncology/DZ_onco_colon-cancer-guide_na_fr.pdf#page=1"}],
    },
    "1_official_algeria/oncology/DZ_onco_colon-cancer-manual_na_fr.pdf": {
        "record_id": "MQ-TP-DZ-ONCO-CERVIX-2016",
        "title": "Manuel de prise en charge du cancer du col de l’utérus",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie)", "kind": "government", "country": "DZ"},
        "document_type": "clinical_protocol",
        "authority": "official_national",
        "publication_date": "2016-02",
        "edition": "Février 2016",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "restricted", "population_text": "Women with cervical cancer", "rules": [{"effect": "include", "population_label": "Women with cervical cancer", "sex": "female"}]},
        "evidence": [{"field": "cover_title_correction", "locator": "1_official_algeria/oncology/DZ_onco_colon-cancer-manual_na_fr.pdf#page=1", "note": "Filename says colon-cancer-manual, but cover and PDF title ('COL 2702.docx') are cervical cancer (col de l'utérus)."}],
        "adapter_context": {"filename_misnomer_corrected": True, "original_misnamed_slug": "colon-cancer-manual"},
    },
    "1_official_algeria/oncology/DZ_onco_lung-cancer-manual_na_fr.pdf": {
        "record_id": "MQ-TP-DZ-ONCO-LUNG-2016",
        "title": "Manuel de prise en charge du cancer broncho-pulmonaire",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie), DGSS", "kind": "government", "country": "DZ"},
        "document_type": "clinical_protocol",
        "authority": "official_national",
        "publication_date": "2016-02",
        "edition": "Février 2016",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "unknown"},
        "evidence": [{"field": "cover_date", "locator": "1_official_algeria/oncology/DZ_onco_lung-cancer-manual_na_fr.pdf#page=1"}],
    },
    "1_official_algeria/oncology/DZ_onco_prostate-cancer-manual_2016_fr.pdf": {
        "record_id": "MQ-TP-DZ-ONCO-PROSTATE-2016",
        "title": "Manuel de prise en charge du cancer de la prostate",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie), DGSS", "kind": "government", "country": "DZ"},
        "document_type": "clinical_protocol",
        "authority": "official_national",
        "publication_date": "2016-02",
        "edition": "Février 2016",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "restricted", "population_text": "Men with prostate cancer", "rules": [{"effect": "include", "population_label": "Men with prostate cancer", "sex": "male"}]},
        "evidence": [{"field": "cover_date", "locator": "1_official_algeria/oncology/DZ_onco_prostate-cancer-manual_2016_fr.pdf#page=1"}],
    },
    "1_official_algeria/pulmonology/DZ_pulmo_smoking-cessation-strategy_2017_fr.pdf": {
        "record_id": "MQ-TP-DZ-TOBACCO-2017",
        "title": "Stratégie nationale d’aide au sevrage tabagique",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé, de la Population et de la Réforme Hospitalière (Algérie)", "kind": "government", "country": "DZ"},
        "document_type": "clinical_guideline",
        "authority": "official_national",
        "publication_date": "2017",
        "edition": "Algérie 2017",
        "applicability": {"geography": "country_list", "countries": ["DZ"], "population": "general"},
        "evidence": [{"field": "cover_page", "locator": "1_official_algeria/pulmonology/DZ_pulmo_smoking-cessation-strategy_2017_fr.pdf#page=1"}],
    },
    "2_international/has_france/HAS_copd-care-pathway_2019_fr.pdf": {
        "record_id": "MQ-TP-HAS-COPD-2019",
        "title": "Guide du parcours de soins bronchopneumopathie chronique obstructive (BPCO)",
        "language": "fr",
        "issuer": {"name": "Haute Autorité de Santé", "kind": "public_agency", "country": "FR"},
        "document_type": "clinical_guideline",
        "authority": "international_reference",
        "publication_date": "2019-11",
        "edition": "Actualisation Novembre 2019",
        "applicability": {"geography": "country_list", "countries": ["FR"], "population": "unknown"},
    },
    "2_international/has_france/HAS_diabetes-type2-strategy_2024_fr.pdf": {
        "record_id": "MQ-TP-HAS-T2DM-2024",
        "title": "Stratégie thérapeutique du patient vivant avec un diabète de type 2",
        "language": "fr",
        "issuer": {"name": "Haute Autorité de Santé", "kind": "public_agency", "country": "FR"},
        "document_type": "clinical_guideline",
        "authority": "international_reference",
        "publication_date": "2024-05-30",
        "edition": "Mai 2024",
        "applicability": {"geography": "country_list", "countries": ["FR"], "population": "unknown"},
    },
    "2_international/has_france/HAS_hypertension-adult-memo_2016_fr.pdf": {
        "record_id": "MQ-TP-HAS-HTA-2016",
        "title": "Fiche mémo — Prise en charge de l’hypertension artérielle de l’adulte",
        "language": "fr",
        "issuer": {"name": "Haute Autorité de Santé", "kind": "public_agency", "country": "FR"},
        "document_type": "recommendation_sheet",
        "authority": "international_reference",
        "publication_date": "2016-09",
        "edition": "Septembre 2016",
        "applicability": {"geography": "country_list", "countries": ["FR"], "population": "unknown"},
    },
    "2_international/has_france/HAS_hyperthyroidism-adult_2023_fr.pdf": {
        "record_id": "MQ-TP-HAS-HYPERTHYROID-2023",
        "title": "Prise en charge des hyperthyroïdies en population générale",
        "language": "fr",
        "issuer": {"name": "Haute Autorité de Santé", "kind": "public_agency", "country": "FR"},
        "document_type": "clinical_guideline",
        "authority": "international_reference",
        "publication_date": "2022-12-15",
        "edition": "Décembre 2022",
        "applicability": {"geography": "country_list", "countries": ["FR"], "population": "general"},
    },
    "2_international/has_france/HAS_hypothyroidism-adult_2023_fr.pdf": {
        "record_id": "MQ-TP-HAS-HYPOTHYROID-2023",
        "title": "Prise en charge des hypothyroïdies chez l’adulte",
        "language": "fr",
        "issuer": {"name": "Haute Autorité de Santé", "kind": "public_agency", "country": "FR"},
        "document_type": "clinical_guideline",
        "authority": "international_reference",
        "publication_date": "2022-12-15",
        "edition": "Décembre 2022",
        "applicability": {"geography": "country_list", "countries": ["FR"], "population": "unknown"},
    },
    "2_international/has_france/HAS_low-back-pain-memo_2019_fr.pdf": {
        "record_id": "MQ-TP-HAS-LOW-BACK-PAIN-2019",
        "title": "Prise en charge du patient présentant une lombalgie commune",
        "language": "fr",
        "issuer": {"name": "Haute Autorité de Santé", "kind": "public_agency", "country": "FR"},
        "document_type": "recommendation_sheet",
        "authority": "international_reference",
        "publication_date": "2019-03",
        "edition": "Mars 2019",
        "applicability": {"geography": "country_list", "countries": ["FR"], "population": "unknown"},
    },
    "2_international/has_france/HAS_obesity-adult-recommendations_2022_fr.pdf": {
        "record_id": "MQ-TP-HAS-OBESITY-2022",
        "title": "Obésité de l’adulte : prise en charge de 2e et 3e niveaux — Partie I : prise en charge médicale — Recommandations",
        "language": "fr",
        "issuer": {"name": "Haute Autorité de Santé", "kind": "public_agency", "country": "FR"},
        "document_type": "recommendation_sheet",
        "authority": "international_reference",
        "publication_date": "2022-06-02",
        "edition": "Juin 2022",
        "applicability": {"geography": "country_list", "countries": ["FR"], "population": "unknown"},
    },
    "2_international/has_france/HAS_smoking-cessation-recommendations_2014_fr.pdf": {
        "record_id": "MQ-TP-HAS-TOBACCO-2014",
        "title": "Arrêt de la consommation de tabac : du dépistage individuel au maintien de l’abstinence en premier recours — Recommandations",
        "language": "fr",
        "issuer": {"name": "Haute Autorité de Santé", "kind": "public_agency", "country": "FR"},
        "document_type": "recommendation_sheet",
        "authority": "international_reference",
        "publication_date": "2014-10",
        "edition": "Mise à jour Octobre 2014",
        "applicability": {"geography": "country_list", "countries": ["FR"], "population": "unknown"},
    },
    "2_international/medbox/INT_cardiovascular-package-medbox_fr.pdf": {
        "record_id": "MQ-TP-WHO-HEARTS-CVD-2018",
        "title": "Guide technique pour la prise en charge des maladies cardiovasculaires dans le cadre des soins de santé primaires : Protocoles thérapeutiques basés sur des données factuelles",
        "language": "fr",
        "issuer": {"name": "World Health Organization", "kind": "intergovernmental"},
        "document_type": "clinical_protocol",
        "authority": "international_reference",
        "publication_date": "2018",
        "edition": "WHO/NMH/NVI/18.2 (2018)",
        "identifiers": [{"scheme": "who_doc_code", "value": "WHO/NMH/NVI/18.2", "namespace": "who", "scope": "document", "verified": True, "evidence": "Copyright page 4"}],
        "reuse": {"use_status": "unknown", "external_embedding_status": "unknown", "license_code": "CC BY-NC-SA 3.0 IGO", "license_url": "https://creativecommons.org/licenses/by-nc-sa/3.0/igo", "license_note": "Recorded on page 4; verify scope for project use."},
        "applicability": {"geography": "global", "population": "unknown"},
        "evidence": [{"field": "imprint_and_license", "locator": "2_international/medbox/INT_cardiovascular-package-medbox_fr.pdf#page=4"}],
    },
    "2_international/other_ministries/LB_tuberculosis-guidelines_2017_fr.pdf": {
        "record_id": "MQ-TP-LB-TB-2017",
        "title": "Guide national pour la prévention, le traitement et l’élimination de la tuberculose au Liban — Lignes directrices cliniques",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé Publique (Liban), Programme National de Lutte Contre la Tuberculose", "kind": "government", "country": "LB"},
        "document_type": "clinical_guideline",
        "authority": "international_reference",
        "publication_date": "2017",
        "edition": "2017",
        "applicability": {"geography": "country_list", "countries": ["LB"], "population": "unknown"},
    },
    "2_international/other_ministries/MA_tuberculosis-child-adolescent_fr.pdf": {
        "record_id": "MQ-TP-MA-TB-PED-2020",
        "title": "Guide national de prise en charge de la tuberculose chez l’enfant et l’adolescent",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé (Maroc), Direction de l’Épidémiologie et de Lutte contre les Maladies", "kind": "government", "country": "MA"},
        "document_type": "clinical_guideline",
        "authority": "international_reference",
        "publication_date": "2020",
        "edition": "2020",
        "applicability": {"geography": "country_list", "countries": ["MA"], "population": "restricted", "population_text": "Children and adolescents", "rules": [{"effect": "include", "population_label": "Children and adolescents", "age_days": {"min_inclusive": 0, "max_exclusive": 6575}}]},
    },
    "2_international/who_ncdccs_other_countries/MA_hypertension-adult-RBPM_fr.pdf": {
        "record_id": "MQ-TP-MA-HTA-2012",
        "title": "ALD n° 14 : L’hypertension artérielle de l’adulte — Recommandations des bonnes pratiques médicales — Guide du praticien",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé (Maroc) / ANAM", "kind": "government", "country": "MA"},
        "document_type": "clinical_guideline",
        "authority": "international_reference",
        "publication_date": "2012-01",
        "edition": "Janvier 2012",
        "identifiers": [{"scheme": "isbn", "value": "9789954085486", "scope": "document", "verified": True, "evidence": "Imprint page 2"}],
        "applicability": {"geography": "country_list", "countries": ["MA"], "population": "unknown"},
    },
    "2_international/who_ncdccs_other_countries/SN_ncd-protocols-compendium_2016_fr.pdf": {
        "record_id": "MQ-TP-SN-NCD-2016",
        "title": "Recueil de protocoles pour la prise en charge des maladies non transmissibles",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé et de l’Action Sociale (Sénégal), Direction Générale de la Santé", "kind": "government", "country": "SN"},
        "document_type": "clinical_protocol",
        "authority": "international_reference",
        "publication_date": "2016-10",
        "edition": "Octobre 2016",
        "applicability": {"geography": "country_list", "countries": ["SN"], "population": "unknown"},
    },
    "2_international/who_platform/LB_primary-care-clinical-protocols_2014_fr.pdf": {
        "record_id": "MQ-TP-LB-PHC-2014",
        "title": "Protocoles de prise en charge clinique des affections les plus courantes en soins de santé primaire",
        "language": "fr",
        "issuer": {"name": "Ministère de la Santé Publique (Liban)", "kind": "government", "country": "LB"},
        "document_type": "clinical_protocol",
        "authority": "international_reference",
        "publication_date": "2014-12",
        "edition": "Décembre 2014 (printed by WHO with UNHCR and EU support)",
        "applicability": {"geography": "country_list", "countries": ["LB"], "population": "unknown"},
    },
}


_OWNER_PROVENANCE = frozenset({
    "supplied_local", "teammate_handoff_local", "owner_supplied", "owner_designated",
})
_SUPERVISOR_PROVENANCE = frozenset({
    "supervisor_supplied", "professor_supplied", "supervisor_designated",
})
_EXTERNAL_PREFIXES = ("external", "unsolicited", "unverified", "third_party")


def _norm_token(value):
    return re.sub(r"[\s-]+", "_", value.strip().casefold()) if isinstance(value, str) else ""


def _load_provenance_spec(root, metadata, provenance):
    if metadata is not None:
        if isinstance(metadata, (dict, str)) or metadata is False:
            return metadata
        path = Path(metadata)
        return json.loads(path.read_text(encoding="utf-8"))
    try:
        with open_local(root, ["metadata", "provenance.json"]) as stream:
            return json.loads(stream.read().decode("utf-8-sig"))
    except IntakeError as error:
        if error.code != "missing_file":
            raise
    return provenance


def _resolve_tp_authorization(spec, tier, rel_path):
    """Resolve standing academic authorization from provenance, never from TIER12_OVERRIDES."""
    if tier and _norm_token(tier).startswith(_EXTERNAL_PREFIXES):
        return None, _norm_token(tier)
    if isinstance(spec, dict):
        entry = (spec.get("files") or {}).get(rel_path) if isinstance(spec.get("files"), dict) else None
        active = entry if isinstance(entry, dict) else spec
        if active.get("authorized") is False or active.get("owner_supplied") is False or active.get("owner_designated") is False:
            return None, _norm_token(active.get("origin") or active.get("acquisition_method")) or None
        if isinstance(active.get("academic_authorization"), dict):
            return dict(active["academic_authorization"]), _norm_token(
                active.get("origin") or active.get("acquisition_method")
            ) or "teammate_handoff_local"
        if any(k in active for k in ("authorization_status", "authorization_basis", "usage_scope", "academic_processing_allowed")):
            return {k: active[k] for k in (
                "authorization_status", "authorization_basis", "usage_scope", "academic_processing_allowed",
                "license_status", "public_redistribution_rights", "commercial_use",
            ) if k in active}, _norm_token(active.get("origin") or active.get("acquisition_method")) or None
        raw = active.get("origin") or active.get("provenance") or active.get("acquisition_method")
        if active.get("supervisor_supplied") is True or active.get("professor_supplied") is True:
            raw = raw or "supervisor_supplied"
        elif active.get("owner_supplied") is True or active.get("owner_designated") is True:
            raw = raw or "owner_supplied"
        spec = raw

    token = _norm_token(spec)
    if not token or token.startswith(_EXTERNAL_PREFIXES):
        return None, token or None
    if token in _SUPERVISOR_PROVENANCE:
        return {**OWNER_DECLARATION, "authorization_basis": "SUPERVISOR_AUTHORIZATION"}, token
    if token in _OWNER_PROVENANCE:
        return dict(OWNER_DECLARATION), token
    return None, token


def educational_record(rel_path, specialty, filename, category, *, auth=None, acq_method="teammate_handoff_local"):
    """Build a held educational metadata record from a Tier 3 path without inventing dates or URLs."""
    stem = PurePosixPath(filename).stem
    lang = "fr"
    if stem.endswith("_fr"):
        stem = stem[:-3]
    elif stem.endswith("_en"):
        stem, lang = stem[:-3], "en"
    elif stem.endswith("_ar"):
        stem, lang = stem[:-3], "ar"
    title_slug = stem.removeprefix("edu_").replace("_", " — ").replace("-", " ")
    record_id = "MQ-TP-EDU-" + stem.removeprefix("edu_").upper().replace("_", "-")
    asset = {
        "path": rel_path,
        "role": "primary",
        "label": filename,
    }
    if acq_method:
        asset["acquisition"] = {
            "method": acq_method,
            "evidence_note": "Original Drive copy_log.csv and acquisition URL unavailable in Collection 2 handoff.",
        }
    if auth is not None:
        asset["academic_authorization"] = dict(auth)
    record = {
        "schema_version": 1,
        "record_id": record_id,
        "categories": [category],
        "title": f"Educational course module ({specialty.replace('_', ' ')}): {title_slug}",
        "language": lang,
        "issuer": {"name": "Algerian Medical Curriculum (Public Student Drive)", "kind": "academic", "country": "DZ"},
        "document_type": "educational_material",
        "authority": "educational",
        "intake_review": "hold",
        "intake_review_reason": "educational_tier_excluded_from_v1",
        "applicability": {
            "geography": "unknown",
            "population": "unknown",
            "scope_text": "Medical student curriculum material; excluded from initial clinical extraction and indexing scope.",
        },
        "topics": [{"vocabulary": "medquery_treatment_specialty", "code": specialty, "label": specialty.replace("_", " ").title()}],
        "assets": [asset],
        "evidence": [{"field": "folder_tier_and_filename", "locator": rel_path}],
        "adapter_context": {
            "tier": "3_educational_Algeria",
            "specialty_folder": specialty,
            "excluded_from_initial_scope": True,
            "exclusion_reason": "educational_tier_excluded_from_v1",
            "copy_log_status": "missing_unknown",
        },
    }
    if auth is not None:
        record["academic_authorization"] = dict(auth)
    return record


def treatment_protocols(root, metadata, category, *, provenance="teammate_handoff_local"):
    """Yield (source locator, canonical candidate) pairs for Collection 2."""
    provenance_spec = _load_provenance_spec(root, metadata, provenance)
    for rel_path in discover(root):
        parts = PurePosixPath(rel_path).parts
        tier = parts[0] if len(parts) > 1 else ""
        specialty = parts[1] if len(parts) > 2 else ""
        filename = parts[-1]
        auth, acq_method = _resolve_tp_authorization(provenance_spec, tier, rel_path)
        if rel_path in TIER12_OVERRIDES:
            spec = TIER12_OVERRIDES[rel_path]
            asset = {
                "path": rel_path,
                "role": "primary",
                "label": spec["title"],
            }
            if acq_method:
                asset["acquisition"] = {
                    "method": acq_method,
                    "evidence_note": "Acquisition URL absent in Collection 2 handoff; see collection report for repository hosts.",
                }
            if auth is not None:
                asset["academic_authorization"] = dict(auth)
            record = {
                "schema_version": 1,
                "categories": [category],
                "intake_review": "pending",
                "topics": [{"vocabulary": "medquery_treatment_specialty", "code": specialty, "label": specialty.replace("_", " ").title()}],
                "assets": [asset],
                "evidence": spec.get("evidence", [{"field": "cover_and_tier_folder", "locator": rel_path}]),
                **{k: v for k, v in spec.items() if k not in ("evidence", "adapter_context")},
                "adapter_context": {"tier": tier, "specialty_folder": specialty, **spec.get("adapter_context", {})},
            }
            if auth is not None:
                record["academic_authorization"] = dict(auth)
            yield f"path:{rel_path}", record
        elif tier == "3_educational_Algeria":
            yield f"path:{rel_path}", educational_record(
                rel_path, specialty, filename, category, auth=auth, acq_method=acq_method
            )
        else:
            asset = {"path": rel_path, "role": "primary"}
            if acq_method:
                asset["acquisition"] = {"method": acq_method}
            if auth is not None:
                asset["academic_authorization"] = dict(auth)
            record = {
                "schema_version": 1,
                "record_id": f"MQ-TP-UNCLASSIFIED-{PurePosixPath(filename).stem.upper()}",
                "categories": [category],
                "title": filename,
                "language": "und",
                "issuer": {"name": "Unresolved Collection 2 Source", "kind": "unknown"},
                "document_type": "unknown",
                "authority": "unknown",
                "intake_review": "pending",
                "assets": [asset],
                "evidence": [{"field": "discovery_only", "locator": rel_path}],
            }
            if tier or specialty:
                record["adapter_context"] = {k: v for k, v in (("tier", tier), ("specialty_folder", specialty)) if v}
            if auth is not None:
                record["academic_authorization"] = dict(auth)
            yield f"path:{rel_path}", record
