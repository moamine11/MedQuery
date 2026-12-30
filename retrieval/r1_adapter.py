"""
MedQuery R1 read-only adapter.

This adapter uses Docker's local exec transport rather than publishing PostgreSQL
ports. It authenticates as the restricted medquery_rag_reader role and queries
only the rag_access views created for the RAG application.

It intentionally never reads corpus.assets, corpus.chunks, corpus.observations,
or temporary records directly.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


_ALLOWED_LANGUAGES = {"ar", "fr", "en"}
_VECTOR_DIMENSIONS = 384


@dataclass(frozen=True)
class R1DockerConfig:
    password_file: Path
    container_name: str = "mq-study"
    database: str = "medical_rag_v2_pharma_staging"
    username: str = "medquery_rag_reader"
    docker_executable: str = "docker"
    timeout_seconds: int = 300

    def __post_init__(self) -> None:
        object.__setattr__(self, "password_file", Path(self.password_file))
        if self.timeout_seconds < 1:
            raise ValueError("timeout_seconds must be positive")
        for value, label in (
            (self.container_name, "container_name"),
            (self.database, "database"),
            (self.username, "username"),
            (self.docker_executable, "docker_executable"),
        ):
            if not value or not value.strip():
                raise ValueError(f"{label} must not be empty")


class R1DockerAdapter:
    """
    Read-only access to the private R1 research and citation views.

    Host-side Python invokes psql inside mq-study. PostgreSQL remains without a
    published host port and the database role can SELECT only from rag_access.
    """

    is_r1_adapter = True

    def __init__(self, config: R1DockerConfig) -> None:
        self.config = config
        if not config.password_file.is_file():
            raise FileNotFoundError(
                f"R1 reader password file not found: {config.password_file}"
            )
        self._password = config.password_file.read_text(encoding="ascii").strip()
        if len(self._password) < 32:
            raise ValueError("R1 reader password file is empty or unexpectedly short")

    def _run_psql(self, sql: str) -> str:
        command = [
            self.config.docker_executable,
            "exec",
            "-i",
            "-e",
            f"PGPASSWORD={self._password}",
            self.config.container_name,
            "psql",
            "-X",
            "-A",
            "-t",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
            "-h",
            "127.0.0.1",
            "-p",
            "5432",
            "-U",
            self.config.username,
            "-d",
            self.config.database,
            "-c",
            sql,
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="strict",
                timeout=self.config.timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                "Docker CLI was not found. Install/start Docker Desktop and ensure "
                "'docker' is on PATH."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(
                f"R1 database query exceeded {self.config.timeout_seconds} seconds"
            ) from exc

        if completed.returncode != 0:
            # Do not include the command, environment, or password in the error.
            detail = (completed.stderr or "No PostgreSQL error detail returned.").strip()
            raise RuntimeError(f"R1 read-only query failed: {detail[-2000:]}")

        return completed.stdout.strip()

    @staticmethod
    def _decode_json_output(output: str) -> Any:
        if not output:
            return []
        try:
            return json.loads(output)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                "PostgreSQL returned output that was not valid JSON. "
                "Check the psql client and database response."
            ) from exc

    @staticmethod
    def _sql_literal(value: str) -> str:
        """Quote a SQL string literal. Values are still length/format checked."""
        return "'" + value.replace("'", "''") + "'"

    def health_check(self) -> dict[str, Any]:
        """Return non-sensitive connection and row-count diagnostics only."""
        sql = """
        SELECT json_build_object(
            'database', current_database(),
            'user', current_user,
            'research_rows', (SELECT count(*) FROM rag_access.research_core),
            'citation_rows', (SELECT count(*) FROM rag_access.citations_core)
        )::text;
        """
        result = self._decode_json_output(self._run_psql(sql))
        if not isinstance(result, dict):
            raise RuntimeError("Unexpected R1 health-check response")
        if result.get("user") != self.config.username:
            raise PermissionError(
                "R1 connection did not use the configured read-only database role"
            )
        return result

    @staticmethod
    def _normalize_research_row(row: Mapping[str, Any]) -> dict[str, Any]:
        """
        Map R1 view columns to the field names expected by MedQuery retrieval.

        R1's public research view does not expose jurisdiction, specialty,
        authority classifications, or document type. We deliberately do not
        infer those values from publisher names.
        """
        spans = row.get("spans")
        if not isinstance(spans, list):
            spans = []

        evidence_role = row.get("evidence_role")
        metadata = {
            "document_key": row.get("document_key"),
            "publisher": row.get("publisher"),
            "evidence_role": evidence_role,
            "currency": row.get("currency"),
        }

        return {
            "chunk_id": str(row["chunk_id"]),
            "sha": row.get("sha"),
            "digest": row.get("digest"),
            "language_tag": row.get("language_tag"),
            "document_language": row.get("language_tag"),
            "retrieval_text": row.get("retrieval_text") or "",
            "title": row.get("title"),
            "title_as_published": row.get("title"),
            "issuer_name": row.get("publisher"),
            "publisher": row.get("publisher"),
            "evidence_role": evidence_role,
            "currency": row.get("currency"),
            "currency_status": row.get("currency"),
            "document_key": row.get("document_key"),
            "temporary": bool(row.get("temporary", False)),
            "spans": spans,
            "source_metadata": metadata,
            # R1's research view does not expose these fields. Keep them absent.
            "jurisdiction_codes": [],
            "specialties": [],
        }

    def load_research_corpus(self) -> list[dict[str, Any]]:
        """
        Load canonical, non-temporary research passages for the local BM25 index.

        Embeddings are intentionally not loaded into Python; dense search runs
        against the precomputed 384-dimensional vectors inside PostgreSQL.
        """
        sql = """
        SELECT COALESCE(json_agg(to_jsonb(q)), '[]'::json)::text
        FROM (
            SELECT
                id AS chunk_id,
                sha,
                digest,
                language AS language_tag,
                passage AS retrieval_text,
                document_key,
                title,
                publisher,
                evidence_role,
                currency,
                temporary,
                spans
            FROM rag_access.research_core
            ORDER BY id
        ) AS q;
        """
        rows = self._decode_json_output(self._run_psql(sql))
        if not isinstance(rows, list):
            raise RuntimeError("R1 corpus query did not return a JSON array")

        corpus: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                raise RuntimeError("R1 corpus query returned a malformed row")
            if row.get("temporary") is True:
                raise PermissionError(
                    "Temporary material appeared in the core-only R1 view; refusing to index it."
                )
            normalized = self._normalize_research_row(row)
            if not normalized["retrieval_text"].strip():
                continue
            corpus.append(normalized)

        return corpus

    @staticmethod
    def _vector_literal(vector: Sequence[float]) -> str:
        if len(vector) != _VECTOR_DIMENSIONS:
            raise ValueError(
                f"Expected a {_VECTOR_DIMENSIONS}-dimensional E5 query vector; "
                f"received {len(vector)} dimensions."
            )
        values: list[str] = []
        for value in vector:
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("Query vector contains NaN or infinite values")
            # repr(float) preserves enough precision for PostgreSQL's vector parser.
            values.append(repr(number))
        return "[" + ",".join(values) + "]"

    def dense_search(
        self,
        query_vector: Sequence[float],
        *,
        top_k: int = 10,
        candidate_pool: int | None = None,
        languages: Iterable[str] = (),
        exclude_educational: bool = True,
    ) -> list[dict[str, Any]]:
        """Exact cosine search over the precomputed R1 embeddings."""
        if top_k < 1:
            raise ValueError("top_k must be >= 1")
        limit = max(top_k, int(candidate_pool or top_k * 10))
        if limit > 5000:
            raise ValueError("candidate_pool is capped at 5000")

        vector_sql = self._vector_literal(query_vector)
        requested_languages = tuple(sorted({str(x).strip().lower() for x in languages if str(x).strip()}))
        invalid = set(requested_languages) - _ALLOWED_LANGUAGES
        if invalid:
            raise ValueError(f"Unsupported R1 language code(s): {sorted(invalid)}")
        language_clause = ""
        if requested_languages:
            values = ", ".join(self._sql_literal(x) for x in requested_languages)
            language_clause = f"AND language IN ({values})"

        educational_clause = (
            "AND evidence_role <> 'educational'" if exclude_educational else ""
        )

        sql = f"""
        SELECT COALESCE(json_agg(to_jsonb(q)), '[]'::json)::text
        FROM (
            SELECT
                id AS chunk_id,
                sha,
                digest,
                language AS language_tag,
                passage AS retrieval_text,
                document_key,
                title,
                publisher,
                evidence_role,
                currency,
                temporary,
                spans,
                1.0 - (embedding <=> '{vector_sql}'::vector) AS cosine_similarity
            FROM rag_access.research_core
            WHERE TRUE
              {language_clause}
              {educational_clause}
            ORDER BY embedding <=> '{vector_sql}'::vector, id
            LIMIT {limit}
        ) AS q;
        """
        rows = self._decode_json_output(self._run_psql(sql))
        if not isinstance(rows, list):
            raise RuntimeError("R1 dense search did not return a JSON array")

        output: list[dict[str, Any]] = []
        for rank, row in enumerate(rows, start=1):
            item = self._normalize_research_row(row)
            score = float(row.get("cosine_similarity", 0.0))
            item.update(
                {
                    "cosine_similarity": score,
                    "dense_score": score,
                    "score": score,
                    "retrieval_method": "dense",
                    "rank": rank,
                }
            )
            output.append(item)
        return output[:limit]

    def citations_for_digests(
        self,
        digests: Iterable[str],
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Fetch all accepted source spans for canonical digest values.

        The citations view includes research and alias origins. Temporary sources
        are excluded by rag_access.citations_core.
        """
        clean: list[str] = []
        for digest in digests:
            value = str(digest).strip()
            if not value:
                continue
            if len(value) > 256 or not re.fullmatch(r"[A-Za-z0-9:_-]+", value):
                raise ValueError("Unexpected digest identifier format")
            clean.append(value)

        clean = sorted(set(clean))
        if not clean:
            return {}

        values = ", ".join(self._sql_literal(x) for x in clean)
        sql = f"""
        SELECT COALESCE(json_agg(to_jsonb(q)), '[]'::json)::text
        FROM (
            SELECT digest, id, sha, title, evidence_role, temporary, span
            FROM rag_access.citations_core
            WHERE digest IN ({values})
            ORDER BY digest, id, span->>'span_no'
        ) AS q;
        """
        rows = self._decode_json_output(self._run_psql(sql))
        if not isinstance(rows, list):
            raise RuntimeError("R1 citation query did not return a JSON array")

        grouped: dict[str, list[dict[str, Any]]] = {digest: [] for digest in clean}
        for row in rows:
            digest = str(row.get("digest", ""))
            if digest not in grouped:
                continue
            if row.get("temporary") is True:
                raise PermissionError(
                    "Temporary citation appeared in the core-only R1 view."
                )
            grouped[digest].append(
                {
                    "citation_id": row.get("id"),
                    "chunk_id": row.get("id"),
                    "sha": row.get("sha"),
                    "title": row.get("title"),
                    "evidence_role": row.get("evidence_role"),
                    "span": row.get("span"),
                }
            )
        return grouped

    def close(self) -> None:
        """No persistent host connection is held; included for context-manager use."""
        self._password = ""

    def __enter__(self) -> "R1DockerAdapter":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
