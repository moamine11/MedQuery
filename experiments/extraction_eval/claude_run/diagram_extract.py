"""Read boxes and arrows of a born-digital flowchart directly from the PDF drawing commands.

No model is used: boxes are drawn shapes that contain text, arrows are line segments
with a small filled arrowhead. Usage: python diagram_extract.py pdf_index.json
"""
import json, sys, unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parent.parent / "local" / "claude_run" / "diagrams"
PAGES = [("831a0d19", 32), ("c4b4bd4d", 29), ("bc549226", 39)]


def segments_of(drawing):
    rect = drawing["rect"]
    if "s" in drawing["type"]:
        lines = [item for item in drawing["items"] if item[0] == "l"]
        # A closed outline with an area is a box border, not a connector.
        if lines and abs(lines[0][1] - lines[-1][2]) < 2 and min(rect.width, rect.height) > 8:
            return
        for item in lines:
            yield item[1], item[2]
    elif min(rect.width, rect.height) < 2 < max(rect.width, rect.height):  # a line drawn as a thin bar
        if rect.width > rect.height:
            yield pymupdf.Point(rect.x0, rect.y0), pymupdf.Point(rect.x1, rect.y0)
        else:
            yield pymupdf.Point(rect.x0, rect.y0), pymupdf.Point(rect.x0, rect.y1)


def whole_arrow(drawing):
    """A filled shape that is shaft and head in one: return (tail, tip, head area) or None."""
    r = drawing["rect"]
    long, short = max(r.width, r.height), min(r.width, r.height)
    if drawing["type"] != "f" or not (long >= 14 and 2 <= short < 12 and long > 2.5 * short):
        return None
    points = [p for item in drawing["items"] for p in item[1:] if isinstance(p, pymupdf.Point)]
    vertical = r.height > r.width
    along, across = (lambda p: p.y, lambda p: p.x) if vertical else (lambda p: p.x, lambda p: p.y)
    low, high = (r.y0, r.y1) if vertical else (r.x0, r.x1)

    def spread(end):
        values = [across(p) for p in points if abs(along(p) - end) < 0.35 * long]
        return max(values) - min(values) if values else 0

    tip_at, tail_at = (high, low) if spread(high) >= spread(low) else (low, high)
    middle = (r.x0 + r.x1) / 2 if vertical else (r.y0 + r.y1) / 2
    point = (lambda v: pymupdf.Point(middle, v)) if vertical else (lambda v: pymupdf.Point(v, middle))
    tip = point(tip_at)
    return point(tail_at), tip, pymupdf.Rect(tip.x - 3, tip.y - 3, tip.x + 3, tip.y + 3)


def rect_gap(a, b):
    dx = max(b.x0 - a.x1, 0, a.x0 - b.x1)
    dy = max(b.y0 - a.y1, 0, a.y0 - b.y1)
    return (dx * dx + dy * dy) ** 0.5


def gap(point, rect):
    dx = max(rect.x0 - point.x, 0, point.x - rect.x1)
    dy = max(rect.y0 - point.y, 0, point.y - rect.y1)
    return (dx * dx + dy * dy) ** 0.5


def to_segment(point, a, b):
    ab, ap = b - a, point - a
    length = ab.x * ab.x + ab.y * ab.y
    t = max(0, min(1, (ap.x * ab.x + ap.y * ab.y) / length)) if length else 0
    return abs(point - (a + ab * t))


def find_boxes(page, drawings):
    words = page.get_text("words")
    candidates = []
    for d in drawings:
        r = d["rect"]
        shaped = any(item[0] in ("re", "c", "qu") for item in d["items"])
        if not shaped or r.width < 25 or r.height < 10 or r.width > page.rect.width * 0.85:
            continue
        inside = [w for w in words if r.contains(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))]
        if 0 < len(inside) <= 90:
            text = " ".join(page.get_text("text", clip=r).split())  # keeps the reading order of rotated text
            candidates.append((r, text))
    boxes = []
    for r, text in sorted(candidates, key=lambda c: c[0].get_area()):  # smallest first: drops shadows
        if not any((r & other).get_area() > 0.5 * min(r.get_area(), other.get_area()) for other, _ in boxes):
            boxes.append((r, text))
    boxes.sort(key=lambda b: (round(b[0].y0 / 8), b[0].x0))
    totals, seen, named = Counter(t for _, t in boxes), Counter(), []
    for r, text in boxes:
        seen[text] += 1
        named.append((r, f"{text}#{seen[text]}" if totals[text] > 1 else text))
    return named


def extract(page):
    drawings = page.get_drawings()
    boxes = find_boxes(page, drawings)
    segments = [s for d in drawings for s in segments_of(d)]
    heads = [d["rect"] for d in drawings
             if "f" in d["type"] and max(d["rect"].width, d["rect"].height) < 14
             and any(item[0] in ("l", "c") for item in d["items"])]
    for tail, tip, head in filter(None, map(whole_arrow, drawings)):
        segments.append((tail, tip))
        heads.append(head)
    parent = list(range(len(segments)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for i, (a, b) in enumerate(segments):
        for j, (c, d) in enumerate(segments):
            if i < j and min(to_segment(a, c, d), to_segment(b, c, d), to_segment(c, a, b), to_segment(d, a, b)) < 2.5:
                parent[root(i)] = root(j)
    groups = {}
    for i, segment in enumerate(segments):
        groups.setdefault(root(i), []).append(segment)
    # Short words outside every box are arrow labels (yes/no, positive/negative): give each to the nearest arrowhead.
    centres = [(h.tl + h.br) * 0.5 for h in heads]
    labels = {}
    for w in page.get_text("words"):
        middle = pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
        if not centres or len(w[4]) > 10 or not w[4].isalpha() or any(r.contains(middle) for r, _ in boxes):
            continue
        nearest = min(range(len(centres)), key=lambda i: abs(centres[i] - middle))
        if abs(centres[nearest] - middle) < 40:
            labels.setdefault(nearest, []).append(w[4])
    edges = {}
    for group in groups.values():
        ends = [p for segment in group for p in segment]
        touched = {name for r, name in boxes if any(gap(p, r) < 7 for p in ends)}
        targets = {}
        for number, head in enumerate(heads):
            centre = (head.tl + head.br) * 0.5
            if any(abs(centre - p) < 8 for p in ends):
                near = [(rect_gap(head, r), name) for r, name in boxes if rect_gap(head, r) < 9]
                if near:
                    targets[min(near)[1]] = " ".join(labels.get(number, []))
        if targets and not touched - set(targets):
            # A label may sit between a box and the start of its arrow: follow the arrow backwards.
            for start, end in group:
                for tail, other in ((start, end), (end, start)):
                    length = abs(tail - other)
                    if not length or any(abs(tail - (h.tl + h.br) * 0.5) < 8 for h in heads):
                        continue
                    step = (tail - other) / length
                    for distance in range(2, 40, 2):
                        reached = [name for r, name in boxes if gap(tail + step * distance, r) < 1]
                        if reached:
                            touched = touched | set(reached[:1])
                            break
        for target, label in targets.items():
            for source in touched - set(targets):
                edges[source, target] = label or edges.get((source, target), "")
    extract.labels = edges
    return boxes, sorted(edges)


def key(text):
    return "".join(unicodedata.normalize("NFKC", text).lower().replace("’", "'").split())


def main():
    index = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    reference = json.loads((OUT / "reference_edges.json").read_text(encoding="utf-8"))
    for prefix, number in PAGES:
        path = next(v for k, v in index.items() if k.startswith(prefix))
        with pymupdf.open(path) as document:
            boxes, edges = extract(document[number - 1])
        name = f"{prefix}:{number}"
        result = {"page": name, "method": "PDF drawing commands", "nodes": [n for _, n in boxes],
                  "edges": [{"from": a, "to": b, "label_on_arrow": extract.labels[a, b]} for a, b in edges],
                  "text_source": "PDF text layer", "arrow_source": "PDF drawing shapes", "human_verified": False}
        (OUT / f"{prefix}_p{number}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        line = f"{name}: {len(boxes)} boxes, {len(edges)} arrows"
        if name in reference:
            expected = {(key(a), key(b)) for a, b in reference[name]}
            found = {(key(a), key(b)) for a, b in edges}
            line += f" | correct {len(expected & found)} of {len(expected)} expected, {len(found - expected)} wrong"
            for a, b in sorted(expected - found):
                line += f"\n   missed: {a} -> {b}"
            for a, b in sorted(found - expected):
                line += f"\n   wrong: {a} -> {b}"
        else:
            line += "\n   " + "\n   ".join(f"{a[:40]} -> {b[:40]}" for a, b in edges)
        print(line)


if __name__ == "__main__":
    main()
