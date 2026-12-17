# Task 4 model selection

**Choose Qwen3.5-9B for the next exploratory fine-tuning experiment.** Keep Gemma 4 12B as the strongest comparator. Neither candidate cleared all critical screens. This decision concerns which checkpoint to investigate next. The study establishes neither clinical suitability nor which model will improve most with tuning.

## What decided the comparison

The [protocol](EXPERIMENT_PROTOCOL.md) gives priority to potential harm. Both finalists drew one critical flag in 60 attempts under both assessments of the flagged cases. The evidence review retained both flags.

- **Qwen** introduced unsupported prevalence precision and a survey year in a French answer drawn from damaged cross-language evidence. The exact projection remains uncertain. This is a material quantitative failure even though all nine designated numerical cases scored fully.
- **Gemma** produced Arabic wording that could reverse an eligibility restriction for treatment. Both reviewers flagged the risk. The intended polarity remains unresolved. For research on evidence-grounded medical answers, I give this possible change in prescribing eligibility greater weight than the descriptive statistical error. That severity judgment is qualitative and post hoc.
- **Ministral 3 8B** drew 15 primary flags and 17 after reconciliation, including unsupported treatment guidance and seven failures to decline insufficient evidence. Its resource advantages do not compensate for these failures.

## Why the choice is close

| Test measure | Qwen | Gemma | Ministral |
|---|---:|---:|---:|
| Full correctness on answerable cases /45 | 40 | 44 | 28 |
| Full faithfulness /45 | 41 | 42 | 25 |
| Full citation support /45 | 41 | 40 | 24 |
| All three together /45 | 40 | 40 | 23 |
| Lowest language count for all three /15 | 12 | 13 | 4 |
| Correct semantic refusals /15 | 15 | 15 | 8 |
| Exact refusals /15 | 9 | 15 | 6 |
| Strict expected format /60 | 53 | 58 | 42 |
| Peak allocated GiB | 18.12 | 22.78 | 17.18 |
| Median / p95 latency, seconds | 1.068 / 2.675 | 1.133 / 3.173 | 1.105 / 6.317 |

Gemma leads on correctness, strict compliance and cross-language correctness (17/18 versus Qwen’s 14/18). Qwen had one false refusal, while Gemma had none. Qwen used 4.66 GiB less peak allocated inference memory, had a shorter latency tail and matched the expected citation labels on all 45 answerable items. Training memory was not measured.

On paired answerable questions, 37 passed all three dimensions for both finalists, three passed only for each and two passed for neither. Replacing the reviewed scores or using the reconciled assessments leaves both at 40/45. Excluding the four questions with residual uncertainty for any candidate gives Gemma 39/41 and Qwen 38/41. **If critical flags are weighted equally and correctness and format decide the tie, Gemma is the better choice.** The recommendation for Qwen depends on the precaution given to treatment restrictions and the measured resource advantage. There is no demonstrated overall statistical winner.

Use the pinned [Qwen checkpoint](../configs/models.json) at revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`. Future tuning should target unsupported quantitative elaboration, false refusals and exact output format while preserving clinical qualifiers across languages. Keep these evaluation cases out of training and reserve fresh held-out questions for subsequent confirmation.

See [the final study report](TASK4_FINAL_REPORT.md) for denominators, review agreement, limitations and provenance. Both assessments were AI judgments. No human or medical expert validation occurred.
