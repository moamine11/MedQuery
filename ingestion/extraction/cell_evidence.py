"""Experimental source-bound cell OCR comparison; no clinical assertions."""
import math
import unicodedata


def valid(box):
    return (isinstance(box, (list, tuple)) and len(box) == 4
            and all(isinstance(v, (int, float)) and math.isfinite(v) for v in box)
            and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)


def overlap(a, b):
    return max(0., min(a[2], b[2])-max(a[0], b[0])) * max(0., min(a[3], b[3])-max(a[1], b[1]))


def text_key(text):
    # Do not fold units, case, digits, punctuation, or OCR confusions.
    return ' '.join(unicodedata.normalize('NFC', text).split())


def compare_grid(table, candidates):
    cells = table.get('cells', [])
    ids = [c['cell_key'] for c in cells]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate cell keys in one candidate grid')
    rows = [{**c, 'engine_evidence': {}, 'relationship_status':'unverified',
             'retrieval_eligible':False} for c in cells]
    unassigned = {}
    for engine in ('tesseract', 'paddle', 'native', 'surya'):
        if engine not in candidates:
            continue
        assigned = [[] for _ in cells]
        withheld = []
        ambiguous = set()
        for li,line in enumerate(candidates[engine].get('lines', [])):
            for wi,word in enumerate(line):
                box = word.get('bbox')
                if not valid(box) or not word.get('text','').strip():
                    continue
                if not overlap(box, table['bbox']):
                    continue
                area = (box[2]-box[0])*(box[3]-box[1])
                scores = [(overlap(box,c['bbox'])/area,i) for i,c in enumerate(cells) if valid(c.get('bbox'))]
                scores = sorted((s,i) for s,i in scores if s>0)[::-1]
                evidence = {'line_index':li,'word_index':wi,'text':word['text'],'bbox':box}
                # One clear owner: do not split a word, guess an adjacent
                # cell, or extend source cell boxes to improve agreement.
                if not scores or scores[0][0]<.65 or any(s>=.20 for s,i in scores[1:]):
                    withheld.append(evidence)
                    ambiguous.update(i for s,i in scores if s>=.20)
                    continue
                assigned[scores[0][1]].append({**evidence,'word_overlap_fraction':scores[0][0]})
        unassigned[engine] = withheld
        for i, words in enumerate(assigned):
            # Keep engine sequence, not an invented left-to-right Arabic order.
            value = ' '.join(w['text'] for w in words)
            base = text_key(cells[i].get('text',''))
            observed = text_key(value)
            status = ('ambiguous_geometry' if i in ambiguous else 'missing' if not observed
                      else 'exact_text_agreement' if base and observed==base else 'text_disagreement')
            rows[i]['engine_evidence'][engine] = {'status':status,'text':value,'words':words}
    for row in rows:
        evidence = row['engine_evidence']
        pixel = [evidence[e]['status'] for e in ('tesseract','paddle') if e in evidence]
        # Agreement is NOT verification. Native and Docling may share the
        # same underlying text; even separate OCR engines can share errors.
        row['comparison_status'] = ('no_pixel_evidence' if not pixel or all(x=='missing' for x in pixel)
            else 'pixel_conflict_or_ambiguity' if any(x in ('text_disagreement','ambiguous_geometry') for x in pixel)
            else 'two_pixel_engines_agree' if pixel.count('exact_text_agreement')==2
            else 'one_pixel_engine_agrees' if 'exact_text_agreement' in pixel else 'no_pixel_evidence')
    return {'status':'unverified_candidates','retrieval_eligible':False,
            'cells':rows,'unassigned_words':unassigned}
