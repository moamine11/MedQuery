"""Authenticated, GPU-only HTTP wrapper around the synchronous LocalGenerator.

Run in the authorized Kubeflow GPU allocation. It loads the pinned base model
once and accepts already-selected/authorized passages; it does not access R1.
Place behind the approved HTTPS ingress/service. Never expose this HTTP server
on a public network without that TLS/authentication boundary.
"""
from __future__ import annotations

import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

os.environ.update(
    HF_HUB_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    USE_HUB_KERNELS="0",
    DISABLE_KERNEL_MAPPING="1",
)

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT, ROOT / "experiments" / "llm", ROOT / "experiments" / "adaptation"):
    value = str(candidate)
    if value not in sys.path:
        sys.path.insert(0, value)

from ingestion.academic_policy import ProcessingDecision
from experiments.adaptation.generator import LocalGenerator

_MAX_BODY = 8 * 1024 * 1024
_TOKEN = os.environ.get("QWEN_WORKER_TOKEN", "")
_generator: LocalGenerator | None = None
_model_lock = threading.Lock()


def _decision(payload: Any) -> ProcessingDecision:
    if not isinstance(payload, dict):
        raise ValueError("malformed authorization decision")
    allowed = {
        "authorized", "blockers", "advisories", "authorization_basis",
        "authorization_state", "reconciliation",
    }
    if set(payload) - allowed:
        raise ValueError("unknown authorization decision fields")
    if type(payload.get("authorized")) is not bool:
        raise ValueError("authorization decision is missing its boolean state")
    blockers = payload.get("blockers", [])
    advisories = payload.get("advisories", [])
    reconciliation = payload.get("reconciliation", [])
    if not isinstance(blockers, list) or not all(isinstance(x, str) for x in blockers):
        raise ValueError("malformed authorization blockers")
    if not isinstance(advisories, list) or not all(isinstance(x, str) for x in advisories):
        raise ValueError("malformed authorization advisories")
    if not isinstance(reconciliation, list) or not all(isinstance(x, dict) for x in reconciliation):
        raise ValueError("malformed authorization reconciliation")
    basis = payload.get("authorization_basis")
    state = payload.get("authorization_state", "absent")
    if basis is not None and not isinstance(basis, str):
        raise ValueError("malformed authorization basis")
    if not isinstance(state, str):
        raise ValueError("malformed authorization state")
    return ProcessingDecision(
        authorized=payload["authorized"],
        blockers=tuple(blockers),
        advisories=tuple(advisories),
        authorization_basis=basis,
        authorization_state=state,
        reconciliation=tuple(reconciliation),
    )


def _decisions(payload: Any) -> dict[str, ProcessingDecision]:
    if not isinstance(payload, dict):
        raise ValueError("decisions must be an object")
    return {str(key): _decision(value) for key, value in payload.items()}


def build_generator() -> LocalGenerator:
    global _TOKEN
    if len(_TOKEN) < 32:
        raise RuntimeError("QWEN_WORKER_TOKEN must be configured with at least 32 characters")
    # The model directory and environment are taken from Amine's authorized mount.
    model_dir = os.environ.get("MEDQUERY_MODEL")
    if model_dir:
        return LocalGenerator(model_dir=Path(model_dir).expanduser())
    return LocalGenerator()


class Handler(BaseHTTPRequestHandler):
    server_version = "MedQueryQwenWorker/1.0"

    def _send(self, status: int, value: dict[str, Any]) -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        supplied = self.headers.get("Authorization", "")
        return hmac.compare_digest(supplied, "Bearer " + _TOKEN)

    def do_GET(self) -> None:
        if self.path != "/healthz":
            self._send(404, {"ok": False, "error": "NOT_FOUND"})
            return
        if not self._authorized():
            self._send(401, {"ok": False, "error": "UNAUTHORIZED"})
            return
        self._send(200, {"ok": _generator is not None, "variant": "base"})

    def do_POST(self) -> None:
        if self.path != "/generate":
            self._send(404, {"status": "error", "error": "NOT_FOUND"})
            return
        if not self._authorized():
            self._send(401, {"status": "error", "error": "UNAUTHORIZED"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > _MAX_BODY:
                self._send(413, {"status": "error", "error": "BODY_TOO_LARGE"})
                return
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("request must be an object")
            question = payload.get("question")
            language = payload.get("language")
            passages = payload.get("passages")
            if not isinstance(question, str) or not question.strip():
                raise ValueError("question must be non-empty")
            if language not in {"en", "fr", "ar"}:
                raise ValueError("language must be en, fr or ar")
            if not isinstance(passages, list):
                raise ValueError("passages must be a list")
            decisions = _decisions(payload.get("decisions"))
            max_input = payload.get("max_input", 4096)
            max_new_tokens = payload.get("max_new_tokens", 512)
            if type(max_input) is not int or type(max_new_tokens) is not int:
                raise ValueError("token budgets must be integers")
            with _model_lock:
                generation = _generator.generate(
                    question,
                    language,
                    passages,
                    decisions=decisions,
                    max_input=max_input,
                    max_new_tokens=max_new_tokens,
                )
            self._send(200, {"status": "ok", "generation": generation})
        except ValueError as exc:
            self._send(400, {"status": "error", "error": str(exc)})
        except Exception as exc:
            # Keep question, evidence and full exception contents out of logs.
            print("Qwen worker failed:", type(exc).__name__, file=sys.stderr, flush=True)
            self._send(503, {"status": "error", "error": "GENERATION_UNAVAILABLE"})

    def log_message(self, fmt: str, *args: Any) -> None:
        print("Qwen worker HTTP:", self.command, self.path, self.log_date_time_string(), file=sys.stderr, flush=True)


def main() -> None:
    global _generator
    host = os.environ.get("QWEN_WORKER_BIND_HOST", "127.0.0.1")
    port = int(os.environ.get("QWEN_WORKER_PORT", "8767"))
    print("Loading pinned base Qwen on the authorized GPU worker...", flush=True)
    _generator = build_generator()
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    print(f"Qwen worker ready on {host}:{port}; variant=base", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
