"""Synthetic fixtures only. No R1 access, model downloads or GPU required."""
import tempfile
import json
import triage
import assist
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import benchmark as b
import evaluate as ev
import run
import runtime
import stage
import review_ui as ui
from common import MODELS, read, save, digest


def fixtures():
    rows = []
    for s in b.plan():
        e = dict(chunk=s['id'],text='TEST '+s['id'],asset='abc',section='test',pages=[1],
                 language=s['source_language'])
        ok = s['answerable']
        rows.append(dict(**s,evidence=e,question='Test? '+s['id'],visible_scope='Test',jurisdiction='Test',scope_required=s['category']=='jurisdiction',
                         reference_facts=['TEST','42'] if ok else [],support_lines=['1','1'] if ok else [],reviewer='synthetic',
                         expected_citations=['E1'] if ok else [],verified=True,
                         numbers=['42 mg'] if s['category']=='numeric' else [],
                         missing_reason='' if ok else 'missing'))
    return rows


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.rows = fixtures()
        self.sources = {s['id']:s['evidence'] for s in self.rows}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)

    def test_layout(self):
        b.validate(self.rows,self.sources)
        for lang in b.LANG:
            counts = Counter((s['split'],s['answerable']) for s in self.rows if s['language']==lang)
            self.assertEqual(counts,{('test',True):15,('test',False):5,('pilot',True):1,('pilot',False):1})
            self.assertTrue(any(s['source_language']!=lang and s['language']==lang for s in self.rows))

    def test_ai_acceptance(self):
        r = dict(self.rows[0],review_status='AI-reviewed',verified=False,reviewer='',
                 ai_reviewer='synthetic',review_method='direct semantic review',
                 resolution='synthetic reason',material_uncertainty=False)
        r['review_digest'] = b.review_digest(r)
        b.validate_case(r,self.sources)
        self.assertFalse(b.accepted(dict(r,question='changed')))
        for fields in [dict(verified=True),dict(material_uncertainty=True),
                       dict(adjudication_required=True),dict(review_method='programmatic')]:
            changed = dict(r,**fields)
            changed['review_digest'] = b.review_digest(changed)
            self.assertFalse(b.accepted(changed))
        self.assertTrue(b.supported('1-2',{'1':'a','2':'b'}))
        self.assertFalse(b.supported('2-1',{'1':'a','2':'b'}))
        self.assertFalse(b.supported('1-3',{'1':'a','2':'b'}))

    def test_fail_closed(self):
        for i,key,v in [(0,'verified',False),(0,'jurisdiction',''),(0,'expected_citations',[]),
                        (0,'question',self.rows[1]['question']),(1,'reference_facts',['a']),
                        (3,'numbers',[]),(15,'missing_reason',''),(0,'id','other')]:
            rows = fixtures()
            rows[i][key] = v
            with self.assertRaises(ValueError):
                b.validate(rows,self.sources)

    def test_seal(self):
        with patch.object(b,'ROOT',self.p),patch.object(b,'records',return_value=self.sources.values()),patch.object(run,'preflight'):
            for r in self.rows:
                save(self.p/'review'/(r['id']+'.json'),r)
            save(self.p/'sources.json',self.sources)
            b.freeze()
            self.assertEqual(len(b.frozen()[0]),66)
            (self.p/'frozen.json').write_text('{}')
            with self.assertRaises(ValueError):
                b.frozen()

    def test_overlength(self):
        class Tokenizer:
            def apply_chat_template(self,*a,**kw):
                assert not kw['truncation'] and not kw['enable_thinking']
                return [1]*4097
        self.assertEqual(runtime.infer(None,Tokenizer(),self.rows[0])['status'],'overlength')
        self.assertNotIn('synthetic',runtime.prompt(self.rows[0]))
        self.assertNotIn('ABSTAIN.',runtime.prompt(self.rows[0]).split('Question:')[1])

    def test_resume(self):
        meta = dict(run_id='xyz')
        def fail(r):
            raise RuntimeError('secret')
        with self.assertRaises(RuntimeError):
            run.checkpointed(self.p,meta,self.rows[:1],fail)
        self.assertNotIn('secret',(self.p/'T-fr-01.json').read_text())
        calls = []
        run.checkpointed(self.p,meta,self.rows[:2],lambda r:calls.append(1) or dict(status='ok'))
        self.assertEqual(calls,[1])
        with self.assertRaises(ValueError):
            run.checkpointed(self.p,dict(run_id='abc'),self.rows[:2],fail)

    def test_checkpoint_integrity(self):
        p = self.p/'x'
        p.write_text('abc')
        spec = dict(weights={'x':3},sha256={'x':digest(p)})
        stage.verify(self.p,spec)
        p.write_text('xyz')
        with self.assertRaises(ValueError):
            stage.verify(self.p,spec)

    def test_metrics(self):
        s = self.rows[3]
        good = ev.automated(s,dict(status='ok',output='٤٢ mg [E1]'))
        self.assertTrue(good['citation_exact'] and good['number_match'])
        bad = ev.automated(s,dict(status='ok',output='142 mg [E2]'))
        self.assertFalse(bad['number_match'] or bad['citation_exact'])
        self.assertTrue(bad['bad_label'])
        self.assertTrue(ev.automated(self.rows[15],dict(status='ok',output='ABSTAIN'))['abstain_recall'])

    def test_blind_report(self):
        items = [(r,k,dict(status='ok',output='SYNTHETIC_PRIVATE',seconds=1,input_tokens=10,
                           output_tokens=2,ttft=.1,tokens_s=2,peak_bytes=1024))
                 for r in self.rows if r['split']=='test' for k in MODELS]
        keys,packet = ev.blind(items)
        self.assertEqual(len(keys),180)
        self.assertNotIn('model',packet[0])
        with self.assertRaises(ValueError):
            ev.judgments(keys,packet)
        for p in packet:
            p.update(critical=False,reviewer='anon',scores=dict.fromkeys(ev.RUBRIC,2))
        human = ev.judgments(keys,packet)
        report = ev.report(items,human,[dict(model=m,run_id='a',seal='b',git='c') for m in MODELS.values()])
        self.assertIn('human faithfulness',report)
        self.assertNotIn('SYNTHETIC_PRIVATE',report)

    def test_staging_blocked(self):
        with patch.object(b,'ROOT',self.p),patch('huggingface_hub.snapshot_download') as download:
            with self.assertRaises(FileNotFoundError):
                stage.stage('qwen',True)
            download.assert_not_called()

    def test_synthetic_pipeline(self):
        with patch.object(run,'ROOT',self.p),patch.object(ev,'ROOT',self.p),patch.object(ev,'frozen',return_value=(self.rows,'fake')):
            for split in ('pilot','test'):
                for k,m in MODELS.items():
                    meta = dict(run_id=split+k,seal='fake',model=m,git='fixed',environment='locked',
                                split=split,settings=runtime.SETTINGS)
                    cases = [r for r in self.rows if r['split']==split]
                    run.checkpointed(run.directory(k,split),meta,cases,
                                     lambda c:dict(status='ok',output='SYNTHETIC_PRIVATE',seconds=1,
                                                   input_tokens=5,output_tokens=2,ttft=.1,tokens_s=2,peak_bytes=10))
                if split=='pilot':
                    for key in MODELS:
                        run.accept_pilot(self.rows,'fake',key)
                for action in ('auto','export'):
                    with patch('sys.argv',['evaluate.py',action,split]):
                        ev.main()
                d = self.p/'grading'/split
                packet = read(d/'blind.json')
                base = self.p/'assistance'/split
                save(base/'originals.json',packet)
                save(base/'manifest.json',dict(run_id='a',input_sha256=digest(base/'originals.json')))
                for item in packet:
                    grade = dict(scores=dict.fromkeys(ev.RUBRIC,1),critical=False,uncertain=False,notes='OK')
                    save(base/'raw'/(item['code']+'.json'),dict(run_id='a',complete=True,text=json.dumps(grade)))
                with patch.object(triage,'BASE',base.parent):
                    triage.build(split)
                with patch('sys.argv',['evaluate.py','ai',split]):
                    ev.main()
                self.assertIn('AI correctness',(d/'ai.md').read_text())
                self.assertNotIn('SYNTHETIC_PRIVATE',(d/'ai.md').read_text())
                for item in packet:
                    item.update(critical=False,reviewer='synthetic',scores=dict.fromkeys(ev.RUBRIC,1))
                save(d/'blind.json',packet,replace=True)
                with patch('sys.argv',['evaluate.py','graded',split]):
                    ev.main()
                self.assertNotIn('SYNTHETIC_PRIVATE',(d/'graded.md').read_text())

    def test_independent_pilot(self):
        key = 'qwen'
        meta = dict(run_id='pilot',seal='s',git='commit',model=MODELS[key],split='pilot',
                    settings=runtime.SETTINGS,environment='locked')
        full = dict(meta,run_id='full',split='test')
        with patch.object(run,'ROOT',self.p):
            d = run.directory(key,'pilot')
            pilot = [r for r in self.rows if r['split']=='pilot']
            run.checkpointed(d,meta,pilot,lambda r:dict(status='ok'))
            with self.assertRaises(FileNotFoundError):
                run.check_gate(self.rows,'s',key,full)
            run.accept_pilot(self.rows,'s',key)
            run.check_gate(self.rows,'s',key,full)
            with self.assertRaises(FileNotFoundError):
                run.check_gate(self.rows,'s','gemma',full)
            with self.assertRaises(ValueError):
                run.check_gate(self.rows,'s',key,dict(full,git='changed'))
            path = d/(pilot[0]['id']+'.json')
            save(path,dict(read(path),output='changed'),replace=True)
            with self.assertRaises(ValueError):
                run.check_gate(self.rows,'s',key,full)

    def test_review_scope_and_flags(self):
        r = self.rows[5]
        self.assertEqual(r['category'],'jurisdiction')
        for edit in ({'visible_scope':''},{'question':'Where?'},{'flagged':True},
                     {'scope_required':False},{'jurisdiction':'other'}):
            with self.assertRaises(ValueError):
                ui.update(r,edit,True,self.sources)
        draft = ui.update(r,{'flagged':True},False,self.sources)
        self.assertFalse(draft['verified'])
        final = ui.update(draft,{'flagged':False},True,self.sources)
        self.assertIn(final['visible_scope'],runtime.prompt(final))
        with self.assertRaises(ValueError):
            ui.update(r,{'evidence':{}},True,self.sources)

    def test_blind_approval(self):
        keys,packet = ev.blind([(self.rows[0],'gemma',{'output':'sample'})])
        edits = dict(scores=dict.fromkeys(ev.RUBRIC,2),critical=False,reviewer='anon')
        draft = ui.update(packet[0],edits,False)
        with self.assertRaises(ValueError):
            ev.judgments(keys,[draft])
        self.assertTrue(ev.judgments(keys,[ui.update(draft,{},True)]))
        with self.assertRaises(ValueError):
            ui.update(draft,{'flagged':True},True)

    def test_fact_provenance_and_ai_flags(self):
        r = self.rows[3]
        r['evidence']['text'] = 'Test 42 mg. Another sentence.'
        candidate = dict(question='Quelle quantité est indiquée ?',facts=[dict(fact='42 mg',line=1)],
                         answerable=True,scope='',numbers=['42 mg'],missing_reason='',concern='')
        def check():
            return triage.assess(r,dict(complete=True,text=json.dumps(candidate)))
        clean = check()
        self.assertEqual(clean['support'],['Test 42 mg.'])
        self.assertFalse(clean['flags'])
        self.assertNotIn('verified',clean['proposal'])
        candidate['facts'][0]['line'] = 2
        self.assertIn('unsupported number',check()['flags'])
        candidate['facts'][0]['line'] = 3
        self.assertIn('support',check()['flags'])
        with self.assertRaises(ValueError):
            b.validate_case(dict(r,support_lines=[]),self.sources)
        with self.assertRaises(ValueError):
            b.validate_case(dict(r,support_lines=['3','1']),self.sources)

    def test_ai_grading_boundary(self):
        keys,packet = ev.blind([(self.rows[0],'gemma',{'output':'test'})])
        r = packet[0]
        r['reviewer'] = 'secret'
        text = json.dumps(assist.messages(r))
        self.assertFalse(any(t in text for t in ['secret','gemma','B001']))
        a = dict(scores=dict.fromkeys(ev.RUBRIC,2),critical=True,uncertain=False,notes='test')
        result = triage.assess(r,dict(complete=True,text=json.dumps(a)))
        self.assertTrue(result['flags'])
        self.assertNotIn('approved',result['proposal'])
        self.assertIn('invalid response',triage.assess(r,dict(complete=True,text='bad'))['flags'])

    def test_pilot_gate(self):
        with patch.object(run,'ROOT',self.p):
            with self.assertRaises(FileNotFoundError):
                run.accept_pilot(self.rows,'fake','qwen')


if __name__=='__main__':
    unittest.main()
