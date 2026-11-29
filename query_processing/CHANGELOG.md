# Changelog

## Unreleased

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
