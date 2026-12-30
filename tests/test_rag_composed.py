import importlib
import re
from types import SimpleNamespace

import pytest

from experiments.adaptation.generator import LocalGenerator
from ingestion.academic_policy import OWNER_DECLARATION, processing_decision
from rag.service import RAGService
from verification.verify import verify_response


class FakePipeline:
    def __init__(self, results, status="retrieved"):
        self.results = results
        self.status = status
        self.calls = []

    def search(self, query, **kwargs):
        self.calls.append((query, kwargs))
        return {
            "query": query,
            "mode": kwargs["mode"],
            "research_only": True,
            "evidence_status": self.status,
            "candidate_count": len(self.results),
            "results": list(self.results),
        }


class FakeTokenizer:
    def __init__(self, encoder=None):
        self.encoder = encoder or (lambda content: [1, 2, 3])
        self.calls = []

    def apply_chat_template(self, messages, **kwargs):
        content = messages[0]["content"]
        self.calls.append(content)
        return self.encoder(content)


def passage(chunk, sha, text, page, publisher="Research Publisher",
            edition="2026"):
    return {
        "chunk_id": chunk,
        "sha": sha,
        "digest": f"digest-{chunk}",
        "title": f"Protocol {chunk}",
        "title_as_published": f"Protocol {chunk}",
        "publisher": publisher,
        "edition_label": edition,
        "retrieval_text": text,
        "jurisdiction_codes": ["DZ"],
        "spans": [
            {
                "physical_page": page,
                "printed_page_label": str(page),
                "section_key": "2.1",
                "span_no": 1,
            }
        ],
    }


def install_real_authorization(monkeypatch):
    module = importlib.import_module("retrieval.authorization")

    decision = processing_decision(
        {}, {},
        batch_authorization=OWNER_DECLARATION
    )

    assert decision.eligible

    def build_decisions(adapter, passages):
        return {
            str(p["chunk_id"]): decision
            for p in passages
        }

    monkeypatch.setattr(
        module,
        "build_processing_decisions",
        build_decisions
    )


def make_generator(decoded, encoder=None):
    # Use the actual LocalGenerator.generate implementation.
    # Skip its constructor so no checkpoint or GPU is loaded.

    generator = object.__new__(LocalGenerator)

    generator.tok = FakeTokenizer(encoder)

    generator.model = SimpleNamespace(
        config=SimpleNamespace(
            text_config=SimpleNamespace(
                max_position_embeddings=8192
            )
        )
    )

    generator.variant = "base"
    decode_calls = []

    def mocked_decode(ids, limit):
        decode_calls.append((ids, limit))
        return decoded, {
            "status": "ok",
            "output_tokens": len(decoded.split()),
            "seconds": 0.01,
            "tokens_s": 100.0,
            "ttft": 0.001,
        }

    # This is the only mocked model operation.
    generator._decode = mocked_decode

    return generator, decode_calls


def make_service(monkeypatch, passages, decoded,
                 status="retrieved", max_input=4096,
                 encoder=None):

    install_real_authorization(monkeypatch)

    pipeline = FakePipeline(passages, status)
    generator, decode_calls = make_generator(decoded, encoder)

    service = RAGService(
        pipeline,
        authorization_adapter=object(),
        generator=generator,
        verifier=verify_response,
        max_input=max_input,
        max_new_tokens=32,
    )

    return service, generator, pipeline, decode_calls


def ask(service, question, language="en"):
    return service.answer(
        original_question=question,
        retrieval_query="retrieval rewrite: " + question,
        processed_query={
            "original": question,
            "normalized": question,
            "language": language,
            "filters": {},
        },
        requested_language=language,
    )


@pytest.mark.parametrize(
    "language,question,evidence_text",
    [
        (
            "en",
            "For adult patients, the protocol recommends option alpha.",
            "For adult patients, the protocol recommends option alpha.",
        ),
        (
            "fr",
            "Chez les adultes, le protocole recommande l'option alpha.",
            "Chez les adultes, le protocole recommande l'option alpha.",
        ),
        (
            "ar",
            "\u064a\u0648\u0635\u064a "
            "\u0627\u0644\u0628\u0631\u0648\u062a\u0648\u0643\u0648\u0644 "
            "\u0644\u0644\u0628\u0627\u0644\u063a\u064a\u0646 "
            "\u0628\u0627\u0644\u062e\u064a\u0627\u0631 "
            "\u0623\u0644\u0641\u0627.",
            "\u064a\u0648\u0635\u064a "
            "\u0627\u0644\u0628\u0631\u0648\u062a\u0648\u0643\u0648\u0644 "
            "\u0644\u0644\u0628\u0627\u0644\u063a\u064a\u0646 "
            "\u0628\u0627\u0644\u062e\u064a\u0627\u0631 "
            "\u0623\u0644\u0641\u0627.",
        ),
    ],
)
def test_composed_supported_answer_in_three_languages(
    monkeypatch, language, question, evidence_text
):
    p = passage("one", "a" * 64, evidence_text, 12)

    decoded = evidence_text + " [C1]"

    service, generator, pipeline, decode_calls = make_service(
        monkeypatch, [p], decoded
    )

    result = ask(service, question, language)

    assert result["answer"] == decoded
    assert result["verification"]["verdict"] == "supported"
    assert result["final_action"] == "return_answer"

    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["citation_id"] == "C1"
    assert result["evidence"][0]["eligible"] is True

    assert result["citations"][0]["page"] == 12
    assert result["citations"][0]["section"] == "2.1"

    assert pipeline.calls[0][0] != question
    assert decode_calls


def test_reordered_multi_passage_citations_remain_correct(monkeypatch):
    first = passage(
        "one", "a" * 64,
        "For adults with condition X, the protocol recommends option alpha.",
        12,
    )

    second = passage(
        "two", "b" * 64,
        "For adults with condition X, the protocol recommends option beta.",
        13,
    )

    decoded = (
        "For adults with condition X, the protocol recommends option beta [C2]. "
        "For adults with condition X, the protocol recommends option alpha [C1]."
    )

    service, _, _, _ = make_service(
        monkeypatch, [first, second], decoded
    )

    result = ask(
        service,
        "What options does the protocol recommend for adults with condition X?"
    )

    evidence_by_label = {
        e["citation_id"]: e["chunk_id"]
        for e in result["evidence"]
    }

    assert evidence_by_label == {"C1": "one", "C2": "two"}
    assert result["response"]["citations"] == ["C2", "C1"]
    assert result["verification"]["final_action"] == "return_answer"
    assert result["answer"] == decoded


def test_invalid_citation_label_never_releases_answer(monkeypatch):
    p = passage(
        "one", "a" * 64,
        "For adults, the protocol recommends option alpha.",
        12,
    )

    service, _, _, _ = make_service(
        monkeypatch,
        [p],
        "The protocol recommends option alpha [C99].",
    )

    result = ask(
        service,
        "What does the protocol recommend for adults?"
    )

    assert result["generation_metrics"]["status"] == "invalid_output"
    assert result["answer"] == "ABSTAIN"


def test_insufficient_evidence_does_not_generate(monkeypatch):
    p = passage(
        "one", "a" * 64,
        "Unrelated evidence about hospital hygiene.",
        12,
    )

    service, _, _, decode_calls = make_service(
        monkeypatch,
        [p],
        "This should never be generated [C1].",
        status="insufficient",
    )

    result = ask(
        service,
        "What is the treatment for condition X?"
    )

    assert decode_calls == []
    assert result["generation_metrics"]["status"] == "no_evidence"
    assert result["answer"] == "ABSTAIN"
    assert result["evidence"] == []


def test_overlength_retries_by_dropping_whole_passages(monkeypatch):
    first = passage(
        "one", "a" * 64,
        "For adults with condition X, the protocol recommends option alpha.",
        12,
    )

    second = passage(
        "two", "b" * 64,
        "For adults with condition X, the protocol recommends option beta.",
        13,
    )

    def encoder(content):
        block_count = len(
            re.findall(r"(?m)^\[C[1-9][0-9]*\]$", content)
        )
        return [1] * (8 if block_count >= 2 else 3)

    decoded = (
        "For adults with condition X, "
        "the protocol recommends option alpha [C1]."
    )

    service, generator, _, decode_calls = make_service(
        monkeypatch,
        [first, second],
        decoded,
        max_input=4,
        encoder=encoder,
    )

    result = ask(
        service,
        "What does the protocol recommend for adults with condition X?"
    )

    assert result["repack_attempts"] == 2
    assert len(generator.tok.calls) == 2
    assert len(decode_calls) == 1
    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["chunk_id"] == "one"
    assert result["answer"] == decoded


def test_conflicting_sources_produce_qualified_answer(monkeypatch):
    first = passage(
        "one", "a" * 64,
        "For adults with condition X, the daily treatment target is 4 units.",
        12,
        publisher="Source A",
        edition="2024",
    )

    second = passage(
        "two", "b" * 64,
        "For adults with condition X, the daily treatment target is 3 units.",
        13,
        publisher="Source B",
        edition="2026",
    )

    decoded = (
        "For adults with condition X, the daily treatment target is 4 units [C1]. "
        "A different source reports a daily treatment target of 3 units [C2]."
    )

    service, _, _, _ = make_service(
        monkeypatch, [first, second], decoded
    )

    result = ask(
        service,
        "What is the daily treatment target for adults with condition X?"
    )

    assert "conflicting_sources" in result["verification"]["safety_flags"]
    assert result["verification"]["final_action"] == "return_with_caveat"
    assert result["answer"] == decoded
    assert result["caveats"]
