"""Reduced random architectures, synthetic inputs. No pretrained weights."""
from unittest.mock import patch
from common import MODELS, ROOT, SETTINGS
from runtime import tokenizer, infer


def smoke(key, spec):
    import torch
    import transformers as tf
    torch.manual_seed(410)
    path = ROOT/'templates'/key
    cfg = tf.AutoConfig.from_pretrained(path, local_files_only=True)
    t = cfg.text_config
    t.num_hidden_layers = 2
    t.hidden_size = 128
    t.intermediate_size = 256
    t.num_attention_heads = 4
    t.num_key_value_heads = 2
    if key=='qwen':
        t.layer_types = ['linear_attention','full_attention']
        t.linear_num_key_heads = t.linear_num_value_heads = 2
        cfg.vision_config.depth = 1
        cfg.vision_config.out_hidden_size = 128
    if key=='ministral':
        cfg.vision_config.num_hidden_layers = 1
    if key=='gemma':
        t.layer_types = ['sliding_attention','full_attention']
    cfg._attn_implementation = 'sdpa'
    model = getattr(tf,spec['architecture'])(cfg).to('cuda',dtype=torch.bfloat16).eval()
    with patch.dict(SETTINGS,max_new_tokens=3):
        result = infer(model,tokenizer(path),dict(language='fr',question='Test?', evidence={'text':'Test 42.'}))
    assert result['output_tokens'] and result['ttft'] and result['peak_bytes']
    print(key,'synthetic generation passed')


if __name__=='__main__':
    for k,m in MODELS.items():
        smoke(k,m)
