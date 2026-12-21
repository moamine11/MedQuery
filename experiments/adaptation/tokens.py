"""Qwen supervised token boundaries. Never truncate a prompt or answer."""
from unicodedata import normalize
def nfc(t):return normalize("NFC",t)
import math,statistics,json,re
from stage_base import MODEL,SPEC,verify_metadata
from approve import BASE,drafts
from common import require
from runtime import tokenizer

def get_tokenizer():
    verify_metadata(MODEL,SPEC)
    return tokenizer(MODEL)

def encode(tok,msgs,limit=None):
    def render(messages,generate):
        return tok.apply_chat_template(messages,add_generation_prompt=generate,
            enable_thinking=False,tokenize=True,return_dict=False,truncation=False)
    prefix=render(msgs[:2],True)
    ids=render(msgs,False)
    answer=msgs[2]['content']
    def decode(x):return tok.decode(x,skip_special_tokens=False,clean_up_tokenization_spaces=False)
    text=decode(prefix)
    require(text.endswith('<|im_start|>assistant\n<think>\n\n</think>\n\n') and
            nfc(msgs[0]['content']) in nfc(text) and nfc(msgs[1]['content']) in nfc(text) and
            ids[:len(prefix)]==prefix,'non-thinking prefix or prompt mismatch')
    tail=ids[len(prefix):]
    require(tail.count(tok.eos_token_id)==1 and '<think>' not in answer,'end marker/reasoning')
    end=tail.index(tok.eos_token_id)
    require(end>0 and nfc(decode(tail[:end]))==nfc(answer) and decode(tail[end+1:])=='\n','answer round trip')
    require(tok.unk_token_id is None or tok.unk_token_id not in ids,'unknown token')
    labels=[-100]*len(prefix)+tail[:end+1]+[-100]*(len(tail)-end-1)
    require(len(labels)==len(ids) and (limit is None or len(ids)<=limit),'length')
    return ids,labels

def stats(values):
    v=sorted(values)
    return dict(n=len(v),min=v[0],median=statistics.median(v),p90=v[math.ceil(.90*len(v))-1],
                p95=v[math.ceil(.95*len(v))-1],max=v[-1],total=sum(v))

if __name__=='__main__':
    tok=get_tokenizer()
    lengths={}
    for part,data in drafts().items():
        for row in data:
            m=row['metadata']
            ids,labels=encode(tok,row['messages'])
            lengths[m['id']]=dict(split=part,language=m['question_language'],tokens=len(ids),
                target=sum(t!=-100 for t in labels))
    report={s:stats([v['tokens'] for v in lengths.values() if s=='all' or s in (v['split'],v['language'])])
        for s in ('all','train','validation','fr','ar','en')}
    report['target']=stats([v['target'] for v in lengths.values()])
    report['cap']=math.ceil(report['all']['max']/128)*128
    print(report)
    require(not (BASE/'lengths.json').exists(),'existing measurements')
    (BASE/'lengths.json').write_text(json.dumps(dict(stats=report,rows=lengths),indent=2)+'\n')
