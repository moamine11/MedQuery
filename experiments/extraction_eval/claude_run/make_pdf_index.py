"""Map each source PDF's SHA-256 to its local path (needed by the other scripts).

Usage: python make_pdf_index.py path/to/pdf_folder ../local/claude_run/pdf_index.json
"""
import hashlib, json, os, sys
from pathlib import Path


def main(folder, output):
    prefix = "\\\\?\\" if os.name == "nt" else ""  # allow paths longer than 260 characters
    index = {}
    for root, _, files in os.walk(prefix + os.path.abspath(folder)):
        for name in files:
            if name.lower().endswith(".pdf"):
                path = os.path.join(root, name)
                with open(path, "rb") as stream:
                    index[hashlib.file_digest(stream, "sha256").hexdigest()] = path
    Path(output).write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(index), "PDFs indexed")


if __name__ == "__main__":
    main(*sys.argv[1:3])
