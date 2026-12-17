"""Private local Jupyter editor. No output files in the checkout."""
import json
import os
import time
from assist import lines
from common import HERE, ROOT, read, save, require
from benchmark import validate_case, accepted
from evaluate import judgments


def update(row, edits, approve, sources=None):
    grade = 'code' in row
    fields = {'reviewer','flagged','resolution'}
    fields |= ({'critical','notes','scores'} if grade else
               {'question','jurisdiction','scope_required','visible_scope','section_note',
                'reference_facts','support_lines','numbers','missing_reason','needs_topic_check'})
    require(set(edits)<=fields,'read-only field')
    result = {**row,**edits,('approved' if grade else 'verified'):approve}
    if not grade and 'review_status' in row:
        result.pop('review_digest',None)
        result['review_status'] = 'human-reviewed' if approve else 'pending'
    if approve:
        if grade:
            judgments({row['code']:('case','blind')},[result])
        else:
            validate_case(result,sources)
    return result


def open_review(mode='draft'):
    import ipywidgets as w
    os.umask(0o077)
    grade = mode in ('test','pilot')
    require(grade or mode=='draft','mode')
    packet = ROOT/'grading'/mode/'blind.json'
    paths = [] if grade else sorted((ROOT/'review').glob('*.json'))
    rows = read(packet) if grade else [read(p) for p in paths]
    require(len(rows)==({'test':180,'pilot':18,'draft':66}[mode]),'packet incomplete')
    sources = None if grade else read(ROOT/'sources.json')
    ident,approval = ('code','approved') if grade else ('id','verified')
    queue = ROOT/'assistance'/mode/'packet.json'
    originals_path = queue.parent/'originals.json'
    if not grade and (ROOT/'assistance/final/packet.json').exists():
        queue = ROOT/'assistance/final/packet.json'
    suggestions = read(queue) if queue.exists() else {}
    if not grade and any('review_status' in r for r in rows):
        suggestions = {}
    def done(row):
        return row.get(approval) if grade else accepted(row)
    if suggestions:
        originals = read(originals_path)
        original = {item[ident]:item for item in originals}
        suggestions = {row[ident]:suggestions[row[ident]] for row in rows
                       if row[ident] in original and row['evidence']==original[row[ident]]['evidence']
                       and (not grade or row['response']==original[row[ident]]['response'])}
        if not grade:
            rank = {key:i for i,key in enumerate(read(queue))}
            pairs = sorted(zip(rows,paths),key=lambda pair:rank.get(pair[0][ident],-1))
            rows,paths = map(list,zip(*pairs))
    header,notice = w.Label(),w.Label()
    panel = w.VBox()
    index = 0
    widgets = {}
    width = w.Layout(width='100%')
    style = {'description_width':'145px'}

    def flagged(i):
        r = rows[i]
        if not done(r) and r[ident] in suggestions:
            return bool(suggestions[r[ident]]['flags'] or r.get('flagged'))
        if r.get('flagged'):
            return True
        if grade:
            return False
        return (r.get('needs_topic_check') or
                (not r['evidence']['section'] and not r.get('section_note')) or
                not r['jurisdiction'].strip() or
                (not r['answerable'] and not r['missing_reason']) or
                (r['category']=='synthesis' and len(r['reference_facts'])<2) or
                ((r['category']=='jurisdiction' or r.get('scope_required')) and
                 (not r.get('visible_scope') or any(r['visible_scope'].casefold() not in r[k].casefold() for k in ('question','jurisdiction')))) or
                sum(q['question'].strip().casefold()==r['question'].strip().casefold() for q in rows)>1)

    def render():
        r = rows[index]
        widgets.clear()
        context = [r[ident],r['language']]
        if not grade:
            context += [r['category'],r['source_language'],'answerable' if r['answerable'] else 'insufficient']
        header.value = (f"{index+1}/{len(rows)} · {' · '.join(context)} · "
                        f"{sum(bool(done(v)) for v in rows)} accepted · "
                        f"{sum(flagged(i) for i in range(len(rows)))} flagged" +
                        (' · FLAG' if flagged(index) else '') + (' · '+r.get('review_status','human-reviewed') if done(r) else ''))
        e = r['evidence']
        locator = {k:e.get(k) for k in ('title','publisher','asset','chunk','pages','section')}
        controls = []
        def area(label,value,height,locked=False):
            box = w.Textarea(description=label,value=value,rows=height,disabled=locked,
                             layout=width,style=style)
            controls.append(box)
            return box
        area('Source',json.dumps(locator,ensure_ascii=False),3,True)
        area('E1','\n'.join(f'{k}. {v}' for k,v in lines(e['text']).items()),9,True)
        ai = suggestions.get(r[ident])
        if ai:
            summary = 'human-reviewed' if done(r) else ai['status']
            area('Review queue',f"P{ai['priority']} · {summary} · "+('sample · ' if ai['sample'] else '')+', '.join(ai['flags']),2,True)
            if ai.get('previous_flags'):
                area('Previous checks',', '.join(ai['previous_flags'])+' — record your resolution below.',2,True)
            if not grade:
                area('AI concern',str(ai['concern']),2,True)
            widgets['resolution'] = area('Human resolution',r.get('resolution',''),2)
        if grade:
            for k in ('question','jurisdiction','reference_facts','numbers','expected_citations',
                      'missing_reason','response'):
                value = r[k]
                area(k,'\n'.join(value) if isinstance(value,list) else value,6 if k=='response' else 2,True)
            for k,v in r['scores'].items():
                choices = [None,0,1,2]
                if (k=='numerical' and not r['numbers']) or (k=='citation_support' and not r['expected_citations']):
                    choices.append('NA')
                widgets[k] = w.Dropdown(description=k,options=choices,value=v,style=style)
            widgets['critical'] = w.Dropdown(description='Critical error',options=[None,True,False],
                                              value=r['critical'],style=style)
            controls.extend(widgets.values())
            widgets['notes'] = area('Notes',r['notes'],2)
        else:
            area('Expected citations',', '.join(r['expected_citations']) or 'ABSTAIN',1,True)
            for k in ('question','jurisdiction','section_note','visible_scope','reference_facts','support_lines','numbers','missing_reason'):
                value = r.get(k,'')
                widgets[k] = area(k,'\n'.join(value) if isinstance(value,list) else value,
                                  4 if k=='reference_facts' else 2)
            compulsory = r['category']=='jurisdiction'
            widgets['scope_required'] = w.Dropdown(description='Scope dependent',
                options=[('Choose…',None),('Yes',True),('No',False)], style=style,
                value=True if compulsory else r.get('scope_required'),disabled=compulsory)
            controls.append(widgets['scope_required'])
            if 'needs_topic_check' in r:
                widgets['needs_topic_check'] = w.Checkbox(description='Topic unresolved',value=r['needs_topic_check'])
                controls.append(widgets['needs_topic_check'])
        widgets['reviewer'] = w.Text(description='Reviewer',value=r['reviewer'])
        widgets['flagged'] = w.Checkbox(description='Flag for follow-up',value=r.get('flagged',False))
        controls.extend([widgets['reviewer'],widgets['flagged']])
        panel.children = controls

    def persist(approve):
        values = {k:v.value for k,v in widgets.items()}
        r = rows[index]
        try:
            if grade:
                values['scores'] = {k:values.pop(k) for k in r['scores']}
            else:
                require(not (ROOT/'frozen.json').exists(),'frozen')
                for k in ('reference_facts','support_lines','numbers'):
                    values[k] = [v.strip() for v in values[k].splitlines() if v.strip()]
                if approve:
                    require(not any(j!=index and other['question'].strip().casefold()==values['question'].strip().casefold()
                                    for j,other in enumerate(rows)),'duplicate question')
            suggestion = suggestions.get(r[ident],{})
            if approve and (suggestion.get('flags') or suggestion.get('previous_flags')) and not values['resolution'].strip():
                notice.value = 'Explain how the flags were resolved before approval.'
                return
            result = update(r,values,approve,sources)
            target = packet if grade else paths[index]
            require(read(target)==(rows if grade else r),'stale')
            updated = rows.copy()
            updated[index] = result
            history = ROOT/'assistance'/mode/'history'/r[ident]
            save(history/(str(time.time_ns())+'.json'),dict(before=r,after=result))
            save(target,updated if grade else result,replace=True)
            rows[index] = result
        except (ValueError,OSError,KeyError,TypeError):
            notice.value = 'Not saved. Check fields, scope, flags, duplicates and reviewer, or reopen if file changed.'
            return
        render()
        notice.value = 'Approved' if approve else 'Draft saved · approval cleared'

    def load_ai():
        ai = suggestions.get(rows[index][ident],{})
        fields = ai.get('proposal',{}).copy()
        if not fields:
            notice.value = 'No usable suggestion. Review manually.'
            return
        if grade:
            fields.update(fields.pop('scores'))
        for key,value in fields.items():
            widgets[key].value = '\n'.join(value) if isinstance(value,list) else value
        notice.value = 'AI suggestion loaded into form only. Check every field and supporting line.'

    def move(step,condition):
        nonlocal index
        for offset in range(1,len(rows)+1):
            j = (index+step*offset)%len(rows)
            if condition(j):
                index = j
                notice.value = ''
                render()
                return
        notice.value = 'No matching cases'

    def button(label,action):
        b = w.Button(description=label,layout=w.Layout(width='120px'))
        b.on_click(lambda _:action())
        return b
    actions = w.Box([button('Previous',lambda:move(-1,lambda i:True)),
                     button('Next',lambda:move(1,lambda i:True)),
                     button('Next flagged',lambda:move(1,flagged)),
                     button('Next priority',lambda:move(1,lambda i:not done(rows[i]) and
                            suggestions.get(rows[i][ident],{}).get('priority',4)<4)),
                     button('Next pending',lambda:move(1,lambda i:not done(rows[i]))),
                     button('Load AI draft',load_ai),button('Save draft',lambda:persist(False)),
                     button('Approve',lambda:persist(True))],layout=w.Layout(flex_flow='row wrap'))
    render()
    return w.VBox([header,panel,actions,notice])


def install():
    import nbformat as nb
    os.umask(0o077)
    n = nb.v4.new_notebook()
    n.cells = [nb.v4.new_markdown_cell("""# Private Task 4 review
Use the local base Python kernel only. No external assistants, sharing or exports. Choose draft or, after blinded export, test or pilot. Save before navigating. Each fact or quantity takes one line. Enter the exact jurisdiction phrase used in the question as visible_scope when relevant. Save draft clears approval. Approve only after manual checks. Clear outputs before closing."""),
               nb.v4.new_code_cell(f"""import sys
sys.path.insert(0, {str(HERE)!r})
from review_ui import open_review
open_review('draft')""")]
    nb.validate(n)
    with (ROOT/'Review.ipynb').open('x',encoding='utf8') as out:
        nb.write(n,out)


if __name__=='__main__':
    install()
