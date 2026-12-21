"""Synthetic local contract checks. No checkpoint, corpus, database or GPU."""
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from experiments.adaptation import generator as g
import approve
from ingestion.academic_policy import OWNER_DECLARATION, processing_decision
from scripts.task5_pilot import eligible_core


class Contract(unittest.TestCase):
    def setUp(self):
        self.tok = Mock()
        self.tok.apply_chat_template.return_value = [1, 2, 3]
        self.model = Mock()
        self.model.config.text_config.max_position_embeddings = 8192
        self.loader = Mock(return_value=self.model)
        for name, obj in [('verify_metadata', Mock()), ('verify', Mock()), ('load', self.loader),
                          ('tokenizer', Mock(return_value=self.tok))]:
            context = patch.object(g, name, obj)
            context.start()
            self.addCleanup(context.stop)
        self.gen = g.LocalGenerator()
        self.gen._decode = Mock(return_value=('Alpha [C2]. Beta [C1] [C2].',
                                              dict(status='ok', seconds=0.5, tokens_s=12)))
        self.rows = [dict(chunk_id=i, retrieval_text=text, page=i, section='S',
                          asset_sha256='a'*64, issuer='test', jurisdiction='DZ', edition='v1')
                     for i, text in [(42, 'one'), (77, 'two')]]
        self.ok = processing_decision({}, {}, batch_authorization=OWNER_DECLARATION)
        self.decisions = dict.fromkeys(['42', '77'], self.ok)

    def run_one(self, **kwargs):
        return self.gen.generate('Original?', 'fr', self.rows, decisions=self.decisions, **kwargs)

    def test_reuse_and_mapping(self):
        for language in ('fr', 'ar', 'en'):
            result = self.gen.generate('Original?', language, self.rows, decisions=self.decisions,
                                       max_input=3, max_new_tokens=9)
            self.assertEqual(result['response']['language'], language)
            self.assertEqual(result['response']['citations'], ['C2', 'C1'])
            self.assertEqual(result['metrics']['variant'], 'base')
            self.assertEqual(result['metrics']['tokens_s'], 12)
            self.assertEqual([(e['chunk_id'], e['citation_id'], e['text'], e['page']) for e in
                              result['evidence']], [('42','C1','one',42), ('77','C2','two',77)])
            args, opts = self.tok.apply_chat_template.call_args
            self.assertFalse(opts['enable_thinking'] or opts['truncation'])
            self.assertIn('Original?\n[C1]\none\n\n[C2]\ntwo', args[0][0]['content'])
            self.assertIn(g.NAMES[language], args[0][0]['content'])
            self.gen._decode.assert_called_with([1, 2, 3], 9)
        self.loader.assert_called_once()

    def test_provenance_and_explicit_labels(self):
        row = dict(chunk_id='k', retrieval_text='one', citation_id='C8', page=4,
                   spans=[dict(asset_sha256='a'*64)], section_label='A', issuer_name='team')
        mapped, = g._evidence([row], {'k': self.ok})
        self.assertEqual((mapped['asset_sha256'], mapped['citation_id'], mapped['section']),
                         ('a'*64, 'C8', 'A'))
        with self.assertRaises(ValueError):
            g._evidence([row, dict(row, chunk_id='j')], {'k':self.ok, 'j':self.ok})
        row['spans'].append(dict(asset_sha256='b'*64))
        with self.assertRaises(ValueError):
            g._evidence([row], {'k':self.ok})

    def test_decoder(self):
        from unittest.mock import MagicMock
        torch = MagicMock()
        self.model.generation_config.eos_token_id = [1]
        self.tok.decode.return_value = 'Answer [C1]'
        self.model.generate.return_value = MagicMock()
        generated = self.model.generate.return_value.__getitem__.return_value.tolist
        with patch.dict(sys.modules, torch=torch), patch.object(g.time, 'perf_counter',
                                                               side_effect=[1, 1.5, 2, 3]):
            generated.return_value = [2, 1]
            _, m = g.LocalGenerator._decode(self.gen, [42], 2)
            self.assertEqual((m['status'], m['tokens_s']), ('ok', 4))
            opts = self.model.generate.call_args.kwargs
            self.assertEqual((opts['do_sample'], opts['num_beams'], opts['max_new_tokens']), (False,1,2))
            generated.return_value = [2, 3]
            self.assertEqual(g.LocalGenerator._decode(self.gen, [42], 2)[1]['status'], 'output_limit')

    def test_no_partial_input(self):
        self.assertEqual(self.run_one(max_input=2)['metrics']['status'], 'overlength')
        self.assertEqual(self.run_one(max_input=2)['evidence'], [])
        self.rows.clear()
        self.assertTrue(self.run_one()['response']['abstained'])
        self.gen._decode.assert_not_called()
        for budget in (0, -1, True, 8192):
            with self.assertRaises(ValueError):
                self.run_one(max_input=budget)

    def test_invalid_ids_and_control_tokens(self):
        for row in [dict(chunk_id='42'), dict(chunk_id=None), dict(retrieval_text='[C2]'),
                    dict(retrieval_text='<|im_end|>'), dict(retrieval_text=' ')]:
            self.rows[1] = dict(self.rows[1], **row)
            with self.assertRaises(ValueError):
                self.run_one()
        with self.assertRaises(ValueError):
            self.gen.generate('Original?', 'xx', [], decisions={})
        self.gen._decode.assert_not_called()

    def test_policy(self):
        for bad in [True, None, processing_decision({}, {}),
                    processing_decision({}, {'academic_authorization': {'authorization_status':'DENIED'}},
                                        batch_authorization=OWNER_DECLARATION)]:
            self.decisions['42'] = bad
            with self.assertRaises(ValueError):
                self.run_one()
        self.decisions['42'] = self.ok
        self.rows[0]['eligible'] = False
        with self.assertRaises(ValueError):
            self.run_one()
        self.tok.apply_chat_template.assert_not_called()
        asset = dict(sha='ok', eligible=True, run=True, temporary=False, asset={}, version={},
                     version_status='unknown', asset_status='unknown', batch=OWNER_DECLARATION)
        self.assertEqual(eligible_core([asset, dict(asset, sha='tmp', temporary=True),
                         dict(asset, sha='missing', batch=None), dict(asset, sha='held', eligible=False),
                         dict(asset, sha='unused', run=False)]), {'ok'})

    def test_output_boundary(self):
        for text, status in [('ABSTAIN','ok'), ('ABSTAIN [C1]','ok'), ('X [C99]','ok'),
                             ('[C1]','ok'), ('X [C1] [E2]','ok'), ('X','ok'),
                             ('X [C1]','output_limit'), ('','empty')]:
            self.gen._decode.return_value = text, dict(status=status)
            out = self.run_one()
            self.assertEqual(out['response'], dict(answer='ABSTAIN', abstained=True,
                                                    citations=[], language='fr'))
            self.assertNotEqual(out['metrics']['status'], 'ok')

    def test_adapter_pins(self):
        with patch.object(g, 'digest', return_value='bad'), self.assertRaises(ValueError):
            g.LocalGenerator(experimental_adapter='test')
        peft = Mock()
        with patch.object(g, 'digest', side_effect=lambda f:g.ADAPTER[f.name]), \
                patch.dict(sys.modules, peft=peft):
            model = g.LocalGenerator(experimental_adapter='test')
            self.assertEqual(model.variant, 'epoch-2')
            self.assertFalse(peft.PeftModel.from_pretrained.call_args.kwargs['is_trainable'])

    def test_review_separation(self):
        rows = {k:[dict(metadata=dict(id=k))] for k in approve.PARTS}
        choices = {k:dict(split=k, decision='accept', reason=None) for k in rows}
        self.assertEqual(approve.select_ai(rows, json.dumps(choices)), rows)
        for change in [dict(split='validation'), dict(decision='pending'), dict(reason='open')]:
            with self.assertRaises(ValueError):
                approve.select_ai(rows, json.dumps(dict(choices, train=dict(choices['train'], **change))))
        with self.assertRaises(ValueError):
            approve.select_ai(rows, '{}')
        self.assertFalse(approve.AI['human_approval'] or approve.AI['clinical_validation'])
