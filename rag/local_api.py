"""Local research-only HTTP API for the MedQuery RAG pipeline.

Run with: python -m rag.local_api
The API loads R1, the pinned E5 query encoder, base Qwen and Sara's verifier
once at startup. It exposes only /healthz and /answer; conversation storage
remains with the Node application.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT, ROOT / "experiments" / "llm", ROOT / "experiments" / "adaptation"):
    value = str(candidate)
    if value not in sys.path:
        sys.path.insert(0, value)

from ingestion.embeddings import DEFAULT_MODEL, LocalE5Encoder, get_model_spec
from query_processing.pipeline import process_query
from retrieval.dense import DenseRetriever
from retrieval.pipeline import RetrievalPipeline
from retrieval.r1_adapter import R1DockerAdapter, R1DockerConfig
from rag.remote_generator import RemoteQwenGenerator
from rag.service import RAGService
from verification.verify import verify_response

ABSTAIN = "ABSTAIN"
_MAX_BODY = 64 * 1024
_runtime: dict[str, Any] | None = None
_model_lock = threading.Lock()


def _password_file() -> Path:
    configured = os.environ.get("MEDQUERY_R1_PASSWORD_FILE")
    if configured:
        return Path(configured).expanduser()
    windows_default = Path(r"C:\Users\ACER 2022\Desktop\nlp final task\data\r1_reader_password.txt")
    if windows_default.is_file():
        return windows_default
    return Path.home() / ".config" / "medquery" / "r1_reader_password.txt"


def build_runtime() -> dict[str, Any]:
    """Initialize all local resources once; fail at startup if any are missing."""
    config = R1DockerConfig(
        password_file=_password_file(),
        container_name=os.environ.get("MEDQUERY_R1_CONTAINER", "mq-study"),
        database=os.environ.get("MEDQUERY_R1_DATABASE", "medical_rag_v2_pharma_staging"),
        username=os.environ.get("MEDQUERY_R1_USERNAME", "medquery_rag_reader"),
        docker_executable=os.environ.get("MEDQUERY_DOCKER", "docker"),
        timeout_seconds=int(os.environ.get("MEDQUERY_R1_TIMEOUT", "300")),
    )
    adapter = R1DockerAdapter(config)
    health = adapter.health_check()
    if health.get("database") != config.database:
        raise RuntimeError("R1 database identity check failed")
    if health.get("user") != config.username:
        raise RuntimeError("R1 read-only role check failed")

    corpus = adapter.load_research_corpus()
    if not corpus:
        raise RuntimeError("R1 research view returned no corpus rows")
    metadata = {str(row["chunk_id"]): row for row in corpus if row.get("chunk_id") is not None}

    encoder = LocalE5Encoder(
        get_model_spec(DEFAULT_MODEL),
        local_files_only=True,
        device=os.environ.get("MEDQUERY_E5_DEVICE", "auto"),
    )
    dense = DenseRetriever(adapter, encoder=encoder, metadata_by_chunk_id=metadata)
    pipeline = RetrievalPipeline(
        adapter,
        corpus=corpus,
        dense_retriever=dense,
        allow_research_only=True,
    )

    # Qwen runs on the authorized Kubeflow GPU worker; R1/E5 stay local.
    generator = RemoteQwenGenerator.from_environment()
    generator.health_check()

    service = RAGService(
        pipeline,
        authorization_adapter=adapter,
        generator=generator,
        verifier=verify_response,
        max_input=4096,
        max_new_tokens=512,
    )
    document_count = len({str(row.get("document_key")) for row in corpus if row.get("document_key")})
    return {"adapter": adapter, "health": health, "service": service, "corpus_rows": len(corpus), "document_count": document_count}


def _lang(value: Any, detected: Any) -> str:
    if value in {"en", "fr", "ar"}:
        return value
    if detected in {"en", "fr", "ar"}:
        return detected
    return "en"


def _api_answer(payload: dict[str, Any]) -> dict[str, Any]:
    if _runtime is None:
        raise RuntimeError("RAG runtime is not initialized")
    question = payload.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string")
    question = question.strip()
    if len(question) > 1000:
        raise ValueError("question exceeds the 1000-character limit")

    started = time.perf_counter()
    processed = process_query(question)
    requested_language = _lang(payload.get("lang"), getattr(processed, "language", None))
    normalized = getattr(processed, "normalized", question)
    retrieval_query = normalized.strip() if isinstance(normalized, str) and normalized.strip() else question

    result = _runtime["service"].answer(
        original_question=question,
        retrieval_query=retrieval_query,
        processed_query=processed,
        requested_language=requested_language,
        top_k=5,
        candidate_k=20,
    )
    latency_ms = round((time.perf_counter() - started) * 1000)

    sidecar = result.get("citations") or []
    used_ids = set(result.get("response", {}).get("citations") or [])
    visible = [item for item in sidecar if item.get("citation_id") in used_ids]
    number_by_id = {item.get("citation_id"): index for index, item in enumerate(visible, start=1)}

    citations = []
    for index, item in enumerate(visible, start=1):
        citations.append({
            "n": index,
            "citation_id": item.get("citation_id"),
            "document_key": item.get("document_key"),
            "title": item.get("title") or "Untitled source",
            "edition": item.get("edition") or "Edition not recorded",
            "publisher": item.get("issuer") or "Issuer not recorded",
            "language": item.get("language") or requested_language,
            "section": item.get("section") or "Section not recorded",
            "page": item.get("page"),
            # R1 does not supply the web mock's document_id/highlight anchor.
            # Do not manufacture a link to an unrelated demo document.
            "document_id": None,
            "highlight": None,
        })

    answer_text = result.get("answer", ABSTAIN)
    is_abstention = not isinstance(answer_text, str) or not answer_text.strip() or answer_text == ABSTAIN
    if is_abstention:
        return {
            "status": "no_context",
            "reason": "insufficient_evidence" if not result.get("evidence") else "verification_abstained",
            "cards": [],
            "citations": [],
            "latency_ms": latency_ms,
        }

    def replace_label(match: re.Match[str]) -> str:
        number = number_by_id.get(match.group(1))
        return f"[{number}]" if number is not None else match.group(0)

    display_text = re.sub(r"\[(C[1-9][0-9]*)\]", replace_label, answer_text)
    cards = [{"text": display_text}]
    caveats = result.get("caveats") or []
    if caveats:
        cards.append({"text": "Caveat: " + " ".join(str(item) for item in caveats)})
    return {"status": "ok", "reason": None, "cards": cards, "citations": citations, "latency_ms": latency_ms}


class Handler(BaseHTTPRequestHandler):
    server_version = "MedQueryRAG/1.0"

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        token = os.environ.get("RAG_API_TOKEN", "")
        if not token:
            return True
        supplied = self.headers.get("Authorization", "")
        return hmac.compare_digest(supplied, "Bearer " + token)

    def do_GET(self) -> None:
        if self.path != "/healthz":
            self._send(404, {"ok": False, "error": "NOT_FOUND"})
            return
        if not self._authorized():
            self._send(401, {"ok": False, "error": "UNAUTHORIZED"})
            return
        health = _runtime["health"] if _runtime else {}
        self._send(200, {
            "ok": bool(_runtime),
            "database": health.get("database"),
            "research_rows": _runtime.get("corpus_rows", 0) if _runtime else 0,
            "documents": _runtime.get("document_count", 0) if _runtime else 0,
            "citation_rows": health.get("citation_rows"),
        })

    def do_POST(self) -> None:
        if self.path != "/answer":
            self._send(404, {"status": "error", "error": {"code": "NOT_FOUND"}})
            return
        if not self._authorized():
            self._send(401, {"status": "error", "error": {"code": "UNAUTHORIZED"}})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > _MAX_BODY:
                self._send(413, {"status": "error", "error": {"code": "BODY_TOO_LARGE"}})
                return
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("request body must be a JSON object")
            # One Qwen generation at a time; do not concurrently use a single GPU model.
            with _model_lock:
                response = _api_answer(payload)
            self._send(200, response)
        except ValueError as exc:
            self._send(400, {"status": "error", "error": {"code": "BAD_REQUEST", "message": str(exc)}})
        except Exception as exc:
            # Never log question text, evidence, credentials or full exception contents.
            print("RAG request failed:", type(exc).__name__, file=sys.stderr, flush=True)
            self._send(503, {"status": "error", "error": {"code": "RAG_UNAVAILABLE", "message": "RAG service could not complete the request."}})

    def log_message(self, fmt: str, *args: Any) -> None:
        # Avoid logging clinical questions or query parameters.
        print("RAG HTTP:", self.command, self.path, self.log_date_time_string(), file=sys.stderr, flush=True)


def main() -> None:
    global _runtime
    print("Initializing R1 + E5 + base Qwen + verifier...")
    _runtime = build_runtime()
    host = os.environ.get("RAG_BIND_HOST", "127.0.0.1")
    port = int(os.environ.get("RAG_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    print(f"MedQuery RAG API ready at http://{host}:{port}")
    print("Research-only mode; no clinical-use claim.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        adapter = _runtime.get("adapter") if _runtime else None
        if adapter is not None:
            adapter.close()


if __name__ == "__main__":
    main()
