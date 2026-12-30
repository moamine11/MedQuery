import pytest

from ingestion.academic_policy import ProcessingDecision
from retrieval.evidence import prepare_generator_passages


def fixture():
    sha = "a" * 64
    decision = ProcessingDecision(
        authorized=True,
        blockers=(),
        advisories=(),
        authorization_basis="test",
    )

    passage = {
        "chunk_id": "chunk-1",
        "sha": sha,
        "retrieval_text": "Original long passage",
        "context_text": "Fitted passage text",
        "context_citation_id": "C1",
    }

    citation = {
        "citation_id": "C1",
        "passage_id": "chunk-1",
        "sha": sha,
        "publisher": "Test publisher",
        "jurisdiction": "DZ",
        "edition": "2026",
        "spans": [
            {"physical_page": 12, "section_key": "S1", "span_no": 1},
            {"physical_page": 12, "section_key": "S1", "span_no": 2},
        ],
    }

    context = {
        "research_only": True,
        "evidence_status": "retrieved",
        "passages": [passage],
        "citations": [citation],
    }

    return context, {"chunk-1": decision}, sha


def test_uses_fitted_context_text_and_preserves_citation():
    context, decisions, sha = fixture()

    result = prepare_generator_passages(context, decisions)

    assert len(result) == 1
    item = result[0]

    assert item["retrieval_text"] == "Fitted passage text"
    assert item["retrieval_text"] != context["passages"][0]["retrieval_text"]
    assert item["citation_id"] == "C1"
    assert item["asset_sha256"] == sha
    assert item["page"] == 12
    assert item["section"] == "S1"
    assert all(s["asset_sha256"] == sha for s in item["spans"])


def test_rejects_missing_processing_decision():
    context, _, _ = fixture()

    with pytest.raises(PermissionError):
        prepare_generator_passages(context, {})


def test_rejects_citation_hash_mismatch():
    context, decisions, _ = fixture()
    context["citations"][0]["sha"] = "b" * 64

    with pytest.raises(ValueError, match="SHA mismatch"):
        prepare_generator_passages(context, decisions)


def test_withholds_missing_page_locator():
    context, decisions, _ = fixture()
    context["citations"][0]["spans"] = [
        {"source_anchor": "source:block:1"}
    ]

    assert prepare_generator_passages(context, decisions) == []


def test_does_not_mutate_original_passages():
    context, decisions, sha = fixture()
    original = dict(context["passages"][0])

    prepare_generator_passages(context, decisions)

    assert context["passages"][0] == original
    assert "asset_sha256" not in context["passages"][0]

def test_withholds_multi_page_passage():
    context, decisions, _ = fixture()
    context["citations"][0]["spans"][1]["physical_page"] = 13

    assert prepare_generator_passages(context, decisions) == []


def test_withholds_multi_section_passage():
    context, decisions, _ = fixture()
    context["citations"][0]["spans"][1]["section_key"] = "S2"

    assert prepare_generator_passages(context, decisions) == []


def test_uses_section_label_fallback():
    context, decisions, _ = fixture()
    context["passages"][0]["section_label"] = "Verified section"

    for span in context["citations"][0]["spans"]:
        span.pop("section_key")

    result = prepare_generator_passages(context, decisions)

    assert len(result) == 1
    assert result[0]["section"] == "Verified section"


def test_withholds_multiple_jurisdictions():
    context, decisions, _ = fixture()
    context["citations"][0]["jurisdiction"] = ["DZ", "FR"]

    assert prepare_generator_passages(context, decisions) == []


def test_normalizes_single_jurisdiction():
    context, decisions, _ = fixture()
    context["citations"][0]["jurisdiction"] = ["DZ"]

    result = prepare_generator_passages(context, decisions)

    assert len(result) == 1
    assert result[0]["jurisdiction"] == "DZ"

