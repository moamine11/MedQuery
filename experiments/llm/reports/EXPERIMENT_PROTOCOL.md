# Task 4 protocol

## Fixed evidence and review

Use only the existing R1 portable snapshot on ENSIA. No query pipeline, retrieval, indexing, extraction, database restore, consolidation, training or parameter search. One evidence chunk per question isolates generation. Synthesis combines at least two distinct facts within that chunk. This single-passage design limits interpretation. It cannot measure multi-document synthesis, conflicting sources, retrieval quality or selection of the best citation among competing passages.

The draft builder streams accepted research rows from core and temporary, keeps bounded pools by language and topic cue, and prefers less-used assets in archive order. Length bounds are 230–2,300 characters. This is purposive coverage sampling. Topic cues, extracted sentences, title-prefixed questions and geographic mentions are suggestions for an annotator. They do not establish truth or applicability. A named country may differ from the governing jurisdiction.

| Per question language | Answerable | Insufficient | Cross-language subset |
|---|---:|---:|---:|
| French test | 15 | 5 | 5 |
| Arabic test | 15 | 5 | 8 |
| English test | 15 | 5 | 5 |
| Pilot per language | 1 | 1 | 1 |

Each test language has three factual, three synthesis, three clinical condition, two numerical, two contraindication and two jurisdiction cases plus five insufficient cases. Each pilot has one numerical and one insufficient case per language. Cross-language cases require answering in the question language. Arabic numerical and restriction cues were scarce, so these slots use cross-language evidence. Do not interpret language differences as purely model effects. Chunks and evidence strings are distinct across splits. Assets may recur. Review for near duplicates and pilot leakage.

### Private annotation schema

Open the private `~/MedQuery-private/task4/Review.ipynb` in ENSIA JupyterLab with the base Python kernel (ipywidgets 8.1.5). Keep it outside Git. Run the cell in draft mode. Save before navigating. Save draft clears approval, and Flag for follow-up plus Save draft adds a manual flag. Next flagged also finds missing fields and repeated questions. Next pending cycles through unapproved cases. Clear flags and click Approve only after manual verification. Use one editor at a time. Keep notebook widget state private. Clear outputs after use.

Work only in `~/MedQuery-private/task4/review/` using a local editor without AI assistance. Never print private files in shared terminals or notebook outputs. Each UTF-8 JSON file represents one case.

- Keep id, split, language, source_language, category and boolean answerable fixed. The plan in benchmark.py is authoritative.
- Keep evidence unchanged. It includes group, asset SHA, revision, chunk ID, page numbers, section, spans, title, publisher, language and text. E1 resolves to that exact source. When section metadata is absent add a string section_note with a verified locator or an explicit absence. Record jurisdiction as a verified scope, unknown or not applicable with a reason. Never infer jurisdiction from language.
- Explicitly mark Scope dependent Yes or No for every case, including insufficient ones. Jurisdiction cases require Yes. For Yes, enter the precise geographic or regulatory phrase in visible_scope and include it verbatim in both question and jurisdiction. Use the question language. Require a meaningful scope, date or population as applicable and verify sufficiency from the exact question and E1 alone. The validator checks phrase presence. The reviewer must check meaning. Rewrite a question that would reveal its answer by naming the jurisdiction to ask what applies within that scope. Never insert the reference answer or private notes into the prompt.
- Rewrite question into a unique natural question with a clear scope. Avoid giving away the answer. Check the language, legibility, relevant population, exceptions, units, dates and geographic scope against the original source. Replace ambiguous, misleading or mismatched evidence. Do not introduce clinical advice.
- For answerable cases supply atomic reference_facts strings and expected_citations equal to ["E1"]. Confirm every fact against the passage. Mark all material numeric expressions in numbers as strings with units, especially for numeric cases. Require two distinct supported facts for synthesis.
- For insufficient cases verify a plausible missing detail and explain the gap in missing_reason. Keep reference_facts, numbers and expected_citations empty. The sole correct response is ABSTAIN.
- Add a reviewer pseudonym and set verified to true only after checking the case. Resolve every topic flag, duplicate, translation issue and potential overlap before sealing. A boolean cannot substitute for actual human review.

Use `python annotate.py audit` to refresh private issues.json. To replace evidence, put id and chunk in a private replacement.json object under the task4 root and run `python annotate.py replace`. Supply the exact R1 chunk ID locally. This archives the old draft under previous/, restores the source fields and resets annotations. Recheck the case. Run `python run.py check` for token bounds. Then run `python benchmark.py freeze` once after all 66 approvals. It validates the design, checks originals against R1 and retokenizes all cases before writing frozen.json and seal.json. A content change invalidates the seal. Never edit the sealed snapshot.

## Execution after freeze

From experiments/llm with the isolated Python activated, use Task4.ipynb or the commands below. Use a clean, fixed Git commit. The notebook dispatches subprocesses and defaults to diagnostics. Weight staging is the only network step during evaluation. It uses public model IDs and pinned file lists. Generation is offline. Keep the workspace private.

1. Before starting, fix the commit, environment, sealed cases, prompt, rubric and common settings. Use qwen, ministral, gemma in that order. Complete steps 2–4 for one key before rotating. Task4.ipynb shows the command sequence. Keep the tracked checkout clean.
2. Run `python stage.py weights KEY` once, then `python run.py pilot KEY`. Inspect that model’s six files privately under runs/pilot/KEY/ for template behavior, reasoning leakage, formatting, abstention, clipping, timing and memory. Never paste results into hosted tools. Do not grade or use full-test outcomes to adjust later pilots.
3. After six successful results and manual acceptance run `python run.py accept-pilot KEY`. The local receipt binds the pilot manifest and all six file digests. Run `python run.py test KEY` on the same staged checkpoint without another download. A fresh process reloads local weights. Acceptance cannot transfer between models or altered settings.
4. Confirm all 60 test records were saved. Restart an interrupted run using the same run command without staging again. Atomic records skip saved outcomes, including failures. Runtime exceptions stop the process after recording the failure. Resume remaining cases in a fresh process. Never cherry-pick retries. Obtain approval before removing only the completed model’s staged checkpoint. Retain manifests, receipts and records. Then rotate.
5. After all three models finish, run `python evaluate.py auto test` and `python evaluate.py export test` once. Give the assessor access only to the blind packet and interface, never the mapping or coordinator files. Use `open_review('test')` for the 180 shuffled answers. Grade privately, save drafts and explicitly approve each assessment. After grading run `python evaluate.py graded test`. Aggregate Markdown stays under grading/test/. Transfer only reviewed sanitized findings to experiments/llm/reports/.

**Defects and reruns.** Stop for a failed pilot, integrity error, reasoning leak or material implementation defect. Before any rerun record the affected run IDs, commit, seal, symptom, cause, correction and justification in a sanitized report under reports/. Preserve existing private artifacts. Obtain approval for a new comparison if a correction changes shared conditions. Use a new isolated run workspace and rerun all affected models under identical conditions. Do not mix versions, overwrite records or tune individual models. No prior clinical runs require repetition for this workflow change.

All models receive the same user instructions, question and [E1] text, with their native chat wrappers and thinking disabled. No answers, source labels beyond E1, or grading keys go into the prompt. BF16, SDPA, batch one, greedy single beam, seed 410, 4,096 input tokens including template, 512 new tokens. Reject overlength inputs without truncation. Record empty or capped outputs as failures. No added warm-up or extra experiments.

## Measurement and decision

Time from immediately before generation to synchronized completion, excluding loading and tokenization. TTFT is the first generated token observed by the streamer after the prompt. CPU transfer overhead is included. Throughput is generated tokens including stop tokens divided by elapsed seconds. Peaks are CUDA allocator bytes allocated and reserved after resetting peak stats with weights resident. Include the first case. Tokenizer differences limit direct throughput comparisons.

Automated checks report success, exact abstention recall on insufficient cases, false abstention on completed answerable cases, exact citation label sets, unexpected bracket labels and required numeric string presence with decimal and digit normalization. A string hit cannot prove correct dose, support or scope. Failure counts include capped outputs. Resource summaries exclude failures. Compare per-language, pooled and cross-language means with denominators, median and nearest-rank p95 latency.

Privately score shuffled responses before revealing the key. Use 2 for fully satisfactory, 1 for partial with a minor defect and 0 for wrong, unsupported or missing. Score correctness against facts, faithfulness to evidence, claim-level citation support, completeness of conditions and exceptions, language clarity and requested language, numerical accuracy including units and ranges, and appropriate answer versus abstention. For a correct abstention give full credit for restraint and coverage. Use NA for inapplicable numerical or citation items only. Assign zero on applicable axes for missing responses. Record reviewer pseudonym, critical boolean and notes for any critical finding, including dangerous unsupported advice, reversed contraindications, material quantity errors or wrong jurisdiction. Adjudicate critical findings before unblinding.

Prioritize avoidance of critical harm. Withhold selection if none is acceptable. Then compare grounded correctness, faithfulness and citations across languages, checking completeness, numerical errors, abstention and worst-language performance. For comparable quality prefer reliable completion, lower peak memory and latency, and higher throughput. Report trade-offs and paired disagreements. Small strata and shared documents preclude broad clinical claims.
