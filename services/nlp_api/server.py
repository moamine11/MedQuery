"""Local MedQuery NLP orchestration HTTP service (Python stdlib + psycopg).

Wires together:
  1. query_processing v0.5.0 (language, normalization, negation, follow-up, safe variants)
  2. retrieval.r1 (R1 serving.research_fast BM25 + DZ jurisdiction boost)
  3. Optional remote LLM_WORKER_URL (Qwen3.5-9B LocalGenerator) or honest extractive fallback
  4. verification.verify_response (deterministic citation & safety checks)
  5. Live R1 document library & page reader (serving.documents_fast + corpus.pages)

Run locally:
  MEDQUERY_DB_DSN="host=127.0.0.1 port=5435 dbname=medical_rag_v2_pharma_staging user=medquery_reader password=..." \
  python3 -m services.nlp_api.server
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import psycopg

from query_processing import get_retrieval_query_variants, process_query
from retrieval.r1 import (
    PINNED_E5_MODEL,
    PINNED_E5_REVISION,
    R1DenseRetriever,
    R1HybridRetriever,
    R1QueryEncoder,
    build_verification_evidence,
    convert_c_labels_to_dalil,
    extract_year,
    infer_country,
    load_r1_research_corpus,
    map_dalil_categories,
    normalize_publisher,
)
from verification.verify import verify_response

API_VERSION = "1.0"
BOOT = time.time()
DIAGNOSTIC_RE = re.compile(
    r"(diagnose my|what disease|what condition|does my patient have|quelle maladie|mon patient a|"
    r"diagnostic de mon|ما المرض|شخص حالة|تشخيص حالة)",
    re.IGNORECASE,
)
SEMANTIC_REFUSAL_RE = re.compile(
    r"(provided evidence passages do not contain|passages do not contain|passages do not provide|"
    r"do not contain enough information|does not contain information|not enough evidence in the provided|"
    r"les passages fournis ne contiennent pas|ne contiennent pas d['’]informations|"
    r"aucune information .* dans les passages|لا تحتوي المقاطع|لا تتضمن المقاطع|لا تحتوي النصوص|"
    r"لا تتضمن النصوص|لا توجد معلومات كافية)",
    re.IGNORECASE,
)


def _env_dsn() -> str:
    dsn = os.environ.get("MEDQUERY_DB_DSN", "").strip()
    if dsn:
        return dsn
    pw_file = os.environ.get("MEDQUERY_DB_PASSWORD_FILE", "").strip()
    pw = os.environ.get("MEDQUERY_DB_PASSWORD", "").strip()
    if not pw and pw_file and os.path.isfile(pw_file):
        with open(pw_file, encoding="utf-8") as fh:
            pw = fh.read().strip()
    host = os.environ.get("MEDQUERY_DB_HOST", "127.0.0.1")
    port = os.environ.get("MEDQUERY_DB_PORT", "5435")
    dbname = os.environ.get("MEDQUERY_DB_NAME", "medical_rag_v2_pharma_staging")
    user = os.environ.get("MEDQUERY_DB_USER", "medquery_reader")
    return f"host={host} port={port} dbname={dbname} user={user} password={pw}"


def _doc_row_to_dalil(row: dict[str, Any]) -> dict[str, Any]:
    pub = row.get("publisher_norm") or normalize_publisher(row.get("publisher"))
    country = infer_country(pub)
    cats = map_dalil_categories(row.get("source_type"), pub)
    year = extract_year(row.get("published_on"), row.get("edition_label"), row.get("title"))
    langs = row.get("research_languages") or []
    lang = langs[0] if langs else "fr"
    role = row.get("evidence_role") or "supporting"
    status = "superseded" if role == "historical" else "current"
    page_count = int(row.get("page_count") or 0)
    return {
        "id": row["sha"],
        "title": row.get("title") or row.get("document_key") or "Untitled document",
        "short": (row.get("title") or "")[:48],
        "publisher": pub,
        "country": country,
        "language": lang,
        "year": year or 0,
        "edition": row.get("edition_label") or (f"Edition {year}" if year else "Unverified edition"),
        "categories": cats,
        "specialty": (row.get("specialty") or "general").lower(),
        "status": status,
        "evidence_role": role,
        "temporary": bool(row.get("temporary", False)),
        "superseded_by": None,
        "superseded_by_title": None,
        "page_count": page_count,
        "research_chunk_count": int(row.get("research_chunk_count") or 0),
        "asset": {"available": page_count > 0, "kind": "read-only"},
        "provenance": {
            "source": f"MedQuery R1 frozen corpus ({'temporary' if row.get('temporary') else 'core'})",
            "indexed_at": "2026-12-12T00:00:00Z",
            "index_ref": f"r1/{row['sha'][:12]}",
            "pages_indexed": f"1–{page_count}" if page_count else "0",
        },
    }


def _env_openrouter_key() -> str | None:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if key:
        return key
    key_file = os.environ.get("OPENROUTER_API_KEY_FILE", "").strip()
    if key_file and os.path.isfile(key_file):
        with open(key_file, encoding="utf-8") as fh:
            return fh.read().strip() or None
    return None


def _grounded_prompt(question: str, lang: str, evidence: list[dict[str, Any]]) -> str:
    lang_names = {"fr": "French", "ar": "Arabic", "en": "English"}
    lang_name = lang_names.get(lang, "French")
    labels = " or ".join(f"[{p['citation_id']}]" for p in evidence)
    blocks = "\n\n".join(f"[{p['citation_id']}]\n{p['text']}" for p in evidence)
    return (
        f"Answer the medical question in {lang_name} using ONLY the numbered evidence passages below. "
        f"Cite every factual claim with its supporting passage label ({labels}). "
        f"Preserve all numbers, dosages, units, patient groups, and contraindications exactly. "
        f"Do not diagnose patients or add facts not present in the passages. "
        f"If the passages do not contain enough evidence to answer the question, reply with exactly: ABSTAIN\n"
        f"Question: {question}\n\n{blocks}"
    )


class NLPServiceState:
    def __init__(
        self,
        dsn: str,
        llm_worker_url: str | None = None,
        openrouter_key: str | None = None,
        openrouter_model: str = "qwen/qwen3.5-9b",
        include_educational: bool = False,
    ) -> None:
        self.dsn = dsn
        self.llm_worker_url = (llm_worker_url or "").strip().rstrip("/") or None
        self.openrouter_key = (openrouter_key or "").strip() or None
        self.openrouter_model = openrouter_model.strip() or "qwen/qwen3.5-9b"
        self.include_educational = include_educational
        self.documents: list[dict[str, Any]] = []
        self.documents_by_id: dict[str, dict[str, Any]] = {}
        self.retriever: R1HybridRetriever | None = None
        self.passage_count = 0
        self.dense_enabled = False
        self.load()

    def connect(self):
        return psycopg.connect(self.dsn)

    def load(self) -> None:
        t0 = time.perf_counter()
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM serving.documents_fast ORDER BY research_chunk_count DESC, title ASC")
                cols = [d.name for d in cur.description]
                self.documents = [_doc_row_to_dalil(dict(zip(cols, r))) for r in cur.fetchall()]
                self.documents_by_id = {d["id"]: d for d in self.documents}

            passages = load_r1_research_corpus(
                conn,
                allow_research_only=True,
                include_educational=self.include_educational,
                include_temporary=True,
            )
        self.passage_count = len(passages)
        passages_by_id = {str(p["chunk_id"]): p for p in passages}

        dense_retriever: R1DenseRetriever | None = None
        if os.environ.get("MEDQUERY_DISABLE_DENSE", "0") != "1":
            try:
                encoder = R1QueryEncoder(local_files_only=True)
                dense_retriever = R1DenseRetriever(
                    self.connect,
                    encoder,
                    passages_by_id,
                    include_educational=self.include_educational,
                    include_temporary=True,
                )
                self.dense_enabled = True
            except Exception as exc:
                print(f"[nlp-api] Dense E5-small unavailable ({exc}); falling back to BM25-only", flush=True)

        self.retriever = R1HybridRetriever(passages, dense_retriever=dense_retriever)
        dt = time.perf_counter() - t0
        mode_label = (
            self.llm_worker_url
            if self.llm_worker_url
            else (f"openrouter:{self.openrouter_model}" if self.openrouter_key else "extractive_no_gpu")
        )
        print(
            f"[nlp-api] Loaded R1 serving layer in {dt:.2f}s: "
            f"{len(self.documents)} documents, {self.passage_count} searchable passages "
            f"(retrieval={self.retriever.mode}, include_educational={self.include_educational}, llm={mode_label})",
            flush=True,
        )

    def status(self) -> dict[str, Any]:
        if self.llm_worker_url:
            gen_mode, endpoint = "qwen_worker", self.llm_worker_url
        elif self.openrouter_key:
            gen_mode, endpoint = "openrouter", f"openrouter ({self.openrouter_model})"
        else:
            gen_mode, endpoint = "extractive_no_gpu", "local R1 hybrid + verify_response (no GPU worker attached)"
        return {
            "api_version": API_VERSION,
            "service": "medquery-nlp-api",
            "mode": "live",
            "nlp": {
                "state": "ok",
                "generation_mode": gen_mode,
                "retrieval_mode": self.retriever.mode if self.retriever else "unavailable",
                "embedding_model": f"{PINNED_E5_MODEL}@{PINNED_E5_REVISION[:8]}" if self.dense_enabled else None,
                "model": self.openrouter_model if self.openrouter_key and not self.llm_worker_url else "Qwen/Qwen3.5-9B",
                "endpoint": endpoint,
            },
            "index": {
                "state": "ready" if self.retriever is not None else "unavailable",
                "documents": len(self.documents),
                "passages": self.passage_count,
                "version": "medquery-r1/serving_fast",
                "last_indexed": "2026-12-12T00:42:38Z",
            },
            "uptime_s": int(time.time() - BOOT),
        }

    def search_documents(self, qs: dict[str, list[str]]) -> dict[str, Any]:
        q = (qs.get("q", [""])[0] or "").strip().lower()
        terms = [t for t in re.split(r"\s+", q) if t]
        keys = ["category", "specialty", "language", "country", "year", "status"]
        filters = {
            k: [v for v in (qs.get(k, [""])[0] or "").split(",") if v]
            for k in keys
        }
        limit = min(200, max(1, int((qs.get("limit", ["60"])[0] or "60"))))

        def values_for(d: dict[str, Any], k: str) -> list[str]:
            if k == "category":
                return list(d["categories"])
            if k == "year":
                return [str(d["year"])] if d.get("year") else []
            val = d.get(k)
            return [str(val)] if val else []

        def matches(d: dict[str, Any], skip: str | None = None) -> bool:
            if terms:
                hay = " ".join([
                    d["title"], d["publisher"], d["specialty"], d["edition"],
                    " ".join(d["categories"]), d["country"], d["language"],
                ]).lower()
                if not all(t in hay for t in terms):
                    return False
            for k in keys:
                if k == skip or not filters[k]:
                    continue
                if not any(v in filters[k] for v in values_for(d, k)):
                    return False
            return True

        matched = [d for d in self.documents if matches(d)]
        facets: dict[str, list[dict[str, Any]]] = {}
        for k in keys:
            counts: dict[str, int] = {}
            for d in self.documents:
                if matches(d, skip=k):
                    for v in values_for(d, k):
                        counts[v] = counts.get(v, 0) + 1
            items = [{"value": v, "count": n} for v, n in counts.items()]
            items.sort(key=lambda x: (-int(x["value"]) if k == "year" and x["value"].isdigit() else x["value"]))
            facets[k] = items

        return {
            "api_version": API_VERSION,
            "total": len(matched),
            "documents": matched[:limit],
            "facets": facets,
        }

    def _build_page_blocks(
        self,
        src_text: str | None,
        page_chunks: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        if page_chunks:
            for ch in page_chunks:
                if ch["section"]:
                    blocks.append({"t": "h3", "text": ch["section"]})
                blocks.append({"t": "p", "a": ch["anchor"], "text": ch["text"]})
        else:
            paras = [p.strip() for p in re.split(r"\n{2,}", src_text or "") if p.strip()]
            for para in paras[:30]:
                blocks.append({"t": "p", "text": para[:2000]})
        if not blocks:
            blocks.append({"t": "note", "text": "(Page text unavailable in R1 extraction)"})
        return blocks

    def _fetch_chunks_by_page(self, cur, doc_id: str, page_nos: list[int] | None = None) -> tuple[dict[int, list[dict[str, Any]]], list[dict[str, Any]]]:
        cur.execute(
            """
            SELECT chunk_id, retrieval_text, section_label, heading, spans
            FROM serving.research_fast
            WHERE asset_sha256 = %s
            ORDER BY ordinal NULLS LAST, chunk_id
            """,
            (doc_id,),
        )
        chunks_by_page: dict[int, list[dict[str, Any]]] = {}
        sections: list[dict[str, Any]] = []
        seen_sections: set[tuple[str, int]] = set()
        want_set = set(page_nos) if page_nos is not None else None
        for cid, rtext, slabel, heading, spans in cur.fetchall():
            sp_list = spans if isinstance(spans, list) else []
            pno = int(sp_list[0]["physical_page"]) if sp_list and sp_list[0].get("physical_page") else 1
            if want_set is None or pno in want_set:
                chunks_by_page.setdefault(pno, []).append({
                    "anchor": f"c-{str(cid)[:16]}",
                    "text": rtext or "",
                    "section": slabel or heading,
                })
            sec_title = heading or slabel
            if sec_title and (sec_title, pno) not in seen_sections and len(sections) < 80:
                seen_sections.add((sec_title, pno))
                sections.append({"id": slabel or str(len(sections) + 1), "title": sec_title[:90], "page": pno})
        return chunks_by_page, sections

    def get_document(self, doc_id: str, target_page: int | None = None, window: int = 12) -> dict[str, Any] | None:
        doc = self.documents_by_id.get(doc_id)
        if not doc:
            return None

        pages: list[dict[str, Any]] = []
        page_numbers: list[int] = []

        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT page_no FROM corpus.pages WHERE sha = %s ORDER BY page_no ASC",
                    (doc_id,),
                )
                page_numbers = [int(r[0]) for r in cur.fetchall()]
                if page_numbers:
                    if target_page and target_page in page_numbers:
                        pos = page_numbers.index(target_page)
                        start = max(0, pos - window // 2)
                        selected = page_numbers[start : start + window]
                    else:
                        selected = page_numbers[:window]
                else:
                    selected = []

                chunks_by_page, sections = self._fetch_chunks_by_page(cur, doc_id, page_nos=selected)

                if selected:
                    cur.execute(
                        """
                        SELECT page_no, payload->>'source_text'
                        FROM corpus.pages
                        WHERE sha = %s AND page_no = ANY(%s)
                        ORDER BY page_no ASC
                        """,
                        (doc_id, selected),
                    )
                    for pno, src_text in cur.fetchall():
                        blocks = self._build_page_blocks(src_text, chunks_by_page.get(int(pno), []))
                        pages.append({"n": int(pno), "blocks": blocks})

        return {
            "api_version": API_VERSION,
            "document": {
                **doc,
                "sections": sections,
                "page_numbers": page_numbers,
                "pages": pages,
            },
        }

    def get_document_page(self, doc_id: str, page_no: int) -> dict[str, Any] | None:
        if doc_id not in self.documents_by_id:
            return None
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT payload->>'source_text' FROM corpus.pages WHERE sha = %s AND page_no = %s",
                    (doc_id, page_no),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                chunks_by_page, _ = self._fetch_chunks_by_page(cur, doc_id, page_nos=[page_no])
                blocks = self._build_page_blocks(row[0], chunks_by_page.get(page_no, []))
        return {
            "api_version": API_VERSION,
            "page": {"n": int(page_no), "blocks": blocks},
        }

    def _call_llm_worker(self, question: str, lang: str, evidence: list[dict[str, Any]]) -> dict[str, Any]:
        req = urllib.request.Request(
            f"{self.llm_worker_url}/generate",
            data=json.dumps({"question": question, "language": lang, "evidence": evidence}).encode("utf-8"),
            headers={"content-type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _call_openrouter(self, question: str, lang: str, evidence: list[dict[str, Any]]) -> dict[str, Any]:
        assert self.openrouter_key
        prompt_text = _grounded_prompt(question, lang, evidence)
        payload = {
            "model": self.openrouter_model,
            "messages": [{"role": "user", "content": prompt_text}],
            "temperature": 0.0,
            "max_tokens": 512,
            "reasoning": {"effort": "none"},
        }
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "authorization": f"Bearer {self.openrouter_key}",
                "content-type": "application/json",
                "http-referer": "http://localhost:3108",
                "x-title": "MedQuery Dalil Local Dev",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        raw = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        # Strip any residual thinking block if provider ignores reasoning=none
        cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        if not cleaned or cleaned == "ABSTAIN" or cleaned.startswith("ABSTAIN") or SEMANTIC_REFUSAL_RE.search(cleaned):
            return {"answer": "ABSTAIN", "citations": [], "abstained": True}
        valid_ids = {e["citation_id"] for e in evidence}
        found = []
        for m in re.finditer(r"\[(C\d+)\]", cleaned):
            cid = m.group(1)
            if cid not in valid_ids:
                return {"answer": "ABSTAIN", "citations": [], "abstained": True}
            if cid not in found:
                found.append(cid)
        if not found:
            return {"answer": "ABSTAIN", "citations": [], "abstained": True}
        return {"answer": cleaned, "citations": found, "abstained": False}

    def answer(self, question: str, lang: str = "fr", history: list[dict[str, str]] | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        if DIAGNOSTIC_RE.search(question):
            return {
                "api_version": API_VERSION,
                "status": "no_context",
                "verdict": "abstain",
                "reason": "diagnostic_request",
                "cards": [],
                "citations": [],
                "caveats": [],
                "safety_flags": ["diagnostic_request"],
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        # 1. Query processing v0.5.0
        prev_turns = [m.get("text", "") for m in (history or []) if m.get("role") == "user" and m.get("text")]
        processed = process_query(question, history=prev_turns[-3:] if prev_turns else None)
        processed_dict = processed.to_dict()
        if processed_dict.get("clarification_needed"):
            return {
                "api_version": API_VERSION,
                "status": "no_context",
                "verdict": "abstain",
                "reason": "clarification_needed",
                "cards": [],
                "citations": [],
                "caveats": ["Ambiguous follow-up question: please specify the drug, condition, or patient group."],
                "safety_flags": ["ambiguous_patient_context"],
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        # 2. R1 Hybrid Retrieval (Dense E5-small + BM25 via RRF + DZ boost; Dense-first for AR)
        variants = get_retrieval_query_variants(processed)
        search_queries = variants.get("all") or [question]
        assert self.retriever is not None
        hits = self.retriever.search(
            search_queries,
            original_query=question,
            query_language=processed_dict.get("language"),
            top_k=6,
            candidate_k=40,
        )

        # Evidence-sufficiency gate:
        # - In hybrid E5+BM25 mode, accept passages meeting cosine floor (supports cross-language AR->FR/EN!)
        #   or strong lexical BM25 match.
        # - In BM25-only fallback, require BM25 floor + distinctive-term overlap.
        generic = {
            "what", "which", "when", "where", "how", "does", "for", "with", "from", "that", "this", "the", "and",
            "are", "after", "before", "initial", "first", "line", "treatment", "therapy", "management", "patient",
            "confirmed", "work", "guideline", "protocol", "dose", "dosage", "target", "recommendations",
            "quel", "quelle", "quels", "quelles", "est", "sont", "pour", "dans", "avec", "sans", "chez", "les",
            "des", "une", "prise", "charge", "initiale", "traitement", "protocole", "patient", "malade", "recommandations",
            "ما", "هو", "هي", "في", "من", "على", "عن", "علاج", "التكفل", "توصيات", "ارشادات",
        }
        def _fold(s: str) -> str:
            return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))

        q_tokens = [t for t in re.findall(r"[a-z\u0600-\u06ff]{3,}", _fold(question)) if t not in generic]
        min_bm25 = 2.5 if processed_dict.get("language") == "ar" else 4.0
        min_cosine = float(os.environ.get("MEDQUERY_MIN_COSINE", "0.80"))

        def _is_sufficient(hit: dict[str, Any]) -> bool:
            if self.dense_enabled and float(hit.get("cosine_score", 0.0)) >= min_cosine:
                return True
            bm25_s = float(hit.get("bm25_score", hit.get("score", 0.0)))
            if bm25_s < min_bm25:
                return False
            if not q_tokens:
                return True
            hay = _fold(hit.get("retrieval_text", "") + " " + hit.get("title_as_published", ""))
            matched_toks = sum(1 for tok in q_tokens if tok in hay)
            return (matched_toks / len(q_tokens)) >= 0.34

        hits = [h for h in hits if _is_sufficient(h)]
        if not hits:
            return {
                "api_version": API_VERSION,
                "status": "no_context",
                "verdict": "abstain",
                "reason": "no_matching_evidence",
                "cards": [],
                "citations": [],
                "caveats": [],
                "safety_flags": ["insufficient_evidence"],
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }

        evidence = build_verification_evidence(hits)
        resp_lang = lang if lang in {"en", "fr", "ar"} else (processed_dict.get("language") or "fr")
        if resp_lang not in {"en", "fr", "ar"}:
            resp_lang = "fr"

        # 3. Generation (local GPU worker > OpenRouter Qwen3.5-9B > extractive fallback)
        generation_mode = "extractive_no_gpu"
        if self.llm_worker_url:
            try:
                gen = self._call_llm_worker(question, resp_lang, evidence)
                answer_c = gen.get("answer", "ABSTAIN")
                cites_c = gen.get("citations", [])
                abstained = bool(gen.get("abstained", False)) or answer_c.strip() == "ABSTAIN"
                generation_mode = "qwen_worker"
            except Exception:
                return {
                    "api_version": API_VERSION,
                    "status": "no_context",
                    "verdict": "abstain",
                    "reason": "llm_worker_unavailable",
                    "cards": [],
                    "citations": [],
                    "caveats": ["Local GPU generation worker is unavailable; failing closed."],
                    "safety_flags": ["insufficient_evidence"],
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
        elif self.openrouter_key:
            try:
                gen = self._call_openrouter(question, resp_lang, evidence)
                answer_c = gen.get("answer", "ABSTAIN")
                cites_c = gen.get("citations", [])
                abstained = bool(gen.get("abstained", False)) or answer_c.strip() == "ABSTAIN"
                generation_mode = f"openrouter:{self.openrouter_model}"
            except Exception:
                return {
                    "api_version": API_VERSION,
                    "status": "no_context",
                    "verdict": "abstain",
                    "reason": "llm_worker_unavailable",
                    "cards": [],
                    "citations": [],
                    "caveats": ["OpenRouter Qwen generation failed; failing closed."],
                    "safety_flags": ["insufficient_evidence"],
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
        else:
            # Honest extractive fallback: surface verbatim grounded excerpts with [C1]..[Cn]
            snippets = []
            cites_c = []
            for ev in evidence[:2]:
                txt = re.sub(r"\s+", " ", ev["text"]).strip()
                if len(txt) > 420:
                    txt = txt[:417].rsplit(" ", 1)[0] + "…"
                snippets.append(f"{txt} [{ev['citation_id']}]")
                cites_c.append(ev["citation_id"])
            answer_c = "\n\n".join(snippets)
            abstained = False

        # 4. Deterministic citation & safety verification (Sara's verify_response)
        verdict = verify_response({
            "question": question,
            "processed_query": processed_dict,
            "evidence": evidence,
            "response": {
                "answer": answer_c,
                "citations": cites_c,
                "abstained": abstained,
                "language": resp_lang,
            },
        })

        latency_ms = int((time.perf_counter() - t0) * 1000)
        if abstained or verdict["final_action"] == "replace_with_abstention" or verdict["verdict"] in {"abstain", "reject"}:
            return {
                "api_version": API_VERSION,
                "status": "no_context",
                "verdict": verdict["verdict"],
                "reason": "verification_abstention",
                "cards": [],
                "citations": [],
                "caveats": verdict.get("caveats", []),
                "safety_flags": verdict.get("safety_flags", []),
                "generation_mode": generation_mode,
                "latency_ms": latency_ms,
            }

        converted_text, dalil_citations = convert_c_labels_to_dalil(answer_c, evidence, hits)
        cards = [{"text": block.strip()} for block in converted_text.split("\n\n") if block.strip()]
        caveats = list(verdict.get("caveats", []))
        if resp_lang == "ar" and dalil_citations and any(c.get("language") != "ar" for c in dalil_citations):
            caveats.append("ملاحظة: اعتمدت الإجابة على مراجع طبية بالفرنسية أو الإنجليزية لندرة المصادر العربية في المجموعة الحالية.")
        if generation_mode == "extractive_no_gpu":
            caveats.append("Local CPU preview mode: showing verbatim retrieved R1 excerpts (no Qwen GPU worker connected).")

        return {
            "api_version": API_VERSION,
            "status": "answered",
            "verdict": verdict["verdict"],
            "reason": None,
            "cards": cards,
            "citations": dalil_citations,
            "caveats": caveats,
            "safety_flags": verdict.get("safety_flags", []),
            "generation_mode": generation_mode,
            "retrieval_mode": self.retriever.mode,
            "latency_ms": latency_ms,
        }


def make_handler(state: NLPServiceState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            # Never log raw clinical questions or answers; log method + path + status only
            print(f"[nlp-api] {self.command} {urlparse(self.path).path}", flush=True)

        def _send(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("content-type", "application/json; charset=utf-8")
            self.send_header("content-length", str(len(raw)))
            self.send_header("cache-control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/healthz":
                return self._send(200, {"ok": True})
            if path == "/v1/status":
                return self._send(200, state.status())
            if path == "/v1/documents":
                return self._send(200, state.search_documents(parse_qs(parsed.query)))
            m_pg = re.fullmatch(r"/v1/documents/([a-f0-9]{64})/pages/(\d{1,5})", path)
            if m_pg:
                pg = state.get_document_page(m_pg.group(1), int(m_pg.group(2)))
                if not pg:
                    return self._send(404, {"error": {"code": "PAGE_NOT_FOUND", "message": "Page not found."}})
                return self._send(200, pg)
            m = re.fullmatch(r"/v1/documents/([a-f0-9]{64})", path)
            if m:
                qs = parse_qs(parsed.query)
                target_page = None
                if qs.get("page") and qs["page"][0].isdigit():
                    target_page = int(qs["page"][0])
                doc = state.get_document(m.group(1), target_page=target_page)
                if not doc:
                    return self._send(404, {"error": {"code": "DOCUMENT_NOT_FOUND", "message": "Document not found."}})
                return self._send(200, doc)
            self._send(404, {"error": {"code": "NOT_FOUND", "message": "Unknown route."}})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/v1/answers":
                return self._send(404, {"error": {"code": "NOT_FOUND", "message": "Unknown route."}})
            length = int(self.headers.get("content-length") or 0)
            if length > 32768:
                return self._send(413, {"error": {"code": "PAYLOAD_TOO_LARGE", "message": "Body too large."}})
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except Exception:
                return self._send(400, {"error": {"code": "BAD_REQUEST", "message": "Invalid JSON."}})
            question = str(body.get("question") or "").strip()
            if not question:
                return self._send(400, {"error": {"code": "EMPTY_QUESTION", "message": "Question is required."}})
            lang = str(body.get("lang") or "fr")
            history = body.get("history") if isinstance(body.get("history"), list) else []
            return self._send(200, state.answer(question, lang=lang, history=history))

    return Handler


def main() -> None:
    host = os.environ.get("NLP_API_HOST", "127.0.0.1")
    port = int(os.environ.get("NLP_API_PORT", "8000"))
    state = NLPServiceState(
        dsn=_env_dsn(),
        llm_worker_url=os.environ.get("LLM_WORKER_URL"),
        openrouter_key=_env_openrouter_key(),
        openrouter_model=os.environ.get("OPENROUTER_MODEL", "qwen/qwen3.5-9b"),
        include_educational=os.environ.get("MEDQUERY_INCLUDE_EDUCATIONAL", "0") == "1",
    )
    server = ThreadingHTTPServer((host, port), make_handler(state))
    print(f"[nlp-api] Listening on http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
