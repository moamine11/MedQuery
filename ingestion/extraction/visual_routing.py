"""Bound visual work; retain every deferred region as a review issue."""
from .layout import valid_box
from .quality import scope_issue


def attach_visual_candidates(figures, tables, route, selected_lines, candidates, issues, profile, attempt, lang):
    # Figures have no verified relationships. Tables get VLM only when no
    # usable geometric cell proposal exists or visible extent is uncertain.
    targets = [('figure', f) for f in figures]
    targets.extend(('table', t) for t in tables if t['extent_uncertain'] or
                   not any(grid.get('cells') for grid in t['grid']['candidates']))
    if not targets and (route == 'low_detail' or
            (route in {'weak_native','suspect_overlay','garbled_native'} and not selected_lines)):
        targets.append(('unresolved', None))
    for i,(kind,item) in enumerate(targets,1):
        diag = item['diagnostics'] if item is not None else issues
        box = (item['search_bbox'] if item['extent_uncertain'] else item['bbox']) if item is not None else [0,0,1,1]
        if i > profile['vlm_max_regions']:
            scope_issue(diag,'vlm_region_budget_deferred',box)
            continue
        if not valid_box(box):
            scope_issue(diag,'vlm_invalid_region',box)
            continue
        key = f'vlm_{kind}_{i}'
        value = attempt(f'vlm_{kind}',lang,box=box,key=key)
        if value is None:
            scope_issue(diag,'vlm_region_failed',box)
            continue
        # The raw result lives in page candidates, never in selected text,
        # table grids, figure edges or normalized retrieval blocks.
        if item is not None:
            item.setdefault('vlm_candidate_keys',[]).append(key)
        scope_issue(diag,'vlm_visual_evidence_unverified',box,candidate=key,
                    parse_status=value['visual_candidate']['parse_status'])
