"""Build offline review pages for human validation. Output stays under ../local/ (private).

Usage: python build_review.py pdf_index.json
"""
import base64, csv, html, json, random, re, sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from register_pipeline import OUT, ROOT, deskew, find_grid  # noqa: E402

REVIEW = OUT / "review"
SEED = 20261220

STYLE = """body{font:14px/1.5 Segoe UI,sans-serif;margin:0;background:#f3f6f9;color:#1f2933}
header{position:sticky;top:0;background:#12304a;color:#fff;padding:10px 20px;z-index:2}
button{font:inherit;padding:6px 14px;margin-left:12px;cursor:pointer}
main{padding:16px;max-width:1500px;margin:auto}h2{margin:24px 0 8px;color:#0f7c8c}
.card{background:#fff;border:1px solid #dbe2ea;border-radius:6px;padding:12px;margin:10px 0}
.card.done{border-left:6px solid #2e8b57}img{max-width:100%;border:1px solid #dbe2ea}
label{display:inline-block;margin:6px 10px 0 0}input[type=text]{font:inherit;padding:3px 6px}
.cols{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;align-items:start}
.text{white-space:pre-wrap;direction:rtl;border:1px solid #dbe2ea;padding:8px;max-height:640px;overflow:auto}
.num{background:#ffe58a}.unit{background:#b9dcff}.latin{background:#c8f0c8}.page{outline:2px solid #c0392b}
.warn{color:#c0392b}.muted{color:#5f6c7b;font-size:12px}"""

SCRIPT = """const KEY=document.body.dataset.key;
function fields(){return [...document.querySelectorAll('[data-f]')]}
function save(){const d={};fields().forEach(e=>d[e.closest('.card').id+'|'+e.dataset.f]=e.type==='checkbox'?e.checked:e.value);
try{localStorage.setItem(KEY,JSON.stringify(d))}catch(e){}count()}
function count(){let n=0;const c=document.querySelectorAll('.card');c.forEach(k=>{const v=k.querySelector('[data-f=verdict]').value;
k.classList.toggle('done',!!v);if(v)n++});document.getElementById('n').textContent=n+' of '+c.length+' reviewed'}
function exportCsv(){const names=[...new Set(fields().map(e=>e.dataset.f))];
const q=v=>'"'+String(v??'').replace(/"/g,'""')+'"';const rows=[['id',...names].map(q).join(',')];
document.querySelectorAll('.card').forEach(k=>rows.push([k.id,...names.map(n=>{const e=k.querySelector('[data-f='+n+']');
return !e?'':e.type==='checkbox'?e.checked:e.value})].map(q).join(',')));
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\\ufeff'+rows.join('\\n')],{type:'text/csv'}));
a.download=KEY+'.csv';a.click()}
try{const d=JSON.parse(localStorage.getItem(KEY)||'{}');fields().forEach(e=>{const k=e.closest('.card').id+'|'+e.dataset.f;
if(k in d){if(e.type==='checkbox')e.checked=d[k];else e.value=d[k]}})}catch(e){}
document.addEventListener('input',save);count();"""


def page(path, key, title, intro, body):
    path.write_text(f"""<!doctype html><meta charset="utf-8"><title>{title}</title><style>{STYLE}</style>
<body data-key="{key}"><header><b>{title}</b> <span id="n"></span><button onclick="exportCsv()">Export CSV</button></header>
<main><p>{intro}</p>{body}</main><script>{SCRIPT}</script>""", encoding="utf-8")


def jpeg(image, quality=80):
    data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])[1]
    return "data:image/jpeg;base64," + base64.b64encode(data).decode()


def render(document, number, zoom):
    pix = document[number - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
    return cv2.cvtColor(rgb.copy(), cv2.COLOR_RGB2BGR)


def verdict(options):
    return ('<label>Your verdict <select data-f="verdict"><option value="">not checked</option>'
            + "".join(f"<option>{o}</option>" for o in options) + "</select></label>")


def text_input(name, label, value="", width=14):
    return f'<label>{label} <input type="text" data-f="{name}" size="{width}" value="{html.escape(value, quote=True)}"></label>'


def register_review(pdf):
    rows = list(csv.DictReader((OUT / "register_rows.csv").open(encoding="utf-8")))
    compare = {(r["physical_page"], r["grid_row"]): r
               for r in csv.DictReader((OUT / "scan_comparison.csv").open(encoding="utf-8"))}
    drugs = [r for r in rows if len(re.sub(r"[^0-9A-Za-z]", "", r["code"])) == 6 or r["row_number"].strip(" .|_-[]").isdigit()]
    result = lambda r: compare.get((r["physical_page"], r["grid_row"]), {}).get("result", "")
    conflicts = [r for r in drugs if result(r) == "CONFLICT"]
    suggested = [r for r in drugs if r["status"] == "needs_review" and result(r) == "second scan suggests a value"]
    unresolved = [r for r in drugs if r["status"] == "needs_review" and r not in suggested]
    pool = [r for r in drugs if r["physical_page"] not in {"4", "6", "7", "15"}]
    sample = random.Random(SEED).sample(pool, 40)
    groups = [("A", "Random sample: measures accuracy", sample),
              ("B", "Conflicts between the two scans", conflicts),
              ("C", "Needs review, second scan suggests a value", suggested),
              ("D", "Needs review, no suggestion", unresolved)]
    grids, body = {}, []
    with pymupdf.open(pdf) as document:
        for letter, title, group in groups:
            body.append(f"<h2>{letter}. {title} ({len(group)} rows)</h2>")
            for r in group:
                number = int(r["physical_page"])
                if number not in grids:
                    image = render(document, number, 4)
                    gray, angle = deskew(image[:, :, 2].copy())
                    ys, xs = find_grid(gray)
                    matrix = cv2.getRotationMatrix2D((gray.shape[1] / 2, gray.shape[0] / 2), angle, 1)
                    colour = cv2.warpAffine(image, matrix, gray.shape[::-1], borderValue=(255, 255, 255))
                    grids[number] = (colour, [(a, b) for a, b in zip(ys, ys[1:]) if b - a > 22], xs[-6:])
                colour, bands, xs = grids[number]
                top, bottom = bands[int(r["grid_row"])]
                crop = colour[max(top - 6, 0):bottom + 6, max(xs[0] - 6, 0):xs[-1] + 6]
                crop = cv2.resize(crop, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
                extra = compare.get((r["physical_page"], r["grid_row"]), {})
                if letter == "A":
                    strength, note = "", "Type the strength from the image. Correct the other boxes if they are wrong."
                elif letter == "B":
                    strength, note = "", f"Scan 1: {extra['first_value']} &nbsp;|&nbsp; Scan 2: {extra['second_value']}"
                else:
                    strength = ""
                    note = f"Readings: {html.escape(r['strength'])} / {html.escape(r['strength_second'])}"
                    if letter == "C":
                        note += f" &nbsp;|&nbsp; Second scan: <b>{html.escape(extra['second_value'])}</b>"
                ident = f"{letter}-p{number}-g{r['grid_row']}"
                body.append(f'<div class="card" id="{ident}"><div class="muted">{ident} · page {number}</div>'
                            f'<img src="{jpeg(crop)}"><div class="muted">{note}</div>'
                            + text_input("row_number", "Row no.", r["row_number"].strip(" .|"), 5)
                            + text_input("code", "Code", r["code"], 10) + text_input("name", "Name", r["dci"], 40)
                            + text_input("form", "Form", r["form"], 40) + text_input("strength", "Strength", strength, 22)
                            + verdict(["typed and checked", "cannot read", "not a drug row"]) + "</div>")
    page(REVIEW / "register_review.html", "register_review", "Register rows to check",
         "Work in order A, B, C, D. A and B matter most. Type what the image shows, never what you expect. "
         "Progress is kept in this browser. Export the CSV when you stop.", "".join(body))
    return {letter: len(group) for letter, _, group in groups}


def mark(text):
    """Highlight numbers, dose units, Latin words and the page number line."""
    pattern = re.compile(r"(?P<page>Page\s*\d+\s*/\s*\d*)|(?P<unit>ملغ|ملخ|مغ|مل|مكغ|وحدة|\bmg\b|\bml\b|%)"
                         r"|(?P<num>[0-9\u0660-\u0669]+(?:[.,][0-9\u0660-\u0669]+)?)|(?P<latin>[A-Za-z]{2,})")
    out, last = [], 0
    for m in pattern.finditer(text):
        out.append(html.escape(text[last:m.start()]))
        out.append(f'<span class="{m.lastgroup}">{html.escape(m.group())}</span>')
        last = m.end()
    return "".join(out) + html.escape(text[last:])


def arabic_review(pdfs):
    repairs = [json.loads(l) for l in (OUT / "arabic_repairs.jsonl").open(encoding="utf-8")]
    wanted = {(r["asset_sha256"], r["physical_page"]) for r in repairs}
    original = {}
    with (ROOT / "core" / "pages.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            p = json.loads(line)
            if (p["asset_sha256"], p["physical_page"]) in wanted:
                original[p["asset_sha256"], p["physical_page"]] = p.get("source_text") or ""
    rng = random.Random(SEED)
    strata = [("reversed, OCR", "arabic_reversed", "ocr", 14), ("broken font, OCR", "broken_font_mapping", "ocr", 5),
              ("broken font, glyph fix only", "broken_font_mapping", "glyph_fold", 3),
              ("display shapes, OCR", "arabic_presentation_forms", "ocr", 4),
              ("display shapes, glyph fix", "arabic_presentation_forms", "glyph_fold", 4)]
    chosen, seen = [], set()
    for label, flag, method, count in strata:
        group = [r for r in repairs if r["accepted"] and r["method"] == method and flag in r["flags"]
                 and (r["asset_sha256"], r["physical_page"]) not in seen]
        for r in rng.sample(group, min(count, len(group))):
            seen.add((r["asset_sha256"], r["physical_page"]))
            chosen.append((label, r))
    body = []
    numbers = lambda t: Counter(re.findall(r"\d+", t))
    for index, (label, r) in enumerate(chosen, 1):
        before = original[r["asset_sha256"], r["physical_page"]]
        with pymupdf.open(pdfs[r["asset_sha256"]]) as document:
            image = render(document, r["physical_page"], 1.6)
        lost = numbers(before) - numbers(r["text"])
        new = numbers(r["text"]) - numbers(before)
        ident = f"AR{index:02d}-{r['asset_sha256'][:8]}-p{r['physical_page']}"
        boxes = "".join(f'<label><input type="checkbox" data-f="{k}"> {v}</label>' for k, v in
                        [("drug_names", "drug-name error"), ("doses", "dose error"), ("units", "unit error"),
                         ("page_number", "page number error"), ("order", "reading-order error"), ("missing", "missing text")])
        body.append(f'<div class="card" id="{ident}"><div class="muted">{ident} · {label}</div>'
                    f'<div class="warn">Numbers only in original: {html.escape(", ".join(lost) or "none")} · '
                    f'only in repaired: {html.escape(", ".join(new) or "none")}</div><div class="cols">'
                    f'<div><b>Page image</b><br><img src="{jpeg(image, 70)}"></div>'
                    f'<div><b>Original text</b><div class="text" dir="auto">{mark(before)}</div></div>'
                    f'<div><b>Repaired text</b><div class="text">{mark(r["text"])}</div></div></div>'
                    + boxes + "<br>" + text_input("notes", "Notes", "", 90) + verdict(["pass", "fail", "unsure"]) + "</div>")
    page(REVIEW / "arabic_review.html", "arabic_review", "Arabic repaired pages to validate",
         "Yellow: numbers. Blue: units. Green: Latin words. Red box: page number. Highlights show what to check, "
         "not what is wrong. A page is validated only when you set a verdict.", "".join(body))
    return dict(Counter(label for label, _ in chosen))


def rejected_list(pdfs):
    repairs = [json.loads(l) for l in (OUT / "arabic_repairs.jsonl").open(encoding="utf-8")]
    bad = [r for r in repairs if not r["accepted"]]
    with (REVIEW / "arabic_not_replaced.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["file", "asset_sha256", "physical_page", "defects", "reason", "latin_kept", "numbers_kept"])
        for r in bad:
            writer.writerow([Path(pdfs.get(r["asset_sha256"], "")).name, r["asset_sha256"], r["physical_page"],
                             ";".join(r["flags"]), r["reason"], r["latin_kept"], r["numbers_kept"]])
    weak = Counter("latin and numbers" if r["latin_kept"] < 0.8 and r["numbers_kept"] < 0.8 else
                   "latin words" if r["latin_kept"] < 0.8 else "numbers" if r["numbers_kept"] < 0.8 else "other"
                   for r in bad)
    return len(bad), dict(weak)


def main():
    pdfs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    REVIEW.mkdir(parents=True, exist_ok=True)
    register = next(v for k, v in pdfs.items() if k.startswith("5863a6ff"))
    print("register groups", register_review(register))
    print("arabic sample", arabic_review(pdfs))
    print("not replaced", rejected_list(pdfs))


if __name__ == "__main__":
    main()
