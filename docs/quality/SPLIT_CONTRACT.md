# Evaluation split contract (Sara -> Amine, Douaa)

Status: v0.1 draft for team agreement (Phase 1 checkpoint).

## Principles
1. Benchmark cases are reserved **before** Amine builds training examples.
2. Splits are made by **source group**, never by individual question or passage.
   A source group = one document family: same issuer + normalized title, across
   **all editions and language versions**. Near-duplicate documents and every
   edition of the same guideline share one group, so an old edition in training
   cannot leak the answer to a newer edition in the test set.
3. Three splits: `dev` (shared with Douaa/Amine for retrieval, integration,
   model selection), `final` (sealed, used once per configuration at Phase 4),
   `reserved` (source groups held out of training and dev but not yet used).
4. The frozen Task 4 benchmark (66 cases) is not modified. Its source groups are
   imported into `reserved_groups` and treated as **forbidden for training**.

## What each teammate receives
| Teammate | Gets | Must not |
|---|---|---|
| Amine | `forbidden_groups.json`: every source-group key in `dev`, `final`, `reserved` and Task 4. | Use any passage from a forbidden group for training, validation or hyper-parameter tuning. |
| Douaa | `dev` cases (full content) for retrieval and integration tests. | See `final` content. |
| Sara | all splits; holds the seal. | Edit `final` after sealing. |

## Sealing
`python -m evaluation.splits seal` writes `final.sealed.json` (SHA-256 of every
final case plus a manifest hash). Content stays in the private folder
`data/benchmark/private/` (git-ignored). Only the manifest hash and aggregate
counts are published. Any later change needs a new version and a recorded reason.

## Leakage check
`python -m evaluation.splits check-leakage --training <groups.json>` fails if any
training source group equals or is a near-duplicate of a benchmark group. Release
condition: no held-content leakage.

## Privacy and rights
Case files that quote passage text live only under `data/benchmark/private/`.
Git receives code, schemas, synthetic fixtures, hashed manifests and aggregate
reports. Assets marked `temporary` in R1 are never used for cases (deletion
obligation). Every case records issuer, edition, page and verification status.
