"""Offline E5 search and explicit, curator-only observation audit."""

import argparse, json, subprocess
from ingestion.embeddings import LocalE5Encoder, get_model_spec
from ingestion.pharma.normalization import key

PROBES = {
    "ar": ("ارتفاع ضغط الدم", "ضغط"),
    "fr": ("hypertension artérielle", "hypertension"),
    "en": ("diabetes mellitus", "diabet"),
}


def query(container, sql):
    cmd = [
        "docker",
        "exec",
        "-i",
        "-u",
        "postgres",
        container,
        "psql",
        "-XqAt",
        "-v",
        "ON_ERROR_STOP=1",
        "-d",
        "medical_rag_v2_pharma_staging",
    ]
    result = subprocess.run(
        cmd,
        input="BEGIN READ ONLY; SET LOCAL enable_nestloop=off; SET LOCAL standard_conforming_strings=on; "
        + sql
        + ";ROLLBACK;",
        text=True,
        capture_output=True,
        check=True,
    )
    return [json.loads(line) for line in result.stdout.splitlines()]


def literal(s):
    if "\x00" in s:
        raise ValueError("NUL")
    return "convert_from(decode('" + s.encode().hex() + "','hex'),'UTF8')"


def search(container, lang, vector):
    return query(
        container,
        f"""SELECT row_to_json(h) FROM (
 SELECT id,sha,title,publisher,evidence_role,currency,temporary,passage,spans,
 1-(embedding <=> '{json.dumps(vector)}'::vector) similarity FROM corpus.research
 WHERE language={literal(lang)} ORDER BY similarity DESC,id LIMIT 5) h""",
    )


def audit(container, dci):
    if not key(dci):
        raise ValueError("empty ingredient")
    return query(
        container,
        f"""SELECT row_to_json(h) FROM (SELECT * FROM corpus.observation_audit
 WHERE search->>'dci_name'={literal(key(dci))} ORDER BY id LIMIT 5) h""",
    )


def evaluate(container, encoder):
    vectors, _ = encoder.encode_queries([q for q, _ in PROBES.values()])
    summary = {}
    for (lang, (_, stem)), vector in zip(PROBES.items(), vectors):
        hits = search(container, lang, vector)
        if (
            len(hits) != 5
            or len({x["passage"] for x in hits}) != 5
            or not all(x["spans"] for x in hits)
        ):
            raise ValueError(lang)
        summary[lang] = dict(
            matches=sum(stem in x["passage"].casefold() for x in hits),
            top=round(hits[0]["similarity"], 4),
            cited=len(hits),
        )
    rows = audit(container, " PARACETAMOL ")
    if not rows or any(
        not r["locations"] or r["review_state"] != "unresolved" for r in rows
    ):
        raise ValueError("observation")
    summary["lookup"] = len(rows)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("container")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--search")
    group.add_argument("--audit-dci")
    group.add_argument("--evaluate", action="store_true")
    p.add_argument("--language", choices=PROBES, default="fr")
    a = p.parse_args()
    if a.audit_dci is not None:
        result = audit(a.container, a.audit_dci)
    else:
        encoder = LocalE5Encoder(get_model_spec(), local_files_only=True, device="cpu")
        result = (
            evaluate(a.container, encoder)
            if a.evaluate
            else search(
                a.container, a.language, encoder.encode_queries([a.search])[0][0]
            )
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
