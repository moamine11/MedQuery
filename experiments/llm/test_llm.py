"""Synthetic fixtures only. No R1 access, model downloads or GPU required."""
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import benchmark as b
import evaluate as ev
import run
import runtime
import stage
from common import MODELS, read, save, digest


def fixtures():
    rows = []
    for s in b.plan():
        e = dict(chunk=s['id'],text='TEST '+s['id'],asset='abc',section='test',pages=[1],
                 language=s['source_language'])
        ok = s['answerable']
        rows.append(dict(**s,evidence=e,question='Test? '+s['id'],jurisdiction='unknown',
                         reference_facts=['TEST','42'] if ok else [],reviewer='synthetic',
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
                    run.accept_pilot(self.rows,'fake')
                for action in ('auto','export'):
                    with patch('sys.argv',['evaluate.py',action,split]):
                        ev.main()
                d = self.p/'grading'/split
                packet = read(d/'blind.json')
                for item in packet:
                    item.update(critical=False,reviewer='synthetic',scores=dict.fromkeys(ev.RUBRIC,1))
                save(d/'blind.json',packet,replace=True)
                with patch('sys.argv',['evaluate.py','graded',split]):
                    ev.main()
                self.assertNotIn('SYNTHETIC_PRIVATE',(d/'graded.md').read_text())

    def test_pilot_gate(self):
        with patch.object(run,'ROOT',self.p):
            with self.assertRaises(FileNotFoundError):
                run.accept_pilot(self.rows,'fake')


if __name__=='__main__':
    unittest.main()
