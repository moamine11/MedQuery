"""Private workspace and sanitized CLI boundary."""
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('MEDQUERY_PRIVATE', Path.home() / 'MedQuery-private')).expanduser().resolve() / 'task4'
ZIP = ROOT.parent / 'R1/medquery_final_corpus.zip'
R1 = '2f39d51b2ff2187762e0ac46bf42e1280d208189e33cbddb4e15f8f9f85c2f54'
MODELS = json.loads((HERE / 'configs/models.json').read_text())
SETTINGS = json.loads((HERE / 'configs/run.json').read_text())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def save(path, value, replace=False):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not replace:
        require(not path.exists(), 'exists')
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf8')
    tmp.replace(path)


def cli(main):
    os.umask(0o077)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        main()
    except Exception as exc:
        # Never forward a library exception containing data to notebook output.
        print('Stopped:', type(exc).__name__, file=sys.stderr)
        sys.exit(1)
