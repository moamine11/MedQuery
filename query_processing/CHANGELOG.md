# Changelog

## 0.5.0 - safety fixes

### Fixed
- Rewrites no longer drop or relocate negation ("... 1 g Sans"); order-preserving keyword
  queries keep each cue before its scope.
- Cross-language variants no longer drop negation or doses (e.g. "sans insuffisance rénale
  ... amoxicilline 1 g" became "renal failure amoxicillin").
- Meaning-preservation gate: variants that lose a number, unit, drug or negation are dropped.
- Negation matching respects word boundaries (Arabic `لا` inside `الاسبرين`); scope ends at
  the clause boundary.
- Fuzzy spelling repair no longer changes drug names (`aspirin` -> `aspirine`).
- Protected drug names now come from the entity lexicon (accents, English names).
- `l` of `l'amoxicilline` is no longer treated as a unit.
- Unresolved follow-ups without history set `needs_clarification`; resolved follow-ups keep
  their own words (negation, numbers).
- French/English markers made exclusive, so single-language questions are no longer "mixed".
- Intent: negated contraindication cues ignored, safety phrasing, extra FR/EN/AR vocabulary,
  deterministic tie-breaking.
- Lexicon: elderly, pediatric, adolescent, breastfeeding, renal disease synonyms; generic
  Arabic name first for amlodipine.

## 0.4.0

### Added

- Public dataclass contract for `Turn` and `ProcessedQuery`.
- FR, AR, EN, and mixed-language detection and per-segment metadata.
- Conservative Unicode, Arabic, spelling, and protected-term normalization.
- Rule-based entity extraction, intent classification, negation detection,
  abbreviation handling, rewriting, follow-up resolution, and filters.
- Editable entity and abbreviation lexicons.
- Pluggable rewriter, entity, and intent interfaces.
- Offline 120-row draft evaluation dataset and Markdown runner report.
- Retrieval-variant comparison hook for later integration with Douaa's module.
- Unit tests covering query processing and evaluation without Docker or PostgreSQL.
