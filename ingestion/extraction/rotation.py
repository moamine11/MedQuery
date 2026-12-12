"""Source-preserving orientation evidence; never verifies reading order or cells."""
from collections import Counter
import math

import pymupdf


def rotate_box(box, degrees):
    """Rotate normalized displayed-page geometry clockwise into a new frame."""
    x0, y0, x1, y1 = box
    if degrees == 0:
        return list(box)
    if degrees == 90:
        return [1-y1, x0, 1-y0, x1]
    if degrees == 180:
        return [1-x1, 1-y1, 1-x0, 1-y0]
    if degrees == 270:
        return [y0, 1-x1, y1, 1-x0]
    raise ValueError('Expected cardinal clockwise rotation')


def orientation_evidence(page, *, min_characters=80, min_fraction=.8):
    """Return None for ordinary/ambiguous pages, else an unverified candidate.

    Text is verbatim and remains in parser order. All line boxes used by the
    extraction contract refer to the original displayed CropBox. The additional
    corrected frame is for future structure inference, not citation geometry.
    """
    lines, votes = [], Counter()
    matrix = page.rotation_matrix
    origin = pymupdf.Point(0, 0) * matrix
    w, h = page.rect.width, page.rect.height
    for block in page.get_text('dict', flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)['blocks']:
        for index, line in enumerate(block.get('lines', [])):
            value = ''.join(s['text'] for s in line['spans'])
            if not value.strip():
                continue
            direction = pymupdf.Point(*line['dir']) * matrix - origin
            length = math.hypot(direction.x, direction.y)
            if not length:
                continue
            dx, dy = direction.x/length, direction.y/length
            best, dot = max(((angle, dx*x + dy*y) for angle,x,y in
                             [(0,1,0),(90,0,-1),(180,-1,0),(270,0,1)]), key=lambda p:p[1])
            correction = best if dot >= .985 else None
            # Include oblique text in the denominator so ambiguous pages abstain.
            votes[correction] += len(value.strip())
            rect = pymupdf.Rect(line['bbox']) * matrix
            box = [max(0., min(1., v/d)) for v,d in zip(rect,(w,h,w,h))]
            if not (box[0] < box[2] and box[1] < box[3]):
                continue
            lines.append({'text':value, 'bbox':box, 'block':block['number'],
                          'line':index, 'direction_display':[dx,dy],
                          'line_correction_clockwise':correction})
    total = sum(votes.values())
    if not total:
        return None
    correction, count = votes.most_common(1)[0]
    if correction not in (90,180,270) or count < min_characters or count/total < min_fraction:
        return None
    for line in lines:
        line['corrected_bbox'] = rotate_box(line['bbox'], correction)
        line['aligned_with_dominant'] = line['line_correction_clockwise'] == correction
    aligned = [line for line in lines if line['aligned_with_dominant']]
    if not aligned:
        return None
    return {
        'source_text':'\n'.join(line['text'] for line in lines),
        'lines':[[{'text':line['text'], 'bbox':line['bbox']}] for line in lines],
        'tables':[], 'headings':[], 'flowchart_edges':[],
        'diagnostics':{
            'status':'unverified_candidate', 'retrieval_eligible':False,
            'clockwise_correction':correction, 'metadata_rotation':page.rotation,
            'dominant_fraction':count/total, 'voting_characters':total,
            'aligned_characters':sum(len(line['text']) for line in aligned),
            'original_size_pt':[w,h],
            'corrected_size_pt':[h,w] if correction in (90,270) else [w,h],
            'original_frame':'displayed-cropbox-normalized-top-left',
            'corrected_frame':'rotated-normalized-top-left-not-for-citations',
            'reading_order_verified':False, 'cell_relationships_verified':False,
            'line_evidence':lines,
        },
    }
