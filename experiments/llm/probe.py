"""Offline synthetic prompt, meta parameter and adapter compatibility checks."""
from common import MODELS, ROOT
from runtime import tokenizer, encode


def check(key,spec):
    import torch
    import transformers as tf
    from accelerate import init_empty_weights
    from peft import LoraConfig, get_peft_model
    path = ROOT/'templates'/key
    tok = tokenizer(path)
    sizes = [len(encode(tok,dict(language=lang,question='Test?', evidence={'text':'ABC 42'})))
             for lang in ('en','fr','ar')]
    cfg = tf.AutoConfig.from_pretrained(path, local_files_only=True)
    with init_empty_weights():
        model = getattr(tf,spec['architecture'])(cfg)
        targets = [n for n,m in model.named_modules() if 'language_model' in n
                   and n.endswith(('.q_proj','.v_proj')) and isinstance(m,torch.nn.Linear)]
        assert targets
        adapted = get_peft_model(model,LoraConfig(target_modules=targets,r=2))
        assert any('lora_A' in n for n,p in adapted.named_parameters())
    print(key,type(tok).__name__,sizes,len(targets))


if __name__=='__main__':
    for name,model in MODELS.items():
        check(name,model)
