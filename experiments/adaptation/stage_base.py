"""Local-only Qwen checkpoint, pinned using the Task 4 inventory."""
import os
from pathlib import Path
from common import ROOT, MODELS, require
from stage import verify_metadata

BASE = ROOT.parent / "task5/prep-v1"
MODEL = Path(os.environ.get("MEDQUERY_MODEL", BASE / "model")).expanduser().resolve()
SPEC = MODELS["qwen"]
require(SPEC["revision"] == "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
        and SPEC["id"] == "Qwen/Qwen3.5-9B", "pin")
