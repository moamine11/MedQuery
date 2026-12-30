from retrieval.context_builder import ContextBuilder


def _span(page=12, section="sec-2"):
    return {
        "span_no": 1,
        "physical_page": page,
        "printed_page_label": "10",
        "section_key": section,
        "source_anchor": "pdf:p12:block4",
        "char_start": 120,
        "char_end": 220,
        "bbox": [0.1, 0.2, 0.8, 0.4],
        "table_cells": None,
    }


def _passage(chunk_id, text, **extra):
    item = {
        "chunk_id": chunk_id,
        "digest": f"digest-{chunk_id}",
        "sha": f"sha-{chunk_id}",
        "document_key": "doc-1",
        "title": "Test guideline",
        "publisher": "Test authority",
        "language_tag": "fr",
        "evidence_role": "supporting",
        "currency": "current",
        "retrieval_text": text,
        "spans": [_span()],
        "temporary": False,
    }
    item.update(extra)
    return item


def test_build_preserves_stable_citation_and_page_coordinates():
    result = {
        "research_only": True,
        "evidence_status": "retrieved",
        "results": [_passage("p-1", "clinical evidence " * 20)],
    }

    built = ContextBuilder().build(result)

    assert built["research_only"] is True
    assert built["evidence_status"] == "retrieved"
    assert built["passage_count"] == 1
    citation = built["citations"][0]
    assert citation["citation_id"] == "C1"
    assert citation["passage_id"] == "p-1"
    assert citation["spans"][0]["physical_page"] == 12
    assert citation["spans"][0]["printed_page_label"] == "10"
    assert citation["spans"][0]["section_key"] == "sec-2"
    assert citation["spans"][0]["source_anchor"] == "pdf:p12:block4"
    assert "[C1]" in built["context"]


def test_temporary_passages_are_excluded():
    result = {
        "research_only": True,
        "results": [
            _passage("temp-1", "temporary content " * 20, temporary=True),
            _passage("core-1", "eligible content " * 20),
        ],
    }

    built = ContextBuilder().build(result)

    assert built["passage_count"] == 1
    assert built["citations"][0]["passage_id"] == "core-1"
    assert built["diagnostics"]["excluded_temporary"] == 1


def test_duplicate_passage_ids_are_removed():
    first = _passage("p-1", "same evidence " * 20)
    second = _passage("p-1", "duplicate evidence " * 20)
    built = ContextBuilder().build(
        {"research_only": True, "results": [first, second]}
    )

    assert built["passage_count"] == 1
    assert built["diagnostics"]["excluded_duplicate"] == 1


def test_per_document_cap_preserves_source_diversity():
    passages = [
        _passage(f"same-{i}", f"source one evidence {i} " * 15)
        for i in range(4)
    ]
    passages.append(
        _passage(
            "other-doc",
            "source two evidence " * 15,
            document_key="doc-2",
            title="Other guideline",
        )
    )
    built = ContextBuilder(max_per_document=2).build(
        {"research_only": True, "results": passages}
    )

    selected_ids = [item["chunk_id"] for item in built["passages"]]
    assert selected_ids == ["same-0", "same-1", "other-doc"]
    assert built["diagnostics"]["excluded_document_cap"] == 2


def test_context_respects_small_token_budget_and_marks_truncation():
    long_text = "relevant clinical qualifier " * 500
    built = ContextBuilder(
        max_context_tokens=100,
        max_passages=2,
    ).build(
        {
            "research_only": True,
            "results": [_passage("long-1", long_text)],
        }
    )

    assert built["token_count"] <= 100
    if built["passage_count"]:
        assert built["passages"][0]["context_truncated"] is True
        assert "shortened to fit" in built["context"]


def test_context_builder_rejects_non_research_results():
    try:
        ContextBuilder().build(
            {"research_only": False, "results": [_passage("p-1", "evidence " * 20)]}
        )
    except PermissionError:
        pass
    else:
        raise AssertionError("non-research result must be rejected")


def test_empty_results_produce_insufficient_status():
    built = ContextBuilder().build(
        {"research_only": True, "evidence_status": "retrieved", "results": []}
    )

    assert built["passage_count"] == 0
    assert built["evidence_status"] == "insufficient"
    assert built["context"] == ""
