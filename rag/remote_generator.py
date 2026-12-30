"""HTTP proxy from the local RAG service to Amine's authorized GPU worker."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import asdict
from typing import Any, Mapping

from ingestion.academic_policy import ProcessingDecision


class RemoteQwenGenerator:
    """Implements the LocalGenerator.generate contract over authenticated HTTPS."""

    def __init__(self, base_url: str, token: str, *, timeout: int = 260) -> None:
        base_url = base_url.strip().rstrip("/")
        if not base_url.startswith("https://"):
            raise ValueError("MEDQUERY_QWEN_URL must be an approved HTTPS endpoint")
        if len(token) < 32:
            raise ValueError("MEDQUERY_QWEN_TOKEN must contain at least 32 characters")
        if type(timeout) is not int or timeout < 1:
            raise ValueError("timeout must be a positive integer")
        self.base_url = base_url
        self.token = token
        self.timeout = timeout
        self.variant = "remote-base"

    @classmethod
    def from_environment(cls) -> "RemoteQwenGenerator":
        url = os.environ.get("MEDQUERY_QWEN_URL", "")
        token = os.environ.get("MEDQUERY_QWEN_TOKEN", "")
        timeout = int(os.environ.get("MEDQUERY_QWEN_TIMEOUT", "260"))
        return cls(url, token, timeout=timeout)

    def _request(self, path: str, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            method="GET" if data is None else "POST",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/json",
                **({"Content-Type": "application/json; charset=utf-8"} if data is not None else {}),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # Do not include server response bodies, which could contain sensitive data.
            raise RuntimeError(f"GPU Qwen worker returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise RuntimeError("GPU Qwen worker is unreachable or timed out") from None
        if not isinstance(result, dict):
            raise RuntimeError("GPU Qwen worker returned a non-object response")
        return result

    def health_check(self) -> dict[str, Any]:
        result = self._request("/healthz")
        if result.get("ok") is not True:
            raise RuntimeError("GPU Qwen worker did not report ready")
        return result

    def generate(
        self,
        question: str,
        language: str,
        passages: list[dict[str, Any]],
        *,
        decisions: Mapping[str, ProcessingDecision],
        max_input: int = 4096,
        max_new_tokens: int = 512,
    ) -> dict[str, Any]:
        if not isinstance(decisions, Mapping):
            raise TypeError("decisions must be a mapping")
        serialized: dict[str, dict[str, Any]] = {}
        for chunk_id, decision in decisions.items():
            if not isinstance(decision, ProcessingDecision):
                raise TypeError("only canonical ProcessingDecision objects may be sent to Qwen")
            serialized[str(chunk_id)] = asdict(decision)

        result = self._request("/generate", {
            "question": question,
            "language": language,
            "passages": passages,
            "decisions": serialized,
            "max_input": max_input,
            "max_new_tokens": max_new_tokens,
        })
        if result.get("status") != "ok":
            raise RuntimeError("GPU Qwen worker rejected the generation request")
        generation = result.get("generation")
        if not isinstance(generation, dict):
            raise RuntimeError("GPU Qwen worker returned an invalid generation object")
        if not isinstance(generation.get("response"), dict):
            raise RuntimeError("GPU Qwen worker response is malformed")
        if not isinstance(generation.get("evidence"), list):
            raise RuntimeError("GPU Qwen worker evidence is malformed")
        if not isinstance(generation.get("metrics"), dict):
            raise RuntimeError("GPU Qwen worker metrics are malformed")
        return generation
