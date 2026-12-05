"""Isolated V1-style ENSIA dependency setup and pinned model verification."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from ingestion import hpc_v2

WEIGHTS_SHA = "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477"
TOKENIZER = hpc_v2.ROOT / "data/ingestion/phase5/tokenizer/tokenizer.json"
SETUP = hpc_v2.ROOT.parent / "setup"
OCR_LANGUAGES = ("ara", "eng", "fra", "spa", "osd")


def setup():
    def install_venv(name, *packages, inherit=False, before=()):
        folder = SETUP / name
        python = folder / "bin/python"
        if not python.is_file():
            flags = ["--system-site-packages"] if inherit else []
            subprocess.run([sys.executable, "-m", "venv", *flags, str(folder)], check=True)
        for args in (before, packages):
            if args:
                subprocess.run([str(python), "-m", "pip", "install", *map(str, args)], check=True)

    root = hpc_v2.ROOT
    install_venv("embedding-venv", "-r", root / "requirements-hpc.txt",
                 "numpy==1.26.4", "scipy==1.14.1", "scikit-learn==1.5.2", inherit=True)
    tools = SETUP / "ocr-tools"
    path = os.environ["PATH"]
    if not all(shutil.which(name) for name in ("tesseract", "pdftotext")):
        manager = shutil.which("mamba") or shutil.which("conda")
        if not manager:
            raise ValueError("The ENSIA kernel needs Tesseract and Poppler or a Conda/Mamba executable")
        subprocess.run([manager, "install" if (tools / "conda-meta").is_dir() else "create",
                        "-y", "-p", str(tools), "-c", "conda-forge", "tesseract", "poppler"], check=True)
    os.environ["PATH"] = f"{tools / 'bin'}:{path}"
    tess = Path(shutil.which("tesseract"))
    tessdata = SETUP / "tessdata"
    tessdata.mkdir(parents=True, exist_ok=True)
    locations = [tess.resolve().parents[1] / "share/tessdata",
                 Path("/usr/share/tesseract-ocr/5/tessdata"), Path("/usr/share/tessdata")]
    for lang in OCR_LANGUAGES:
        target = tessdata / f"{lang}.traineddata"
        if target.is_file():
            continue
        source = next((d / target.name for d in locations if (d / target.name).is_file()), None)
        partial = target.with_suffix(".partial")
        if source:
            shutil.copyfile(source, partial)
        else:
            subprocess.run(["curl", "--fail", "--location", "--retry", "2", "--max-time", "180",
                            f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/{target.name}",
                            "-o", str(partial)], check=True)
        partial.replace(target)
    adapters = root / "experiments/extraction"
    install_venv("docling-venv", "-r", adapters / "requirements-docling.txt",
                 before=("--index-url", "https://download.pytorch.org/whl/cpu",
                         "torch==2.8.0+cpu", "torchvision==0.23.0+cpu"))
    install_venv("paddle-venv", "-r", adapters / "requirements-paddle.txt")
    for name in ("docling", "paddle"):
        subprocess.run(["bash", str(adapters / f"download_{name}_models.sh")], check=True)


def verify_model(*, download):
    from ingestion.embeddings import get_model_spec, resolve_local_snapshot

    if download:
        from huggingface_hub import snapshot_download

        snapshot_download(
            repo_id=hpc_v2.MODEL, revision=hpc_v2.REVISION,
            allow_patterns=["*.json", "sentencepiece.bpe.model", "model.safetensors"],
        )
    snapshot = resolve_local_snapshot(hpc_v2.MODEL, hpc_v2.REVISION)
    if snapshot.name != hpc_v2.REVISION:
        raise ValueError("Cached model snapshot revision differs from V1")
    weights = hpc_v2.file_hash(snapshot / "model.safetensors")
    if weights != WEIGHTS_SHA:
        raise ValueError("Safetensors weights differ from the pinned V1 snapshot")
    if any(hpc_v2.file_hash(path) != hpc_v2.TOKENIZER_SHA
           for path in (snapshot / "tokenizer.json", TOKENIZER)):
        raise ValueError("Snapshot and packaged tokenizer must match the V1 tokenizer")
    return {**get_model_spec(hpc_v2.MODEL, revision=hpc_v2.REVISION),
            "model_safetensors_sha256": weights, "tokenizer_sha256": hpc_v2.TOKENIZER_SHA}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "model"))
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.action == "setup":
        setup()
    else:
        os.environ.setdefault("HF_HOME", str(hpc_v2.ROOT.parent / "hf_cache"))
        print(json.dumps(verify_model(download=not args.offline), indent=2))
