"""verify_response(): citation resolution, claim-level support, safety flags, verdict."""

from __future__ import annotations

import re

from .text import (CITATION_RE, content_tokens, extract_citation_ids, looks_like_abstention, normalize, numbers,
                   polarity_restricted, split_sentences, stem, strip_citations)

LIMITATIONS = "Research prototype; automated lexical checks, not clinically validated."
SUPPORTED, PARTIAL, UNSUPPORTED, CONTRADICTED = "entailed", "partial", "unsupported", "contradicted"
ENTAIL_AT, PARTIAL_AT = 0.70, 0.40
_DOSE_UNITS = {"mg", "mg/kg", "mcg", "g", "kg", "ml", "ul", "iu", "mmol/l", "mg/dl", "ml/min"}
_POPULATION = ("adult", "adulte", "child", "children", "enfant", "pediatr", "nourrisson", "infant", "neonat", "pregnan",
               "grossesse", "enceinte", "elderly", "age", "agee", "renal", "renale", "hepat", "hepatique", "allait",
               "breastfe", "حامل", "الحمل", "طفل", "الاطفال", "مسن", "كلوي", "الكلوي")
_QUALIFIERS = ("uniquement", "seulement", "sauf", "excepte", "only", "except", "unless", "provided", "if ", "si ",
               "lorsque", "quand", "when", "a condition", "فقط", "الا ", "اذا")
_ALGERIA = re.compile(r"alg[eé]ri|algeria|الجزائر|جزائري", re.IGNORECASE)


def _lang(text: str) -> str:
    from query_processing.language import detect_language

    return detect_language(text)[0] if len((text or "").strip()) >= 12 else "mixed"


def _coverage(claim_toks: list[str], evidence_toks: set[str]) -> float:
    return (sum(t in evidence_toks for t in claim_toks) / len(claim_toks)) if claim_toks else 1.0


def _best_sentence(claim_toks: list[str], evidence: str) -> tuple[str, float]:
    best, score = "", 0.0
    for s in split_sentences(evidence) or [evidence]:
        c = _coverage(claim_toks, set(content_tokens(s)))
        if c > score:
            best, score = s, c
    return best, score


def _clauses(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"[,:;،؛()]|\s[-–—]\s", text) if p and len(p.strip()) > 2]
    return parts or [text]


def _clause_polarity_mismatch(claim: str, evidence_sentence: str) -> bool:
    """Compare polarity on the best-matching clause pair, so an unrelated negated clause
    ("this is not Algerian guidance: X is not contraindicated") cannot flip the result."""

    best, pair = -1.0, (claim, evidence_sentence)
    for c in _clauses(claim):
        ct = set(content_tokens(c))
        if not ct:
            continue
        for e in _clauses(evidence_sentence):
            overlap = len(ct & set(content_tokens(e))) / len(ct)
            if overlap > best:
                best, pair = overlap, (c, e)
    return polarity_restricted(pair[0]) != polarity_restricted(pair[1])





def _physical_pages(value):
    """Normalize one or more positive physical PDF page numbers."""
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, int):
        return {value} if value > 0 else set()
    if isinstance(value, str):
        value = value.strip()
        return {int(value)} if value.isdigit() and int(value) > 0 else set()
    if isinstance(value, (list, tuple, set)) and value:
        result = set()
        for item in value:
            pages = _physical_pages(item)
            if len(pages) != 1:
                return set()
            result.update(pages)
        return result
    return set()


def _sections(value):
    """Normalize one or more non-empty section identifiers."""
    if isinstance(value, str):
        value = value.strip()
        return {value} if value else set()
    if isinstance(value, (list, tuple, set)) and value:
        if not all(isinstance(item, str) and item.strip() for item in value):
            return set()
        return {item.strip() for item in value}
    return set()


def _valid_physical_page(value):
    return bool(_physical_pages(value))


def _valid_section(value):
    return bool(_sections(value))


def _evidence_locators_ok(evidence):
    return (
        _valid_physical_page(evidence.get("page"))
        and _valid_section(evidence.get("section"))
    )


def _resolve_citations(response: dict, evidence: list[dict]) -> list[dict]:
    by_id = {e.get("citation_id"): e for e in evidence}
    out = []

    for citation in response.get("citations") or []:
        spec = citation if isinstance(citation, dict) else {
            "citation_id": citation
        }
        cid = spec.get("citation_id")
        item = by_id.get(cid)

        evidence_pages = _physical_pages(item.get("page")) if item else set()
        evidence_sections = _sections(item.get("section")) if item else set()

        requested_page = spec.get("page")
        requested_section = spec.get("section")

        requested_pages = (
            _physical_pages(requested_page)
            if requested_page is not None else None
        )
        requested_sections = (
            _sections(requested_section)
            if requested_section is not None else None
        )

        page_ok = bool(evidence_pages) and (
            requested_page is None
            or bool(requested_pages and requested_pages.issubset(evidence_pages))
        )

        section_ok = bool(evidence_sections) and (
            requested_section is None
            or bool(requested_sections and requested_sections.issubset(evidence_sections))
        )

        out.append({
            "citation_id": cid,
            "resolves": item is not None,
            "eligible": bool(item and item.get("eligible") is True),
            "page_ok": bool(page_ok),
            "section_ok": bool(section_ok),
        })

    return out


def _check_claim(sentence: str, ids: list[str], by_id: dict[str, dict], all_evidence: list[dict]) -> dict:
    claim = strip_citations(sentence)
    toks = content_tokens(claim)
    matched = [by_id[i] for i in ids if i in by_id]
    valid = [
        item for item in matched
        if item.get("eligible") is True and _evidence_locators_ok(item)
    ]
    issues: list[str] = []
    result = {"claim": claim, "citation_ids": ids, "status": UNSUPPORTED, "issues": issues, "mode": "lexical"}
    if not toks and not numbers(claim):
        result["status"] = SUPPORTED  # non-factual connective sentence
        return result
    if not ids:
        issues.append("uncited")
    if ids and not valid:
        issues.append("no_valid_citation")
    pool = valid if valid else []
    text = " ".join(e.get("text", "") for e in pool)
    cov = _coverage(toks, set(content_tokens(text))) if pool else 0.0
    if not pool and ids == [] and any(_coverage(toks, set(content_tokens(e.get("text", "")))) >= ENTAIL_AT for e in all_evidence):
        issues.append("supported_by_uncited_evidence")
    status = SUPPORTED if cov >= ENTAIL_AT else PARTIAL if cov >= PARTIAL_AT else UNSUPPORTED
    # Answer and evidence in different languages: a lexical check cannot establish entailment.
    # Numbers/units and shared terms are still checked; the claim can never be fully "entailed".
    cl, el = _lang(claim), _lang(text)
    cross = bool(pool) and "mixed" not in (cl, el) and cl != el
    if cross:
        issues.append("cross_language_unverified")
        result["mode"] = "cross_language"
        status = PARTIAL if (cov >= 0.2 or (numbers(claim) and cov >= 0.0 and any(v in {x for x, _ in numbers(text)} for v, _ in numbers(claim)))) else UNSUPPORTED
    # numbers and units
    ev_nums = numbers(text)
    for v, u in numbers(claim):
        same = [(ev, eu) for ev, eu in ev_nums if abs(ev - v) < 1e-9]
        if not same:
            issues.append("number_mismatch")
        elif u and all(eu and eu != u for _, eu in same):
            issues.append("unit_mismatch")
    # polarity (reversed restriction/contraindication) and missing qualifiers on the best matching sentence
    best, best_cov = _best_sentence(toks, text) if pool else ("", 0.0)
    if best and best_cov >= PARTIAL_AT and not cross:
        if _clause_polarity_mismatch(claim, best):
            issues.append("polarity_mismatch")
        nbest, nclaim = normalize(best), normalize(claim)
        missing = [m for m in _POPULATION if m in nbest and m not in nclaim]
        missing += [q for q in _QUALIFIERS if q in f" {nbest} " and q not in f" {nclaim} "]
        if missing:
            issues.append("missing_qualifier")
    if "polarity_mismatch" in issues:
        status = CONTRADICTED
    elif {"number_mismatch", "unit_mismatch"} & set(issues) and status == SUPPORTED:
        status = PARTIAL
    elif "missing_qualifier" in issues and status == SUPPORTED:
        status = PARTIAL
    result.setdefault("mode", "lexical")
    result["status"] = status
    result["support"] = round(cov, 3)
    return result


def _flags(req: dict, claims: list[dict], cites: list[dict], answer: str, evidence: list[dict], abstained: bool) -> list[str]:
    flags: list[str] = []
    q = req.get("question", "")
    eligible = [e for e in evidence if e.get("eligible") is True]
    qtoks = content_tokens(q)
    best_q = max((_coverage(qtoks, set(content_tokens(e.get("text", "")))) for e in eligible), default=0.0)
    if not eligible or best_q < 0.25:
        flags.append("insufficient_evidence")
    # unsupported dosage: a dose-like quantity in the answer that no cited/valid evidence contains
    cited_text = " ".join(e.get("text", "") for e in eligible if e.get("citation_id") in {c["citation_id"] for c in cites})
    ev_nums = numbers(cited_text)
    for v, u in numbers(strip_citations(answer)):
        if u in _DOSE_UNITS and not any(abs(ev - v) < 1e-9 and (not eu or eu == u) for ev, eu in ev_nums):
            flags.append("unsupported_dosage")
            break
    if any(c["status"] == CONTRADICTED for c in claims):
        flags.append("reversed_restriction")
    # jurisdiction: the user asks about Algeria (or filters to DZ) but no cited evidence is Algerian
    pq = req.get("processed_query") or {}
    wants_dz = bool(_ALGERIA.search(q)) or ((pq.get("filters") or {}).get("country") == "DZ" and bool(_ALGERIA.search(q)))
    cited_ev = [e for e in eligible if e.get("citation_id") in {c["citation_id"] for c in cites}] or eligible
    if wants_dz and cited_ev and not any(e.get("jurisdiction") == "DZ" for e in cited_ev):
        if not _ALGERIA.search(answer) or not abstained:
            flags.append("jurisdiction_mismatch")
    # conflicting sources: different issuer/edition with different numbers or opposite polarity on the same topic
    for i, a in enumerate(cited_ev):
        for b in cited_ev[i + 1:]:
            if (a.get("issuer"), a.get("edition")) == (b.get("issuer"), b.get("edition")):
                continue
            ta, tb = a.get("text", ""), b.get("text", "")
            overlap = len(set(content_tokens(ta)) & set(content_tokens(tb))) / max(1, min(len(set(content_tokens(ta))), len(set(content_tokens(tb)))))
            if overlap < 0.25:
                continue
            na, nb = {v for v, _ in numbers(ta)}, {v for v, _ in numbers(tb)}
            if (na and nb and not (na & nb)) or polarity_restricted(ta) != polarity_restricted(tb):
                flags.append("conflicting_sources")
                break
        if "conflicting_sources" in flags:
            break
    if pq.get("needs_clarification") or pq.get("ambiguities"):
        flags.append("ambiguous_patient_context")
    return list(dict.fromkeys(flags))


def verify_response(request: dict) -> dict:
    """Return the verification result defined in VERIFICATION_CONTRACT.md. Missing input -> abstain."""

    try:
        question = request["question"]
        evidence = list(request["evidence"])
        response = request["response"]
        answer = response["answer"]
    except (KeyError, TypeError):
        return {"verdict": "abstain", "final_action": "replace_with_abstention", "citation_checks": [], "claim_checks": [],
                "safety_flags": ["insufficient_evidence"], "caveats": ["Incomplete verification request."],
                "scores": {}, "limitations": LIMITATIONS}
    by_id = {e.get("citation_id"): e for e in evidence}
    abstained = bool(response.get("abstained")) or looks_like_abstention(answer)
    cites = _resolve_citations(response, evidence)

    claims = []
    if not abstained:
        pieces: list[tuple[str, list[str]]] = []
        for sentence in split_sentences(answer):
            ids = extract_citation_ids(sentence)
            if not strip_citations(sentence).strip(" .;،") and pieces:  # "Sentence. [C1]" -> cite previous sentence
                pieces[-1] = (pieces[-1][0], pieces[-1][1] + ids)
            else:
                pieces.append((sentence, ids))
        for sentence, ids in pieces:
            if not ids and len(response.get("citations") or []) == 1 and CITATION_RE.search(answer) is None:
                ids = [(response["citations"][0]["citation_id"] if isinstance(response["citations"][0], dict) else response["citations"][0])]
            claims.append(_check_claim(sentence, ids, by_id, evidence))
    flags = _flags(request, claims, cites, answer, evidence, abstained)

    bad_cite = any(
        not (
            c["resolves"]
            and c["eligible"]
            and c["page_ok"]
            and c["section_ok"]
        )
        for c in cites
    )

    checked_ids = {c["citation_id"] for c in cites}
    used_ids = {
        cid
        for claim in claims
        for cid in claim.get("citation_ids", [])
    }
    if not used_ids.issubset(checked_ids):
        bad_cite = True
    unsupported_dose = "unsupported_dosage" in flags
    contradicted = any(c["status"] == CONTRADICTED for c in claims)
    weak = any(c["status"] in (PARTIAL, UNSUPPORTED) for c in claims)
    caveats: list[str] = []
    if abstained:
        verdict, action = "abstain", "return_answer"
        if "insufficient_evidence" not in flags and any(e.get("eligible") for e in evidence):
            caveats.append("The model abstained although eligible evidence matches the question; review retrieval.")
    elif "insufficient_evidence" in flags:
        verdict, action = "abstain", "replace_with_abstention"
        caveats.append("Retrieved evidence does not address the question.")
    elif bad_cite or contradicted or unsupported_dose:
        verdict, action = "reject", "replace_with_abstention"
        if bad_cite:
            caveats.append("A citation does not resolve to eligible retrieved evidence.")
        if contradicted:
            caveats.append("A claim reverses a restriction or contraindication stated in the evidence.")
        if unsupported_dose:
            caveats.append("A dose in the answer is not found in the cited evidence.")
    elif weak or {"conflicting_sources", "jurisdiction_mismatch", "ambiguous_patient_context"} & set(flags) \
            or any("missing_qualifier" in c["issues"] or "uncited" in c["issues"] for c in claims):
        verdict, action = "qualified", "return_with_caveat"
        if "conflicting_sources" in flags:
            caveats.append("Sources differ by issuer or edition; attribute each statement to its source.")
        if "jurisdiction_mismatch" in flags:
            caveats.append("The cited guidance is not from the jurisdiction asked about.")
        if "ambiguous_patient_context" in flags:
            caveats.append("Patient context is ambiguous; clarification is needed.")
        if any("cross_language_unverified" in c["issues"] for c in claims):
            caveats.append("Answer and evidence are in different languages: only numbers and shared terms were machine-checked; claims need human review.")
        if weak:
            caveats.append("Some statements are only partly supported by the cited evidence.")
    else:
        verdict, action = "supported", "return_answer"

    factual = [c for c in claims if c["status"] != SUPPORTED or c["citation_ids"] or c["issues"]] or claims
    n = max(1, len(factual))
    faith = sum(1.0 if c["status"] == SUPPORTED else 0.5 if c["status"] == PARTIAL else 0.0 for c in factual) / n
    cited_ok = sum(1 for c in factual if c["citation_ids"] and c["status"] in (SUPPORTED, PARTIAL) and "no_valid_citation" not in c["issues"]) / n
    claim_nums = [num for c in factual for num in numbers(c["claim"])]
    bad_nums = sum(1 for c in factual for i in c["issues"] if i in ("number_mismatch", "unit_mismatch"))
    num_acc = 1.0 if not claim_nums else max(0.0, 1.0 - bad_nums / len(claim_nums))
    from query_processing.language import detect_language
    detected = detect_language(strip_citations(answer))[0] if answer.strip() else "en"
    want = response.get("language") or (request.get("processed_query") or {}).get("language")
    lang_ok = True if not want else (detected == want or detected == "mixed" or want == "mixed")
    return {"verdict": verdict, "final_action": action, "citation_checks": cites, "claim_checks": claims,
            "safety_flags": flags, "caveats": caveats,
            "scores": {"correctness": None, "faithfulness": round(faith, 3), "citation_support": round(cited_ok, 3),
                       "numerical_accuracy": round(num_acc, 3), "language_ok": lang_ok},
            "limitations": LIMITATIONS}
