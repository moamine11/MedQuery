"""Offline CPU tests. No checkpoint tensor loads, gradients or optimizer."""
import os,sys
os.environ['CUDA_VISIBLE_DEVICES']=''
import torch
def denied(*args,**kwargs):
    raise AssertionError('GPU access in CPU checks')
torch.cuda.is_available=lambda:False
torch.cuda._lazy_init=denied
torch.cuda.init=denied
import io,tempfile,unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from collections import Counter
import approve, compare, tune
from common import read, save, digest, require
from tokens import encode,get_tokenizer,stats,nfc
from stage_base import BASE

def architecture():
    return tune.inspect()

class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=approve.drafts()
        cls.tok=get_tokenizer()

    def test_meta(self):
        self.assertEqual(architecture()['trainable'],11796480)

    def test_review(self):
        doc=approve.REVIEW.read_text()
        self.assertEqual(approve.PAT.sub('Decision: pending',doc),approve.render(self.data))
        self.assertEqual(len(approve.PAT.findall(doc)),200)
        with self.assertRaises(ValueError):
            approve.select(self.data,approve.render(self.data))

    def test_synthetic_export(self):
        # Exercise a round trip only in a disposable directory with dummy IDs.
        def dummy(i):
            return dict(messages=[{},dict(content='Question: color?\n[E1]\nBlue'),dict(content='Blue [E1].')],
                metadata=dict(id=f'dummy{i}',task_type='test',question_language='en',
                    evidence=dict(id='E1',pages=[1],source='dummy')))
        data=dict(train=[dummy(i) for i in range(158)],validation=[dummy(i) for i in range(158,200)])
        doc=approve.render(data)
        first=doc.replace('Decision: pending','Decision: accept',1)
        with self.assertRaises(ValueError):approve.select(data,first)
        both=first.rsplit('Decision: pending',1)
        accepted='Decision: accept'.join(both).replace('Decision: pending','Decision: reject',1).replace(
            'Decision: pending','Decision: revise',1)
        for invalid in [accepted.replace('Blue','Green',1),accepted.replace('accept','yes',1)]:
            with self.assertRaises(ValueError):approve.select(data,invalid)
        with tempfile.TemporaryDirectory() as d:
            doc=Path(d)/'review.md'
            doc.write_text(accepted)
            dest=Path(d)/'frozen-test'
            with patch.object(approve,'REVIEW',doc),patch.object(approve,'BASE',Path(d)),redirect_stdout(io.StringIO()):
                with self.assertRaises(ValueError):approve.freeze(data,dest,' ')
                approve.freeze(data,dest,'UNIT_TEST_ONLY')
                with self.assertRaises(ValueError):approve.freeze(data,dest,'UNIT_TEST_ONLY')
            try:
                self.assertEqual(approve.verify(dest,data),dict(train=[dummy(0)],validation=[dummy(199)]))
                file=dest/'train.jsonl'
                file.chmod(0o600)
                file.write_text('invalid')
                with self.assertRaises(ValueError):approve.verify(dest,data)
            finally:dest.chmod(0o700)

    def test_tokens(self):
        counts=Counter()
        lengths=read(BASE/'lengths.json')
        samples={}
        for part,data in self.data.items():
            for row in data:
                msgs=row['messages']; m=row['metadata']
                sample=encode(self.tok,msgs,tune.CFG['max_length'])
                ids,labels=sample
                pos,y=tune.supervised(sample)
                self.assertEqual(y[-1],self.tok.eos_token_id)
                self.assertEqual(pos,list(range(pos[0],len(ids)-2)))
                self.assertTrue(all(v==-100 for v in labels[:pos[0]+1]))
                self.assertEqual(labels[-1],-100)
                answer=self.tok.decode(y[:-1],clean_up_tokenization_spaces=False)
                self.assertEqual(nfc(answer),nfc(msgs[-1]['content']))
                multi=isinstance(m['evidence'],list)
                if answer=='ABSTAIN':counts['multi_abstain' if multi else 'single_abstain']+=1
                else:
                    self.assertIn('[E',answer)
                    counts['cited']+=1
                counts['multi']+=int(multi)
                counts['ar']+=int(m['question_language']=='ar')
                samples[m['id']]=dict(split=part,language=m['question_language'],tokens=len(ids),target=len(y))
        self.assertEqual(counts,dict(multi_abstain=26,single_abstain=14,cited=160,multi=126,ar=80))
        self.assertEqual(samples,lengths['rows'])
        for k,values in lengths['stats'].items():
            if k=='cap':self.assertEqual(values,tune.CFG['max_length'])
            else:
                v=[r['target' if k=='target' else 'tokens'] for r in samples.values()
                   if k in ('all','target',r['language'],r['split'])]
                self.assertEqual(stats(v),values)
        with self.assertRaises(ValueError):encode(self.tok,msgs,10)

    def test_loss_equivalence(self):
        # Deterministic fake logits, no model forward or backward.
        ids=[0,1,2,3,4,5,0]; labels=[-100,-100,-100,3,4,5,-100]
        x=torch.arange(42,dtype=torch.float32).view(7,6).sin()
        pos,target=tune.supervised((ids,labels))
        ce=torch.nn.functional.cross_entropy
        torch.testing.assert_close(ce(x[pos],torch.tensor(target)),ce(x[:-1],torch.tensor(labels[1:])))
        for length,n in [(421,38),(841,72),(1024,93)]:
            a,b=tune.fixture(self.tok,length,n)
            self.assertEqual((len(a),len(tune.supervised((a,b))[1])),(length,n))

    def test_no_unapproved_training(self):
        with self.assertRaises(ValueError):
            approve.location('batch3-v1')
        with self.assertRaises(ValueError):
            approve.location('frozen-../batch3-v1')
        self.assertEqual(approve.location('frozen-v1'),BASE/'frozen-v1')

    def test_task4(self):
        tests,base,_=compare.reference()
        self.assertEqual(len(tests),60)
        self.assertEqual(sum(not r['answerable'] for r in tests),15)
        items=[(r,k,base[r['id']]) for r in tests for k in ('base','adapted')]
        report=compare.summary(items)
        self.assertEqual(report['base'],report['adapted'])
        keys,packet=compare.blind(items)
        self.assertEqual(len(keys),120)
        with self.assertRaises(ValueError):compare.judgments(keys,packet)

if __name__=='__main__':
    if sys.argv[1]=='inspect':print(architecture())
    else:
        result=unittest.main(argv=[sys.argv[0]],exit=False,verbosity=2).result
        require(result.wasSuccessful(),'unit test failure')
    require(not torch.cuda.is_initialized(),'CPU only')
