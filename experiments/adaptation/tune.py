"""MedQuery. CPU inspection uses meta tensors only. GPU commands are explicit."""
import argparse, json, math, os, random, re, time
from collections import Counter
import torch
from common import read, require, digest, save
from approve import verify, location
from stage_base import BASE, MODEL, SPEC, verify_metadata
from tokens import encode, get_tokenizer
from pathlib import Path
CONFIG=Path(__file__).with_name('training.json')
CFG=read(CONFIG)
require(CFG['model']==SPEC['id'] and CFG['revision']==SPEC['revision'] and
        CFG['dtype']=='bfloat16' and CFG['attention']=='sdpa' and
        CFG['micro_batch']==1 and CFG['gradient_checkpointing'] and
        1<=CFG['epochs']<=3 and CFG['gradient_accumulation']>0,'configuration')

def adapt(model):
    from peft import LoraConfig, get_peft_model
    pattern=CFG['lora']['target_modules']
    matches={name:layer for name,layer in model.named_modules() if re.fullmatch(pattern,name)}
    kinds=Counter(name.split('.')[-1] for name in matches)
    require(kinds==dict(q_proj=8,k_proj=8,v_proj=8,o_proj=8,in_proj_qkv=24,out_proj=24),'unexpected modules')
    require(all(isinstance(x,torch.nn.Linear) for x in matches.values()),'target type')
    expected=CFG['lora']['r']*sum(x.in_features+x.out_features for x in matches.values())
    model.config.use_cache=False
    model.config.text_config.use_cache=False
    model.activation_checkpointing_enable(activation_checkpointing_kwargs={'use_reentrant':False})
    model=get_peft_model(model,LoraConfig(**CFG['lora']))
    trained={k:v for k,v in model.named_parameters() if v.requires_grad}
    allowed={f'base_model.model.{n}.lora_{a}.default.weight' for n in matches for a in 'AB'}
    require(set(trained)==allowed and model.is_activation_checkpointing,'unexpected trainables')
    count=sum(t.numel() for t in trained.values())
    require(count==expected,'LoRA size')
    return model,dict(targets=kinds,trainable=count,total=sum(t.numel() for t in model.parameters()))

def inspect():
    from transformers import AutoConfig,Qwen3_5ForConditionalGeneration
    verify_metadata(MODEL,SPEC)
    config=AutoConfig.from_pretrained(MODEL,local_files_only=True,trust_remote_code=False)
    with torch.device('meta'):
        base=Qwen3_5ForConditionalGeneration(config)
        model,details=adapt(base)
    require(all(t.is_meta for t in model.parameters()),'unexpected allocation')
    return dict(**details,architecture=type(base).__name__,layers=Counter(config.text_config.layer_types))

def supervised(sample):
    ids,labels=sample
    positions=[i for i,v in enumerate(labels) if v!=-100]
    require(0<len(ids)<=CFG['max_length'] and len(ids)==len(labels) and positions and
            positions[0]>0 and all(labels[i]==ids[i] for i in positions),'causal mask')
    return [i-1 for i in positions],[labels[i] for i in positions]

def loss_sum(model,sample):
    # Project only the hidden states predicting supervised tokens, including im_end.
    pos,targets=supervised(sample)
    x=torch.tensor([sample[0]],device='cuda')
    keep=torch.tensor(pos,device=x.device)
    with torch.autocast('cuda',dtype=torch.bfloat16):
        out=model(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,
                  logits_to_keep=keep,return_dict=True)
    return torch.nn.functional.cross_entropy(out.logits[0].float(),
             torch.tensor(targets,device=x.device),reduction='sum')

def fixture(tok,length,n):
    # Synthetic alphabet exercise. No dataset reads.
    letter=tok.encode(' blue',add_special_tokens=False)
    require(len(letter)==1 and n<length-2,'fixture')
    ids=[tok.bos_token_id or tok.eos_token_id]+[letter[0]]*(length-2)+[tok.eos_token_id]
    return ids,[-100]*(length-n)+ids[-n:]

def load_base():
    from stage import verify as verify_weights
    from runtime import load
    verify_metadata(MODEL,SPEC)
    verify_weights(MODEL,SPEC)
    return load(MODEL,SPEC)

def smoke(model,tok,info):
    model.train()
    samples=[]
    for length,n in [(421,38),(841,72),(CFG['max_length'],93)]:
        model.zero_grad(set_to_none=True)
        sample=fixture(tok,length,n)
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        start=time.perf_counter()
        loss=loss_sum(model,sample)/n
        loss.backward()
        torch.cuda.synchronize()
        elapsed=time.perf_counter()-start
        params=[p for p in model.parameters() if p.requires_grad]
        require(all(p.grad is not None for p in params),'missing gradients')
        norm=torch.nn.utils.clip_grad_norm_(params,float('inf'),error_if_nonfinite=True)
        require(math.isfinite(loss.item()) and norm.item()>0,'synthetic gradients')
        samples.append(dict(tokens=length,targets=n,seconds=elapsed,loss=loss.item(),
                       peak_allocated=torch.cuda.max_memory_allocated(),
                       peak_reserved=torch.cuda.max_memory_reserved()))
    model.zero_grad(set_to_none=True)
    result=dict(**info,device=torch.cuda.get_device_name(),samples=samples,
                config=digest(CONFIG),optimizer_steps=0)
    save(BASE/'smoke.json',result,replace=True)
    print(result)

def prepare(tok,data):
    return {part:[encode(tok,r['messages'],CFG['max_length']) for r in rows]
            for part,rows in data.items()}

def train(model,sets,folder,record):
    params=[t for t in model.parameters() if t.requires_grad]
    optimizer=torch.optim.AdamW(params,lr=CFG['learning_rate'],weight_decay=0.0)
    rng=random.Random(CFG['seed'])
    acc=CFG['gradient_accumulation']
    history=[]
    started=time.perf_counter()
    for epoch in range(1,CFG['epochs']+1):
        torch.cuda.reset_peak_memory_stats()
        epoch_start=time.perf_counter()
        model.train()
        rng.shuffle(sets['train'])
        total=0.; tokens=0
        for i in range(0,len(sets['train']),acc):
            group=sets['train'][i:i+acc]
            n=sum(len(supervised(sample)[1]) for sample in group)
            optimizer.zero_grad(set_to_none=True)
            for sample in group:
                loss=loss_sum(model,sample)
                (loss/n).backward()
                total+=loss.item()
            tokens+=n
            torch.nn.utils.clip_grad_norm_(params,CFG['max_grad_norm'],error_if_nonfinite=True)
            optimizer.step()
            print(dict(epoch=epoch,update=i//acc+1,train_loss_so_far=total/tokens,
                       elapsed=time.perf_counter()-started),flush=True)
        optimizer.zero_grad(set_to_none=True)
        model.eval()
        val=sets['validation']
        with torch.no_grad():
            val_loss=sum(loss_sum(model,x).item() for x in val)/sum(len(supervised(x)[1]) for x in val)
        require(math.isfinite(val_loss),'invalid validation loss')
        dest=folder/f'epoch-{epoch}'
        model.save_pretrained(dest,safe_serialization=True,save_embedding_layers=False)
        entry=dict(epoch=epoch,train_loss=total/tokens,validation_loss=val_loss,
                   seconds=time.perf_counter()-epoch_start,elapsed=time.perf_counter()-started,
                   peak_allocated=torch.cuda.max_memory_allocated(),
                   peak_reserved=torch.cuda.max_memory_reserved(),
                   adapter=digest(dest/'adapter_model.safetensors'),config=digest(dest/'adapter_config.json'))
        history.append(entry)
        save(folder/'metrics.json',history,replace=True)
        print(entry,flush=True)
    save(folder/'selected.json',dict(**record,best=min(history,key=lambda x:x['validation_loss'])))

def run_dir(name):
    require(re.fullmatch('run-[A-Za-z0-9_-]+',name or ''),'use run-NAME')
    return BASE/name

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['inspect','smoke','train'])
    parser.add_argument('freeze',nargs='?')
    parser.add_argument('run',nargs='?')
    args=parser.parse_args()
    if args.action=='inspect':
        report=inspect()
        save(BASE/'architecture.json',report,replace=True)
        print(report)
        return
    if args.action=='train':
        frozen=location(args.freeze)
        data=verify(frozen)
        folder=run_dir(args.run)
        require(not folder.exists(),'use a new run directory')
        record=dict(freeze=args.freeze,freeze_hash=digest(frozen/'freeze.json'),settings=CFG,
                    script=digest(Path(__file__)))
    tok=get_tokenizer()
    if args.action=='train':
        sets=prepare(tok,data)
    base=load_base()
    torch.manual_seed(CFG['seed'])
    model,report=adapt(base)
    if args.action=='smoke':
        smoke(model,tok,report)
    else:
        folder.mkdir(mode=0o700)
        save(folder/'run.json',dict(**record,**report))
        train(model,sets,folder,record)

if __name__=='__main__':
    main()
