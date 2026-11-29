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

Stages use dataclass `replace()` operations and can be instantiated and tested
independently.

## Running tests

From the repository root:

```sh
python -m unittest tests/test_query_processing.py -v
```
