# Task 4 annotation finalization

**Not ready to freeze.** There are 66 private proposals, 22 without outstanding mechanical flags and 44 requiring focused review. No case received human or medical expert approval. Direct Codex passage verification was not performed. Restricted passages remained local.

## Work completed

Codex-authored local code matched all 66 original chunks, source IDs, revisions, sections, pages and spans to the original R1 archive. It reused previously completed Phi outputs where useful, normalized metadata, supplied missing section locators, revised question wording and replaced conflicting insufficient-evidence questions with specified missing endpoints. The earlier 51-case Phi pass had already finished before the switch. No further Phi calls, downloads, source replacements, candidate runs or freezing occurred.

All 66 questions are distinct. Each language retains 15 answerable and five insufficient test slots plus one pilot of each kind. The category plan is unchanged. All 62 proposed reference segments match E1 verbatim. Twelve extracted quantity expressions occur in those segments. All nine numeric cases have a quantity, and three need the intended value or unit disambiguated. Answerable references use [E1]. All 18 insufficient slots have empty facts and citations with a proposed gap. Exact copying does not establish entailment, correct translation, clinical validity or genuine absence.

## What remains

The original 53 flagged cases had overlapping causes. Metadata affected 12, formatting 7, evidence support 14, quantities 16, ambiguity 36 and answerability 21. Fourteen previously flagged cases cleared mechanical checks. Five earlier unflagged cases gained concerns during stricter review.

| Priority | Cases | Required review |
|---|---:|---|
| 1 | 17 | Clinical interpretation, restrictions, negation, numeric context or units |
| 2 | 27 | All 18 missing-answer claims and nine other question, support or context issues |
| 3–4 | 22 | Confirm proposals without detected flags, including nine clinical spot checks |

Open `~/MedQuery-private/task4/assistance/final/REVIEW.md` for case IDs and reasons. Use `~/MedQuery-private/task4/Review.ipynb` with the base kernel. Restart, run `open_review('draft')`, then use **Load AI draft**. Check the original evidence before accepting changes. Give the 44 flagged cases detailed review and confirm each remaining case individually. Escalate actual medical uncertainty to a qualified reader. Existing approval requirements remain in force.

The original drafts and prior assistance records are intact. The private final/ directory contains packet.json and manifest.json. All 66 forms loaded without writing to the drafts. All 16 synthetic tests passed. The [protocol](EXPERIMENT_PROTOCOL.md) distinguishes local checks, direct Codex judgments on permitted inputs, blinded grading and human adjudication.
