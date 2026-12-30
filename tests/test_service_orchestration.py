import sys
import types

from rag.service import RAGService

SHA_A = "a" * 64
SHA_B = "b" * 64


class Decision:
    def __init__(self, eligible=True):
        self.eligible = eligible


class FakePipeline:
    def __init__(self, results, evidence_status="retrieved"):
        self.results = results
        self.evidence_status = evidence_status
        self.calls = []

    def search(self, query, **kwargs):
        self.calls.append((query, kwargs))
        return {
            "query": query,
            "mode": kwargs["mode"],
            "research_only": True,
            "evidence_status": self.evidence_status,
            "candidate_count": len(self.results),
            "results": list(self.results),
        }


class FakeGenerator:
    """Matches Amine's exact LocalGenerator.generate positional/keyword signature."""
    def __init__(self, overlength_once=False, status="ok"):
        self.overlength_once = overlength_once
        self.status = status
        self.calls = []

    def generate(self, question, language, passages, *, decisions, max_input=4096, max_new_tokens=512):
        self.calls.append({
            "question": question,
            "language": language,
            "passages": passages,
            "decisions": decisions,
            "max_input": max_input,
            "max_new_tokens": max_new_tokens,
        })
        if self.overlength_once and len(self.calls) == 1:
            return {"response": {"answer": "ABSTAIN", "citations": [], "abstained": True, "language": language},
                    "evidence": [], "metrics": {"status": "overlength"}}
        if self.status != "ok":
            return {"response": {"answer": "ABSTAIN", "citations": [], "abstained": True, "language": language},
                    "evidence": [], "metrics": {"status": self.status}}
        evidence = [
            {
                "chunk_id": str(p["chunk_id"]),
                "citation_id": f"C{i}",
                "asset_sha256": p["asset_sha256"],
                "text": p["retrieval_text"],
                "page": p["page"],
                "section": p["section"],
                "issuer": p.get("issuer"),
                "jurisdiction": p.get("jurisdiction"),
                "edition": p.get("edition"),
                "eligible": True,
            }
            for i, p in enumerate(passages, start=1)
        ]
        response = {
            "answer": "Evidence supports this. [C1]" if evidence else "ABSTAIN",
            "citations": ["C1"] if evidence else [],
            "abstained": not bool(evidence),
            "language": language,
        }
        return {"response": response, "evidence": evidence,
                "metrics": {"status": "ok" if evidence else "no_evidence"}}


def passage(chunk_id, sha, page):
    return {
        "chunk_id": chunk_id,
        "sha": sha,
        "digest": f"digest-{chunk_id}",
        "title": f"Title {chunk_id}",
        "publisher": "Academic Publisher",
        "retrieval_text": f"Complete passage {chunk_id}.",
        "jurisdiction_codes": [],
        "spans": [{"physical_page": page, "section_key": "2.1", "printed_page_label": str(page)}],
    }


def install_fake_authorization(monkeypatch, eligible=True):
    # Inject only the authorization function, avoiding a real database dependency in tests.
    authorization_module = types.ModuleType("retrieval.authorization")

    def build_processing_decisions(adapter, passages):
        return {str(p["chunk_id"]): Decision(eligible) for p in passages}

    authorization_module.build_processing_decisions = build_processing_decisions
    monkeypatch.setitem(sys.modules, "retrieval.authorization", authorization_module)


def test_exact_generator_signature_original_question_and_exact_evidence(monkeypatch):
    install_fake_authorization(monkeypatch)
    pipeline = FakePipeline([passage("one", SHA_A, 12)])
    generator = FakeGenerator()
    captured = {}

    def verifier(request):
        captured["request"] = request
        return {"final_action": "return_answer", "verdict": "supported"}

    service = RAGService(pipeline, object(), generator, verifier)
    result = service.answer(
        original_question="Question d'origine",
        retrieval_query="question réécrite",
        processed_query={"language": "fr", "normalized": "question normalisée"},
        requested_language="fr",
    )

    assert result["answer"] == "Evidence supports this. [C1]"
    assert pipeline.calls[0][0] == "question réécrite"
    assert pipeline.calls[0][1]["allow_research_only"] is True
    assert generator.calls[0]["question"] == "Question d'origine"
    assert generator.calls[0]["language"] == "fr"
    assert captured["request"]["question"] == "Question d'origine"
    assert captured["request"]["evidence"] is result["evidence"]
    assert result["citations"][0]["page"] == 12
    assert result["scope"]["clinical_use_allowed"] is False


def test_retries_by_dropping_last_complete_passage_on_overlength(monkeypatch):
    install_fake_authorization(monkeypatch)
    pipeline = FakePipeline([passage("one", SHA_A, 12), passage("two", SHA_B, 13)])
    generator = FakeGenerator(overlength_once=True)
    verifier_calls = []

    def verifier(request):
        verifier_calls.append(request)
        return {"final_action": "return_answer"}

    service = RAGService(pipeline, object(), generator, verifier)
    result = service.answer(
        original_question="Original", retrieval_query="Search",
        processed_query={"language": "en"}, requested_language="en",
    )
    assert len(generator.calls) == 2
    assert len(generator.calls[0]["passages"]) == 2
    assert len(generator.calls[1]["passages"]) == 1
    assert generator.calls[1]["passages"][0]["chunk_id"] == "one"
    assert result["repack_attempts"] == 2
    assert len(verifier_calls) == 1


def test_insufficient_retrieval_sends_no_exploratory_candidates(monkeypatch):
    install_fake_authorization(monkeypatch)
    pipeline = FakePipeline([passage("one", SHA_A, 12)], evidence_status="insufficient")
    generator = FakeGenerator()

    def verifier(request):
        assert request["evidence"] == []
        return {"final_action": "return_answer"}

    service = RAGService(pipeline, object(), generator, verifier)
    result = service.answer(
        original_question="Original", retrieval_query="Search",
        processed_query={"language": "en"}, requested_language="en",
    )
    assert generator.calls[0]["passages"] == []
    assert result["answer"] == "ABSTAIN"


def test_non_ok_generation_status_never_releases_prose(monkeypatch):
    install_fake_authorization(monkeypatch)
    pipeline = FakePipeline([passage("one", SHA_A, 12)])
    generator = FakeGenerator(status="invalid_output")
    service = RAGService(
        pipeline, object(), generator,
        lambda request: {"final_action": "return_answer"},
    )
    result = service.answer(
        original_question="Original", retrieval_query="Search",
        processed_query={"language": "en"}, requested_language="en",
    )
    assert result["answer"] == "ABSTAIN"


def test_missing_authorization_decision_fails_the_whole_selected_batch(monkeypatch):
    install_fake_authorization(monkeypatch, eligible=False)
    pipeline = FakePipeline([passage("one", SHA_A, 12)])
    generator = FakeGenerator()
    service = RAGService(
        pipeline, object(), generator,
        lambda request: {"final_action": "return_answer"},
    )
    import pytest
    with pytest.raises(PermissionError):
        service.answer(
            original_question="Original", retrieval_query="Search",
            processed_query={"language": "en"}, requested_language="en",
        )
    assert generator.calls == []
