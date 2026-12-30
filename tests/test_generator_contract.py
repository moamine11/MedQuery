from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from experiments.adaptation import generator as g
from ingestion.academic_policy import (
    OWNER_DECLARATION,
    ProcessingDecision,
    processing_decision,
)


def make_generator(decoded="Answer [C1]."):
    generator = object.__new__(g.LocalGenerator)

    generator.tok = Mock()
    generator.tok.apply_chat_template.return_value = [1, 2, 3]

    generator.model = SimpleNamespace(
        config=SimpleNamespace(
            text_config=SimpleNamespace(max_position_embeddings=8192)
        )
    )

    generator.variant = "base"
    generator._decode = Mock(return_value=(
        decoded,
        {"status": "ok", "seconds": 0.1, "tokens_s": 10}
    ))

    return generator


def make_decision():
    decision = processing_decision(
        {}, {},
        batch_authorization=OWNER_DECLARATION
    )
    assert isinstance(decision, ProcessingDecision)
    assert decision.eligible
    return decision


def make_passages():
    sha = "a" * 64
    return [
        {
            "chunk_id": "42",
            "retrieval_text": "Evidence passage one.",
            "citation_id": "C1",
            "asset_sha256": sha,
            "spans": [{"asset_sha256": sha}],
            "page": 12,
        },
        {
            "chunk_id": "77",
            "retrieval_text": "Evidence passage two.",
            "citation_id": "C2",
            "asset_sha256": sha,
            "spans": [{"asset_sha256": sha}],
            "page": 13,
        },
    ]


def test_generator_maps_evidence_and_citations():
    generator = make_generator("First [C2]. Second [C1].")
    rows = make_passages()
    decision = make_decision()
    decisions = {"42": decision, "77": decision}

    with patch.object(g, "prompt", return_value="Rules: cite [E1]"):
        result = generator.generate(
            "Original question?",
            "en",
            rows,
            decisions=decisions,
            max_input=3,
            max_new_tokens=9,
        )

    assert result["response"]["abstained"] is False
    assert result["response"]["citations"] == ["C2", "C1"]
    assert len(result["evidence"]) == 2
    assert result["metrics"]["status"] == "ok"

    prompt = generator.tok.apply_chat_template.call_args.args[0][0]["content"]
    assert "Original question?" in prompt
    assert "[C1]" in prompt
    assert "[C2]" in prompt

    generator._decode.assert_called_once_with([1, 2, 3], 9)


def test_generator_rejects_missing_authorization():
    generator = make_generator()

    with pytest.raises(ValueError):
        generator.generate(
            "Question?",
            "en",
            make_passages(),
            decisions={},
            max_input=10,
            max_new_tokens=10,
        )


def test_generator_rejects_conflicting_source_hashes():
    rows = make_passages()[:1]
    rows[0]["spans"].append({"asset_sha256": "b" * 64})

    decision = make_decision()

    with pytest.raises(ValueError):
        g._evidence(rows, {"42": decision})


def test_generator_abstains_without_evidence():
    generator = make_generator()

    result = generator.generate(
        "Question?",
        "en",
        [],
        decisions={},
    )

    assert result["response"]["abstained"] is True
    assert result["response"]["answer"] == "ABSTAIN"
    generator._decode.assert_not_called()


def test_generator_rejects_overlength_input():
    generator = make_generator()

    result = generator.generate(
        "Question?",
        "en",
        make_passages(),
        decisions={
            "42": make_decision(),
            "77": make_decision(),
        },
        max_input=2,
        max_new_tokens=10,
    )

    assert result["metrics"]["status"] == "overlength"
    assert result["evidence"] == []
    generator._decode.assert_not_called()


def test_generator_rejects_unknown_citation_labels():
    generator = make_generator("Unsupported answer [C9].")

    decision = make_decision()

    result = generator.generate(
        "Question?",
        "en",
        make_passages(),
        decisions={"42": decision, "77": decision},
    )

    assert result["metrics"]["status"] == "invalid_output"
    assert result["response"]["abstained"] is True
