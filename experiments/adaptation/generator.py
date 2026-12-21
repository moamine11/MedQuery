"""Local Task 11 generator. Use the Task 4 module path in MODEL_INTEGRATION_GUIDE.md."""
import os
import re
import time
from pathlib import Path
from uuid import UUID

os.environ.update(HF_HUB_OFFLINE="1", USE_HUB_KERNELS="0", DISABLE_KERNEL_MAPPING="1")

from ingestion.academic_policy import ProcessingDecision
from common import digest, require
from runtime import NAMES, Timer, load, prompt, tokenizer
from stage import verify, verify_metadata
from experiments.adaptation.stage_base import MODEL, SPEC

# Pin both files independently of writable run metadata. Never auto-discover adapters.
ADAPTER = {
    "adapter_model.safetensors": "172c1469cb73f7a0aa16a6b49b83f7337080fa8a101738a944ccbee5c6232209",
    "adapter_config.json": "064c519a51a436bd383388454cab3cca211c0a45ecc73fe88028718fe7c52e4f",
}
LABEL = re.compile(r"\[(C[1-9][0-9]*)\]")


def _text(value):
    require(isinstance(value, str) and value.strip(), "missing text")
    require(not re.search(r"<\||\[C\d+\]|</?think>", value, re.I), "reserved marker")
    return value


def _evidence(passages, decisions):
    evidence = []
    seen = set()
    labels = set()
    for item in passages:
        chunk = item.get("chunk_id")
        require(type(chunk) in (str, int, UUID) and str(chunk).strip() and str(chunk) not in seen,
                "missing or duplicate chunk_id")
        chunk = str(chunk)
        seen.add(chunk)
        decision = decisions.get(chunk)
        require(isinstance(decision, ProcessingDecision) and decision.eligible
                and item.get("eligible", True) is True, "ineligible passage")
        text = _text(item.get("retrieval_text"))
        label = item.get("citation_id", f"C{len(evidence)+1}")
        require(isinstance(label, str) and re.fullmatch(r"C[1-9][0-9]*", label)
                and label not in labels, "invalid or duplicate citation_id")
        labels.add(label)
        spans = item.get("spans") or []
        assets = {s.get("asset_sha256") for s in spans}
        asset = item.get("asset_sha256")
        if spans:
            require(len(assets) == 1 and None not in assets and
                    (asset is None or asset in assets), "ambiguous asset")
            asset, = assets
        evidence.append(dict(chunk_id=chunk, text=text, citation_id=label, eligible=True,
                             asset_sha256=asset, page=item.get("page"),
                             section=item.get("section", item.get("section_label")),
                             issuer=item.get("issuer", item.get("issuer_name")),
                             jurisdiction=item.get("jurisdiction"),
                             edition=item.get("edition", item.get("edition_label"))))
    return evidence


def _prompt(question, language, evidence):
    rules = prompt(dict(language=language, question="", evidence={"text": ""})).split("\n", 1)[0]
    labels = " or ".join(f"[{p['citation_id']}]" for p in evidence)
    rules = rules.replace("cite [E1]", f"cite the supporting passage ({labels})")
    blocks = "\n\n".join(f"[{p['citation_id']}]\n{p['text']}" for p in evidence)
    return f"{rules}\nQuestion: {question}\n{blocks}"


class LocalGenerator:
    """One verified model per instance. Serialize calls on the GPU worker."""

    def __init__(self, model_dir=MODEL, *, experimental_adapter=None):
        root = Path(model_dir).expanduser().resolve()
        verify_metadata(root, SPEC)
        verify(root, SPEC)
        if experimental_adapter is not None:
            folder = Path(experimental_adapter).expanduser().resolve()
            require(all(digest(folder / name) == sha for name, sha in ADAPTER.items()),
                    "experimental adapter mismatch")
        self.tok = tokenizer(root)
        self.model = load(root, SPEC)
        self.variant = "base"
        if experimental_adapter is not None:
            from peft import PeftModel
            self.model = PeftModel.from_pretrained(
                self.model, folder, local_files_only=True, is_trainable=False
            ).eval()
            self.variant = "epoch-2"

    def generate(self, question, language, passages, *, decisions, max_input=4096, max_new_tokens=512):
        """Return exact model evidence, verification response and separate diagnostics."""
        require(language in NAMES, "expected fr, ar or en")
        _text(question)
        require(all(type(n) is int and n > 0 for n in (max_input, max_new_tokens)),
                "positive token budgets required")
        require(max_input + max_new_tokens <= self.model.config.text_config.max_position_embeddings,
                "budgets exceed model context")
        evidence = _evidence(passages, decisions)
        response = dict(answer="ABSTAIN", citations=[], abstained=True, language=language)
        metrics = dict(variant=self.variant, status="no_evidence", input_tokens=0,
                       output_tokens=0, seconds=0.0, tokens_s=0.0, ttft=None)
        result = dict(evidence=[], response=response, metrics=metrics)
        if not evidence:
            return result
        ids = self.tok.apply_chat_template(
            [dict(role="user", content=_prompt(question, language, evidence))],
            tokenize=True, add_generation_prompt=True, enable_thinking=False,
            truncation=False, return_dict=False)
        metrics["input_tokens"] = len(ids)
        if len(ids) > max_input:
            metrics["status"] = "overlength"
            return result
        result["evidence"] = evidence
        text, measurements = self._decode(ids, max_new_tokens)
        metrics.update(measurements)
        if metrics["status"] != "ok":
            return result
        if text == "ABSTAIN":
            metrics["status"] = "abstained"
            return result
        labels = list(dict.fromkeys(LABEL.findall(text)))
        rest = LABEL.sub("", text)
        if (not labels or not set(labels) <= {p["citation_id"] for p in evidence}
                or not re.search(r"\w", rest) or re.search(r"\[|\]|\bABSTAIN\b|</?think>|<\|", rest, re.I)):
            metrics["status"] = "invalid_output"
            return result
        response.update(answer=text, citations=labels, abstained=False)
        return result

    def _decode(self, ids, limit):
        # Same timing and greedy decode as Task 4, with a per-call cap and no global settings edits.
        import torch
        x = torch.tensor([ids], device="cuda")
        timer = Timer()
        torch.cuda.synchronize()
        start = time.perf_counter()
        with torch.inference_mode():
            output = self.model.generate(input_ids=x, attention_mask=torch.ones_like(x),
                                         streamer=timer, do_sample=False, num_beams=1,
                                         max_new_tokens=limit, use_cache=True)
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - start
        generated = output[0, len(ids):].tolist()
        eos = self.model.generation_config.eos_token_id
        eos = eos if isinstance(eos, list) else [eos]
        text = self.tok.decode(generated, skip_special_tokens=True).strip()
        status = "ok" if text else "empty"
        if len(generated) == limit and generated[-1] not in eos:
            status = "output_limit"
        return text, dict(status=status, output_tokens=len(generated), seconds=elapsed,
                          tokens_s=len(generated)/elapsed, ttft=timer.first-start if timer.first else None)
