from rag.service import prepare_passage_for_generator

SHA = "a" * 64


def make_passage(spans=None):
    return {
        "chunk_id": "chunk-1",
        "sha": SHA,
        "retrieval_text": "  Original complete passage text.\nKeep this exact.  ",
        "publisher": "Research Publisher",
        "jurisdiction_codes": [],
        "spans": spans if spans is not None else [
            {"physical_page": 12, "printed_page_label": "10", "section_key": "2.1", "span_no": 1},
            {"physical_page": 12, "printed_page_label": "10", "section_key": "2.1", "span_no": 2},
        ],
    }


def test_preserves_full_text_and_maps_source_sha_to_spans():
    original = make_passage()
    result = prepare_passage_for_generator(original)
    assert result.passage is not None
    assert result.passage["retrieval_text"] == original["retrieval_text"]
    assert result.passage["asset_sha256"] == SHA
    assert all(span["asset_sha256"] == SHA for span in result.passage["spans"])
    assert result.passage["page"] == 12
    assert result.passage["section"] == "2.1"
    assert result.passage["jurisdiction"] is None
    assert result.passage["issuer"] == "Research Publisher"


def test_rejects_multi_page_passage():
    result = prepare_passage_for_generator(make_passage([
        {"physical_page": 12, "section_key": "2.1"},
        {"physical_page": 13, "section_key": "2.1"},
    ]))
    assert result.passage is None
    assert result.reason == "page_missing_or_ambiguous"


def test_rejects_missing_physical_page_even_if_printed_label_exists():
    result = prepare_passage_for_generator(make_passage([
        {"printed_page_label": "10", "section_key": "2.1"},
    ]))
    assert result.passage is None
    assert result.reason == "page_missing_or_ambiguous"


def test_rejects_multi_section_passage():
    result = prepare_passage_for_generator(make_passage([
        {"physical_page": 12, "section_key": "2.1"},
        {"physical_page": 12, "section_key": "2.2"},
    ]))
    assert result.passage is None
    assert result.reason == "section_missing_or_ambiguous"


def test_rejects_conflicting_span_hash():
    result = prepare_passage_for_generator(make_passage([
        {"physical_page": 12, "section_key": "2.1", "asset_sha256": "b" * 64},
    ]))
    assert result.passage is None
    assert result.reason == "conflicting_span_source_sha256"


def test_does_not_infer_jurisdiction_from_publisher():
    result = prepare_passage_for_generator(make_passage())
    assert result.passage is not None
    assert result.passage["jurisdiction"] is None


def test_rejects_ambiguous_jurisdiction_list():
    passage = make_passage()
    passage["jurisdiction_codes"] = ["DZ", "WHO"]
    result = prepare_passage_for_generator(passage)
    assert result.passage is None
    assert result.reason == "multiple_jurisdictions"

def test_uses_passage_level_section_label_fallback():
    passage = make_passage([
        {"physical_page": 12, "span_no": 1},
        {"physical_page": 12, "span_no": 2},
    ])
    passage["section_label"] = "2.1"

    result = prepare_passage_for_generator(passage)

    assert result.passage is not None
    assert result.passage["section"] == "2.1"


def test_rejects_non_integral_physical_page():
    passage = make_passage([
        {"physical_page": 12.5, "section_key": "2.1"},
        {"physical_page": 12.5, "section_key": "2.1"},
    ])

    result = prepare_passage_for_generator(passage)

    assert result.passage is None
    assert result.reason == "page_missing_or_ambiguous"


def test_rejects_conflicting_direct_and_code_jurisdiction():
    passage = make_passage()
    passage["jurisdiction"] = "DZ"
    passage["jurisdiction_codes"] = ["FR"]

    result = prepare_passage_for_generator(passage)

    assert result.passage is None
    assert result.reason == "multiple_jurisdictions"


def test_resolves_single_jurisdiction_code():
    passage = make_passage()
    passage["jurisdiction_codes"] = ["DZ"]

    result = prepare_passage_for_generator(passage)

    assert result.passage is not None
    assert result.passage["jurisdiction"] == "DZ"

