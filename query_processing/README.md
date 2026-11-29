# Query Processing

This package provides a dependency-free public contract for MedQuery's query
processing module. It does not use PostgreSQL, pgvector, embeddings, retrieval,
or external NLP services.

## Public API

```python
from query_processing import process_query

result = process_query("Quelle est la dose de Metformine 500 mg ?", history=None)
print(result.to_json(indent=2))
```

## Important behavior

- `original` is the query exactly as supplied.
- `normalized` applies NFC, safe whitespace cleanup, Arabic Unicode cleanup,
  Arabic-Indic digit conversion, and high-threshold medical-word correction.
- The stub never rewrites drug names, numbers, units, or negation.
- `search_queries` contains the original text only.
- Entities, intent, protected terms, and negations remain empty until later
  conservative NLP stages are implemented.
- `country="DZ"` is a soft default preference, not a clinical conclusion.
- `resolved_from_history` is always `False` in this stub.

## Pipeline stages

The default pipeline is a chain of small testable stages:

1. `LanguageStage`
2. `HistoryStage`
3. `NormalizationStage`
4. `EntityStage`
5. `IntentStage`
6. `NegationStage`
7. `AbbreviationStage`
8. `SearchQueryStage`

## Follow-ups and filters

Elliptical follow-ups are resolved only when history contains one unambiguous
drug and one unambiguous disease. Missing or multiple candidates produce an
ambiguity and set `needs_clarification=True`; no guess is made.

`Filters.country="DZ"` is a soft preference for Algerian protocols. It does not
exclude other documents. The language filter is soft metadata for ranking.

Population constraints are explicit constraints inferred only from the query or
entity lexicon. Pregnancy, pediatric, elderly, sex, and age filters should be
used as retrieval preferences and must not be interpreted as clinical facts.
Negation is not converted into a positive population or disease constraint.

Document categories are soft intent preferences:

- `dosage` / `treatment`: treatment protocols and pharmaceutical formularies
- `contraindication`: treatment protocols and therapeutic guidelines
- `monitoring`: treatment protocols and therapeutic guidelines
- `protocol_lookup`: clinical protocols and ministry directives

Stages use dataclass `replace()` operations and can be instantiated and tested
independently.

## Running tests

From the repository root:

```sh
python -m unittest tests/test_query_processing.py -v
```

## Draft evaluation

The labeled dataset is at
`query_processing/eval/dataset.jsonl`. It is draft data and is intended for
teammate review before it is used for product decisions.

Run the offline evaluation from the repository root:

```sh
python -m query_processing.eval.runner
```

The generated report is written to `query_processing/eval/results.md`. It uses
no Docker, PostgreSQL, pgvector, database connection, or retrieval module.

Douaa's retrieval evaluator can compare original and rewritten variants through:

```python
from query_processing import process_query, get_retrieval_query_variants

processed = process_query(query)
comparison = get_retrieval_query_variants(processed)
```
