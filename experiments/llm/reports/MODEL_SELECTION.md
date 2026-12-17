# Task 4 candidate verification

Checked 17 December 2026 against the publishers’ Hugging Face repositories. These are the three prescribed candidates. This pre-evaluation record predates the [final selection](FINAL_MODEL_SELECTION.md) of Qwen3.5-9B as the provisional choice and Gemma 4 12B as the strongest alternative.

| Official model card at pinned revision | License on card | Transformers BF16 files | Bytes | GiB |
|---|---|---:|---:|---:|
| [Qwen/Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B/blob/c202236235762e1c871ad0ccb60c8ee5ba337b9a/README.md) | Apache-2.0 | 4 | 19,306,310,880 | 17.98 |
| [mistralai/Ministral-3-8B-Instruct-2512-BF16](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512-BF16/blob/fb3313d27dd71163eb24636a1845883489b542f2/README.md) | Apache-2.0 | 4 | 17,836,123,192 | 16.61 |
| [google/gemma-4-12B-it](https://huggingface.co/google/gemma-4-12B-it/blob/43c9d014b231474fa7212dbb48a762566c2b255d/README.md) | Apache-2.0 | 1 | 23,919,549,408 | 22.28 |

The Hub API reported all three ungated. The [manifest](../configs/models.json) pins the full commit IDs, shard filenames, byte counts, LFS SHA-256 digests and local metadata hashes. Both sharded indexes matched the selected files. Ministral also publishes consolidated.safetensors, which would duplicate the checkpoint. Only the Transformers shards are staged. Weight digests come from repository metadata and will be checked against the bytes after authorized download.

Qwen tests whether a multilingual hybrid attention design can deliver grounded answers near the middle of this storage budget. Ministral gives the lowest weight footprint and an instruct baseline of particular interest for French. Gemma tests whether the largest candidate earns its higher cost on cross-language fidelity and abstention. These are hypotheses. Generic card benchmarks do not measure R1 grounding.

## Local compatibility

The pinned environment uses Python 3.11.11, PyTorch 2.8.0 with CUDA 12.8, Transformers 5.27.1, Accelerate 1.16.0, mistral-common 1.13.1 and PEFT 0.22.0. All tests used text only.

| Candidate | Transformers class | Native template handling | Language q/v linear targets |
|---|---|---|---:|
| Qwen | Qwen3_5ForConditionalGeneration | Qwen3_5Tokenizer closes the empty thinking block | 16 |
| Ministral | Mistral3ForConditionalGeneration | MistralCommonBackend uses Tekken and the ordinary instruction turn | 68 |
| Gemma | Gemma4UnifiedForConditionalGeneration | GemmaTokenizer closes the empty thought channel | 88 |

The offline probe rendered synthetic prompts in all three languages and attached LoRA modules to explicitly named language attention projections on meta-device skeletons. This follows the [PEFT custom model guidance](https://huggingface.co/docs/peft/en/developer_guides/custom_models). It verifies adapter insertion only. No optimization, backward pass or adapter training took place.

Reduced random instances of all three classes generated synthetic tokens in BF16 with SDPA on the allocated H100 MIG. The checkpoint sizes leave nominal room within 46.38 GiB. Full loading, actual peak memory, latency, output behavior and model quality remain unmeasured. Qwen’s optional optimized linear-attention kernels are outside this common environment. The pilot must verify fallback performance.
