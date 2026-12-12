"""Experimental native two-column recommendation row candidates.

Only explicit column headings and labelled rows are accepted. This is a
candidate extractor, not a general table recognizer or clinical validator.
"""
import re

LEFT_HEADER = re.compile(r'^(?:Treatment\s+)?Intervention(?:\s+and\s+Comparator)?$', re.I)
RIGHT_HEADER = re.compile(r'^Recommendations?\b', re.I)
ROW_LABEL = re.compile(r'^((?:[IVXLCDM]+-[A-Z](?:-\d+)?|\d+(?:\.\d+)*))\.\s+\S')
STOP = re.compile(r'^(?:Table\s+\d+\b|\([A-Z]\)\s+Summary\b|Abbreviations\s*:|Footnotes?\s*:|\(continued\)\s*$)', re.I)


def reconstruct_rows(candidate):
    """Use Phase A evidence. Keep all source lines, including unmatched ones.

    No row may cross a header, an explicit stop cue, or another row label.
    Prefix fragments without a row label are deliberately not linked.
    """
    if candidate is None:
        return None
    diag = candidate['diagnostics']
    w, h = diag['corrected_size_pt']
    lines = diag['line_evidence']
    coords = {i: [v*d for v,d in zip(l['corrected_bbox'], (w,h,w,h))]
              for i,l in enumerate(lines) if l['aligned_with_dominant']}
    def text(i): return lines[i]['text'].strip()
    def x(i): return coords[i][0]
    def y(i): return coords[i][1]
    def ordered(ids): return sorted(ids, key=lambda i:(y(i), x(i), i))
    headers = []
    for i in coords:
        if not LEFT_HEADER.fullmatch(text(i)):
            continue
        rights = [j for j in coords if RIGHT_HEADER.match(text(j)) and abs(y(j)-y(i)) <= 1.5
                  and x(j)-coords[i][2] >= 8]
        if len(rights) == 1:
            headers.append((i,rights[0]))
    headers.sort(key=lambda pair:y(pair[0]))
    used, rows, rejected = set(), [], []
    for left,right in headers:
        top = max(coords[left][3],coords[right][3])
        split = x(right)-2
        # Only explicit terminal boundaries are accepted; never assign a
        # final row to a guessed end of the page.
        stops = [y(i) for i in coords if y(i)>top and STOP.match(text(i))]
        stops += [y(i) for i,j in headers if y(i)>top]
        end = min(stops,default=float('inf'))
        if end == float('inf'):
            rejected.append({'header_line_ids':[left,right],'reason':'missing_explicit_end'})
            continue
        anchors = ordered(i for i in coords if top<=y(i)<end and abs(x(i)-x(left))<=3
                          and coords[i][2]<=split and ROW_LABEL.match(text(i)))
        for n,anchor in enumerate(anchors):
            start = y(anchor)-1.5
            finish = y(anchors[n+1])-1.5 if n+1<len(anchors) else end-1.5
            ids = ordered(i for i in coords if start<=y(i)<finish and i not in (left,right))
            left_ids = [i for i in ids if coords[i][2]<=split]
            right_ids = [i for i in ids if x(i)>=split]
            label = ROW_LABEL.match(text(anchor)).group(1)
            if (not left_ids or not right_ids or anchor not in left_ids or
                len(left_ids)+len(right_ids)!=len(ids) or used.intersection(ids) or
                any(coords[i][3]>finish+1.5 for i in ids) or
                abs(y(right_ids[0])-y(anchor))>3):
                rejected.append({'row_label':label,'anchor_line_id':anchor,'reason':'ambiguous_geometry'})
                continue
            used.update(ids)
            rows.append({'row_label':label,'header_line_ids':[left,right],
                         'left_line_ids':left_ids,'right_line_ids':right_ids,
                         'relationship_status':'unverified','retrieval_eligible':False})
    # References are indices into the original verbatim line evidence.
    # No line is discarded; headers and unmatched fragments stay visible.
    return {'status':'unverified_candidates','retrieval_eligible':False,
            'rows':rows,'rejected':rejected,'header_pairs':[list(p) for p in headers],
            'unassigned_line_ids':[i for i in range(len(lines)) if i not in used],
            'assigned_characters':sum(len(lines[i]['text']) for i in used),
            'source_line_count':len(lines)}
