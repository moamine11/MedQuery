# Query Processing

MedQuery query processing converts a physician's FR, AR, EN, or mixed-language
question into a conservative public result for the retrieval module. It
preserves the original text, identifies language and intent, extracts
dictionary entities, records negation, creates retrieval variants, and builds
soft retrieval filters.

This module does not call PostgreSQL, pgvector, an embedding model, a database,
or an LLM. It does not decide diagnosis or treatment.

## Install

Python 3.11 or later is required.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r query_processing/requirements.txt
```

The dependencies are optional lightweight helpers:

```text
lingua-language-detector
rapidfuzz
```

The implementation has standard-library fallbacks, so the package can be used
without installing optional dependencies.

## Usage

```python
from query_processing import process_query

result = process_query("Quelle est la dose de Metformine 500 mg ?")
print(result.normalized)
print(result.to_json(indent=2))
```

With history:

```python
from query_processing import Turn, process_query

history = [
    Turn(
        role="user",
        text="Dose de metformine chez le diabétique de type 2 ?",
    )
]

result = process_query(
    "Et chez la femme enceinte ?",
    history=history,
)
```

`Turn.processed` may contain a previous `ProcessedQuery` to help resolve context.
The rule-based history stage will not guess if the previous context is missing
or ambiguous.

## Input contract

```python
process_query(
    query: str,
    history: list[Turn] | None = None,
) -> ProcessedQuery
```

`Turn`:

```text
role: "user" | "assistant"
text: str
processed: ProcessedQuery | None
```

## Output contract

`ProcessedQuery.to_dict()` returns JSON-compatible data.
`ProcessedQuery.to_json(indent=...)` returns a JSON string.

```text
original: exact input text
normalized: conservative normalized copy
language: "fr" | "ar" | "en" | "mixed"
language_segments: [{text, language, start, end, confidence}]
intent: treatment | dosage | contraindication | monitoring | protocol_lookup | other
intent_confidence: 0.0-1.0
entities: [{type, text, normalized, span:[start,end]}]
negations: [{term, scope}]
protected_terms: [{kind, text, span:[start,end]}]
search_queries: [{text, kind, language}]
filters: {language, country, population, document_categories}
ambiguities: [{term, reason, span:[start,end] | null}]
needs_clarification: bool
is_followup: bool
resolved_from_history: bool
pipeline_version: str
```

Entity types are `disease`, `drug`, `patient_group`, or `other`.
Protected-term kinds are `drug`, `number`, or `unit`.
Search-query kinds are `original`, `normalized`, `rewritten`, or `expanded`.

Original text is never replaced by normalized or rewritten text.
Drug names, numbers, units, and negation cues are preserved by the
conservative stages.

## Example JSON outputs

### French

```json
{
  "original": "Quelle est la dose de Metformine 500 mg ?",
  "normalized": "Quelle est la dose de Metformine 500 mg ?",
  "language": "fr",
  "intent": "dosage",
  "intent_confidence": 0.75,
  "entities": [
    {
      "type": "drug",
      "text": "Metformine",
      "normalized": "metformin",
      "span": [22, 32]
    }
  ],
  "negations": [],
  "protected_terms": [
    {"kind": "drug", "text": "Metformine", "span": [22, 32]},
    {"kind": "number", "text": "500", "span": [33, 36]},
    {"kind": "unit", "text": "mg", "span": [37, 39]}
  ],
  "search_queries": [
    {"text": "Quelle est la dose de Metformine 500 mg ?", "kind": "original", "language": "fr"},
    {"text": "Quelle est la dose de Metformine 500 mg ?", "kind": "normalized", "language": "fr"},
    {"text": "Metformine 500 mg", "kind": "rewritten", "language": "fr"},
    {"text": "ميتفورمين 500 mg", "kind": "rewritten", "language": "ar"}
  ],
  "filters": {
    "language": "fr",
    "country": "DZ",
    "population": {
      "pregnancy": null,
      "pediatric": null,
      "elderly": null,
      "sex": null,
      "age_range": null
    },
    "document_categories": ["treatment_protocols", "pharmaceutical_formularies"]
  },
  "ambiguities": [],
  "needs_clarification": false,
  "is_followup": false,
  "resolved_from_history": false,
  "pipeline_version": "0.5.0"
}
```

### Arabic

```json
{
  "original": "ما الجرعة المناسبة لأملوديبين 5 mg؟",
  "normalized": "ما الجرعة المناسبة لاملوديبين 5 mg؟",
  "language": "ar",
  "intent": "dosage",
  "intent_confidence": 0.75,
  "entities": [],
  "negations": [],
  "protected_terms": [
    {"kind": "number", "text": "5", "span": [30, 31]},
    {"kind": "unit", "text": "mg", "span": [32, 34]}
  ],
  "search_queries": [
    {"text": "ما الجرعة المناسبة لأملوديبين 5 mg؟", "kind": "original", "language": "ar"},
    {"text": "ما الجرعة المناسبة لاملوديبين 5 mg؟", "kind": "normalized", "language": "ar"}
  ],
  "filters": {
    "language": "ar",
    "country": "DZ",
    "population": {
      "pregnancy": null,
      "pediatric": null,
      "elderly": null,
      "sex": null,
      "age_range": null
    },
    "document_categories": ["treatment_protocols", "pharmaceutical_formularies"]
  },
  "ambiguities": [],
  "needs_clarification": false,
  "is_followup": false,
  "resolved_from_history": false,
  "pipeline_version": "0.5.0"
}
```

### Mixed

```json
{
  "original": "What dose of Metformine chez cette femme?",
  "normalized": "What dose of Metformine chez cette femme?",
  "language": "mixed",
  "intent": "dosage",
  "intent_confidence": 0.65,
  "entities": [
    {"type": "drug", "text": "Metformine", "normalized": "metformin", "span": [13, 23]},
    {"type": "patient_group", "text": "femme", "normalized": "female", "span": [35, 40]}
  ],
  "negations": [],
  "protected_terms": [
    {"kind": "drug", "text": "Metformine", "span": [13, 23]}
  ],
  "search_queries": [
    {"text": "What dose of Metformine chez cette femme?", "kind": "original", "language": "mixed"},
    {"text": "What dose of Metformine chez cette femme?", "kind": "normalized", "language": "mixed"},
    {"text": "Metformine femme", "kind": "rewritten", "language": "mixed"}
  ],
  "filters": {
    "language": "mixed",
    "country": "DZ",
    "population": {
      "pregnancy": null,
      "pediatric": null,
      "elderly": null,
      "sex": "female",
      "age_range": null
    },
    "document_categories": ["treatment_protocols", "pharmaceutical_formularies"]
  },
  "ambiguities": [],
  "needs_clarification": false,
  "is_followup": false,
  "resolved_from_history": false,
  "pipeline_version": "0.5.0"
}
```

### Negation

```json
{
  "original": "Metformine sans insuffisance rénale",
  "normalized": "Metformine sans insuffisance rénale",
  "language": "fr",
  "intent": "other",
  "intent_confidence": 0.0,
  "entities": [
    {"type": "drug", "text": "Metformine", "normalized": "metformin", "span": [0, 10]},
    {"type": "disease", "text": "insuffisance rénale", "normalized": "chronic kidney disease", "span": [16, 35]}
  ],
  "negations": [
    {"term": "sans", "scope": "insuffisance rénale"}
  ],
  "protected_terms": [
    {"kind": "drug", "text": "Metformine", "span": [0, 10]}
  ],
  "search_queries": [
    {"text": "Metformine sans insuffisance rénale", "kind": "original", "language": "fr"},
    {"text": "Metformine sans insuffisance rénale", "kind": "normalized", "language": "fr"}
  ],
  "filters": {
    "language": "fr",
    "country": "DZ",
    "population": {
      "pregnancy": null,
      "pediatric": null,
      "elderly": null,
      "sex": null,
      "age_range": null
    },
    "document_categories": []
  },
  "ambiguities": [],
  "needs_clarification": false,
  "is_followup": false,
  "resolved_from_history": false,
  "pipeline_version": "0.5.0"
}
```

### Follow-up

```json
{
  "original": "Et chez la femme enceinte ?",
  "normalized": "femme enceinte metformine diabétique de type 2",
  "language": "fr",
  "intent": "dosage",
  "intent_confidence": 0.65,
  "entities": [
    {"type": "patient_group", "text": "femme", "normalized": "female", "span": [11, 16]},
    {"type": "disease", "text": "enceinte", "normalized": "pregnancy", "span": [17, 25]},
    {"type": "drug", "text": "metformine", "normalized": "metformin", "span": [8, 18]},
    {"type": "disease", "text": "diabétique de type 2", "normalized": "type 2 diabetes", "span": [27, 47]}
  ],
  "negations": [],
  "protected_terms": [],
  "search_queries": [
    {"text": "Et chez la femme enceinte ?", "kind": "original", "language": "fr"},
    {"text": "femme enceinte metformine diabétique de type 2", "kind": "normalized", "language": "fr"},
    {"text": "امرأة حامل ميتفورمين سكري النوع الثاني", "kind": "rewritten", "language": "ar"}
  ],
  "filters": {
    "language": "fr",
    "country": "DZ",
    "population": {
      "pregnancy": true,
      "pediatric": null,
      "elderly": null,
      "sex": "female",
      "age_range": null
    },
    "document_categories": ["treatment_protocols", "pharmaceutical_formularies"]
  },
  "ambiguities": [],
  "needs_clarification": false,
  "is_followup": true,
  "resolved_from_history": true,
  "pipeline_version": "0.5.0"
}
```

## Filter meanings

No filter should silently change or remove clinical meaning.

| Filter | Classification | Behavior |
|---|---|---|
| `filters.language` | Soft | Indicates detected query language for ranking or result preference. |
| `filters.country` | Soft | Defaults to `"DZ"` to prefer Algerian context. It must not be used as a hard country exclusion. |
| `population.pregnancy` | Soft constraint | Set only when pregnancy is explicitly identified. |
| `population.pediatric`, `elderly`, `sex` | Soft constraint | Set only from explicit supported entities or text. |
| `population.age_range` | Soft constraint | Set only when an explicit supported age expression is found. |
| `document_categories` | Soft preference | Suggested from intent, not a hard category filter. |

There is currently no hard database-filter implementation in this module.
The retrieval module must apply these as preferences or explicit policies agreed
with it, and must never turn uncertainty into a clinical fact.

Negation is a semantic-preservation guard, not a positive filter. A cue such as
`sans insuffisance rénale` must remain negated in original and rewritten
queries.

## Meaning-preservation guarantees (0.5.0)

Every non-original search variant passes `variant_preserves_meaning` or is dropped:

- every number, unit and drug name detected in the original must appear in the variant;
- every negation cue must still stand directly before the first word of what it negates,
  and a comma marks where a negated scope ends;
- cross-language variants are produced only for non-negated queries (a negation cue is
  never translated from a lexicon) and always carry the original numbers and units;
- a context-dependent follow-up with no usable history sets `needs_clarification`
  instead of being guessed; a resolved follow-up keeps its own words verbatim.

Negation scope ends at the first clause boundary (`, ; : ( )`, `et/and/puis/...`).
Drug names are never fuzzy-"corrected", and single-letter units (`g`, `l`) are protected
only directly after a number, so the `l` of `l'amoxicilline` is not a litre.

## Rewriting

The rule-based rewriter always attempts to keep:

1. The original query.
2. The normalized query.
3. At most two additional variants.

Additional variants may be:

- An unambiguous abbreviation expansion.
- An entity-focused keyword query.
- An Arabic or other-language entity query only when the term exists in the
  entity lexicon.

The rewriter never invents an unsupported clinical assumption.

Use `get_retrieval_query_variants()` to expose original and rewritten buckets
to a later retrieval evaluator:

```python
from query_processing import process_query, get_retrieval_query_variants

processed = process_query("HTA metformine")
comparison = get_retrieval_query_variants(processed)
# comparison["original"]
# comparison["rewritten"]
# comparison["all"]
```

## Pipeline stages

The default stages run in this order:

1. `LanguageStage`
2. `NormalizationStage`
3. `EntityStage`
4. `IntentStage`
5. `HistoryStage`
6. `FilterStage`
7. `NegationStage`
8. `AbbreviationStage`
9. `SearchQueryStage`

Stages use dataclasses and `dataclasses.replace()`. `IntentClassifier`,
`EntityExtractor`, and `Rewriter` interfaces allow later trained or external
implementations.

## Extending entity lexicons

Edit [query_processing/data/entities.json](/C:/Users/Administrator/Desktop/nlp_proj/MedQuery/query_processing/data/entities.json).

Each row has:

```json
{
  "type": "disease",
  "normalized": "canonical name",
  "terms": ["French", "English", "Arabic", "brand or alias"]
}
```

Use `normalized` as a stable identifier. Add FR, EN, and AR aliases only when
their clinical meaning is clear. Dictionary loading is handled by
`DictionaryEntityExtractor.load_entity_lexicon()`.

## Extending abbreviations

Edit [query_processing/data/abbreviations.json](/C:/Users/Administrator/Desktop/nlp_proj/MedQuery/query_processing/data/abbreviations.json).

Each key is an abbreviation and each value is a list of meanings:

- One meaning: treated as unambiguous and offered in expanded search text.
- Multiple meanings: kept unexpanded and recorded in `ambiguities`.

Do not add a new expansion unless its meaning is unambiguous in clinical use.

## Extending intent rules

Edit `INTENT_RULES` in [query_processing/intent.py](/C:/Users/Administrator/Desktop/nlp_proj/MedQuery/query_processing/intent.py).
Rules are phrase lists in FR, EN, and AR. A new trained classifier can implement
`IntentClassifier.classify(text) -> (intent, confidence)` and replace
`RuleIntentClassifier` in the pipeline.

## Known limitations

- Language detection uses Unicode scripts and lightweight heuristics; short or
  strongly code-switched queries may be uncertain.
- Per-segment language labels are heuristics, not an embedding or NER result.
- Entity matching is lexicon-based with a high fuzzy threshold. It may miss
  unseen spelling variants and does not cover all medical terminology.
- Intent classification is keyword and pattern based. It may confuse mixed
  intents or weakly worded questions.
- Follow-ups resolve only one unambiguous prior drug and disease. Missing or
  ambiguous context produces clarification instead of guessing.
- Arabic normalization and entity matching are not complete morphological
  analysis.
- Rewriting is conservative and may produce too few variants in sparse
  contexts.
- The current draft labels and metrics do not prove clinical correctness.
- This module does not retrieve documents, generate answers, or verify citations.

## Tests

Run the focused unit test suite:

```sh
python -m unittest tests/test_query_processing.py -v
```

The tests cover language, normalization, entities, intent, negation,
abbreviations, follow-ups, filters, rewriting, and the offline evaluation hook.
They use only Python and the installed optional helpers.

## Draft evaluation

Measured results for 0.5.0 are in `query_processing/eval/results.md`. The 120 draft rows were
used while fixing the module, so they overstate performance; an independent check on benchmark
questions is in `docs/quality/`.

The 120-row labeled draft dataset is at
[query_processing/eval/dataset.jsonl](/C:/Users/Administrator/Desktop/nlp_proj/MedQuery/query_processing/eval/dataset.jsonl).
It contains 30 FR, 30 AR, 30 EN, 30 mixed, and 20 follow-up rows. It is a draft
and requires teammate clinical review.

Run:

```sh
python -m query_processing.eval.runner
```

The report is written to
[query_processing/eval/results.md](/C:/Users/Administrator/Desktop/nlp_proj/MedQuery/query_processing/eval/results.md).
The runner reports language accuracy, intent accuracy and macro-F1, entity
precision and recall, protected-term/negation preservation, follow-up
resolution accuracy, failures, and a manual clinical-review sample sheet.

These draft metrics describe only this dataset and must not be interpreted as
clinical performance or retrieval-quality claims.
