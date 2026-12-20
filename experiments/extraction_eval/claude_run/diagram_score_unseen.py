"""Score the extractor on flowcharts it was not built on. Usage: python diagram_score_unseen.py pdf_index.json"""
import json, sys
from pathlib import Path

import pymupdf

from diagram_extract import OUT, extract, key


def matches(token, name):
    word, _, number = token.partition("#")
    word, _, excluded = word.partition("~")
    text, _, got = key(name).partition("#")
    return key(word) in text and not (excluded and key(excluded) in text) and (not number or number == got)


def main():
    index = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    reference = json.loads((OUT / "reference_unseen.json").read_text(encoding="utf-8"))
    total = [0, 0, 0]
    for page_name, expected in reference.items():
        prefix, number = page_name.split(":")
        path = next(v for k, v in index.items() if k.startswith(prefix))
        with pymupdf.open(path) as document:
            boxes, edges = extract(document[int(number) - 1])
        found = sum(any(matches(a, x) and matches(b, y) for x, y in edges) for a, b in expected)
        wrong = [(x, y) for x, y in edges if not any(matches(a, x) and matches(b, y) for a, b in expected)]
        print(f"{page_name}: {len(boxes)} boxes | correct {found} of {len(expected)}, {len(wrong)} wrong")
        for x, y in wrong[:6]:
            print(f"   wrong: {x[:45]} -> {y[:45]}")
        total[0] += found
        total[1] += len(expected)
        total[2] += len(wrong)
    print(f"TOTAL correct {total[0]} of {total[1]}, wrong {total[2]}")


if __name__ == "__main__":
    main()
