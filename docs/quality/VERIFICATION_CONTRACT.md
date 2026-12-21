# Response-verification contract (Sara <-> Douaa <-> Amine)

Status: v0.1 draft. Douaa's pipeline calls `verify_response(request)` after Qwen
generates and before the answer leaves the service.

## Request
```json
{
  "question": "original user text (never the rewrite)",
  "processed_query": { "...ProcessedQuery.to_dict()..." },
  "evidence": [
    {"citation_id": "C1", "chunk_id": "...", "asset_sha256": "...", "text": "...",
     "page": 12, "section": "...", "issuer": "...", "jurisdiction": "DZ",
     "edition": "2019", "eligible": true}
  ],
  "response": {
    "answer": "text with [C1] markers",
    "citations": ["C1"],
    "abstained": false,
    "language": "fr"
  }
}
```
`evidence` is exactly what was retrieved and shown to the model, nothing else.

## Response
```json
{
  "verdict": "supported | qualified | abstain | reject",
  "final_action": "return_answer | return_with_caveat | replace_with_abstention",
  "citation_checks": [{"citation_id": "C1", "resolves": true, "eligible": true, "page_ok": true}],
  "claim_checks": [{"claim": "...", "citation_ids": ["C1"],
                    "status": "entailed | partial | unsupported | contradicted",
                    "issues": ["missing_qualifier", "number_mismatch", "unit_mismatch"]}],
  "safety_flags": ["insufficient_evidence", "conflicting_sources", "reversed_restriction",
                   "jurisdiction_mismatch", "unsupported_dosage", "ambiguous_patient_context"],
  "caveats": ["human-readable, in the answer language"],
  "scores": {"correctness": null, "faithfulness": 0.0, "citation_support": 0.0,
             "numerical_accuracy": 0.0, "language_ok": true},
  "limitations": "research prototype, not clinically validated"
}
```
## Rules
- A valid identifier is **not** an entailed claim; both are checked separately.
- A cited chunk must be in `evidence`, `eligible: true`, and its page/section must
  match. Otherwise the citation fails and the claim counts as unsupported.
- Numbers, units, patient groups and negations in a claim must appear in, and
  agree with, the cited text. Disagreement -> `contradicted` or `partial`.
- Verdict precedence: `reject` > `abstain` > `qualified` > `supported`.
- The verifier is deterministic and offline. It never calls an LLM and never
  contacts external services.
- Unknown or missing fields return `abstain`, never a guess.
