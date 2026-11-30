import unittest
import json
import tempfile
from pathlib import Path
from PIL import Image

import torch

from tools.train.ids_generation import (BOS, EOS, PAD, IDC_ARITY, FontDataset, IDSGenerator,
    beam_decode, collate, edit_distance, grammar_mask, parse_tree, per_glyph_loss,
    sample_metrics, tree_edit_distance, valid_ids, load_data, digest)


def vocabulary():
    return {t: i for i, t in enumerate(['[PAD]', '[BOS]', '[EOS]', '[UNK]', *IDC_ARITY, '木', '日', '月'])}


class ScriptedDecoder:
    max_tokens = 8

    def __init__(self, vocab):
        self.vocab = vocab

    def decode(self, memory, tokens, last_only=True):
        out = torch.full((len(tokens), len(self.vocab)), -20.)
        # Intentionally prefer invalid early EOS and an unsupported UNK. Grammar must reject both.
        out[:, EOS] = 20
        out[:, 3] = 19
        for i, path in enumerate(tokens.tolist()):
            target = '⿰' if len(path) == 1 else '木'
            out[i, self.vocab[target]] = 18
            if len(path) > 1:
                out[i, self.vocab['日']] = 17
        return out


class IDSGenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)

    def test_grammar_nested_ternary_and_malformed(self):
        for text in ['木', '⿰木日', '⿳木日月', '⿱⿰木日月']:
            self.assertTrue(valid_ids(text))
        for text in ['', '⿰木', '木日', '⿳木日', '[UNK]', '⿰木&CDP-X;', '⿼木日']:
            self.assertFalse(valid_ids(text))

    def test_mask_reserves_space_for_eos_and_all_children(self):
        v = vocabulary()
        arities = torch.tensor([IDC_ARITY.get(t, 0) for t in v])
        allowed = grammar_mask(torch.tensor([1, 0, 2]), arities, remaining_after=2)
        self.assertTrue(allowed[0, v['木']])
        self.assertFalse(allowed[0, v['⿰']])
        self.assertFalse(allowed[0, EOS])
        self.assertEqual(allowed[1].nonzero().flatten().tolist(), [EOS])
        self.assertTrue(allowed[2, v['木']])
        self.assertFalse(allowed[:, [0, 1, 3]].any())

    def test_beam_filters_invalid_special_tokens_and_handles_completed_paths(self):
        v = vocabulary()
        candidates = beam_decode(ScriptedDecoder(v), torch.zeros(2, 1, 4), v, beam_size=3)
        self.assertEqual(len(candidates), 2)
        self.assertTrue(all(row for row in candidates))
        self.assertEqual(candidates[0][0]['ids'], '⿰木木')
        for row in candidates:
            self.assertEqual(len({c['ids'] for c in row}), len(row))
            self.assertTrue(all(valid_ids(c['ids']) and '[' not in c['ids'] for c in row))

    def test_long_operator_preference_still_finishes_within_budget(self):
        v = vocabulary()
        decoder = ScriptedDecoder(v)
        decoder.max_tokens = 4
        candidates = beam_decode(decoder, torch.zeros(1, 1, 4), v, beam_size=3)
        self.assertTrue(all(len(c['ids']) <= 3 for c in candidates[0]))
        self.assertTrue(all(valid_ids(c['ids']) for c in candidates[0]))

    def test_batched_beam_keeps_samples_and_different_tree_lengths_separate(self):
        v = vocabulary()
        class ConditionalDecoder:
            max_tokens = 8
            def decode(self, memory, tokens, last_only=True):
                logits = torch.full((len(tokens), len(v)), -100.)
                logits[:, EOS] = 10
                for i, path in enumerate(tokens):
                    second = bool(memory[i, 0, 0])
                    token = ('⿳' if second else '⿰') if len(path) == 1 else ('日' if second else '木')
                    logits[i, v[token]] = 9
                return logits
        result = beam_decode(ConditionalDecoder(), torch.tensor([[[0.]], [[1.]]]), v, beam_size=2)
        self.assertEqual([r[0]['ids'] for r in result], ['⿰木木', '⿳日日日'])

    def test_ordered_tree_distance_and_relabel(self):
        self.assertEqual(tree_edit_distance('⿰木日', '⿰木日'), 0)
        self.assertEqual(tree_edit_distance('⿰木日', '⿰木月'), 1)
        self.assertEqual(tree_edit_distance('⿰木日', '⿱木日'), 1)
        self.assertEqual(tree_edit_distance('⿰木日', '⿰日木'), 2)
        self.assertEqual(tree_edit_distance('⿱⿰木日月', '⿳木日月'), 2)
        self.assertEqual(tree_edit_distance('⿰木日', '木'), 2)
        self.assertEqual(edit_distance('⿰木日', '⿱木月'), 2)

    def test_multi_reference_match_and_unknown_denominator(self):
        v = vocabulary()
        row = {'target_ids': ['⿰木日', '⿱木月']}
        metric = sample_metrics(row, [{'ids': '⿱木月'}], {'valid': True}, v)
        self.assertEqual((metric['top1'], metric['top5'], metric['token_edit'], metric['tree_edit']), (1, 1, 0, 0))
        self.assertTrue(metric['known'])
        unknown = sample_metrics({'target_ids': ['⿰木龘']}, [{'ids': '⿰木日'}], {'valid': False}, v)
        self.assertFalse(unknown['known'])
        self.assertEqual(unknown['top1'], 0)
        self.assertEqual(unknown['raw_valid'], 0)

    def test_frozen_data_rejects_hash_changes_leakage_and_extra_vocabulary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            vocab = vocabulary()
            # 月 is removed because the one training reference does not contain it.
            vocab.pop('月')
            (root / 'vocabulary.json').write_text(json.dumps({'tokens': vocab}))
            rows = {}
            for number, (split, ids) in enumerate([('train', '⿰木日'), ('validation', '⿱木龘')]):
                image = Image.new('L', (128, 128), 255)
                image.putpixel((number, 1), 0)
                image.save(root / f'{split}.png')
                rows[split] = {'sample_id': split, 'split': split, 'split_group': split,
                               'font_plane': '0', 'codepoint': f'U+{0x4E00 + number:04X}',
                               'target_ids': [ids], 'raster_sha256': split,
                               'image': f'{split}.png', 'image_sha256': digest(root / f'{split}.png')}
            def save():
                for split, row in rows.items():
                    (root / f'{split}.jsonl').write_text(json.dumps(row) + '\n')
                manifest = {'schema': 'guji-image-ids-font-pairs/1',
                            'vocabulary_sha256': digest(root / 'vocabulary.json'),
                            'tables': {f'{split}.jsonl': {'rows': 1, 'sha256': digest(root / f'{split}.jsonl')}
                                       for split in rows}}
                (root / 'manifest.json').write_text(json.dumps(manifest))
            save()
            splits, _, identity = load_data(root, verify_images=True)
            self.assertEqual(identity['samples'], {'train': 1, 'validation': 1})
            self.assertEqual(splits['validation'][0]['target_ids'], ['⿱木龘'])
            with (root / 'train.jsonl').open('a') as stream:
                stream.write('\n')
            with self.assertRaisesRegex(ValueError, 'Frozen table changed'):
                load_data(root)
            save()
            rows['validation']['target_ids'] = rows['train']['target_ids']
            save()
            with self.assertRaisesRegex(ValueError, 'ids leakage'):
                load_data(root)
            rows['validation']['target_ids'] = ['⿱木龘']
            vocab['龘'] = len(vocab)
            (root / 'vocabulary.json').write_text(json.dumps({'tokens': vocab}))
            save()
            with self.assertRaisesRegex(ValueError, 'training labels only'):
                load_data(root)

    def test_loss_weights_each_glyph_and_ignores_padding(self):
        logits = torch.tensor([[[2., 0., 0.], [0., 0., 0.]], [[0., 0., 2.], [0., 2., 0.]]], requires_grad=True)
        targets = torch.tensor([[1, PAD], [2, 1]])
        values = torch.nn.functional.cross_entropy(logits.transpose(1, 2), targets, ignore_index=PAD, reduction='none')
        expected = (values[0, 0] + values[1].mean()) / 2
        self.assertTrue(torch.allclose(per_glyph_loss(logits, targets), expected))
        per_glyph_loss(logits, targets).backward()
        self.assertEqual(logits.grad[0, 1].abs().sum(), 0)

    def test_both_backbones_spatial_forward_backward_and_causal_mask(self):
        v = vocabulary()
        head_weights = []
        for name in ['resnet34', 'densenet121']:
            model = IDSGenerator(name, len(v), dim=32, layers=1, heads=4,
                                 max_tokens=8, pretrained=False, head_seed=42)
            head_weights.append(model.output.weight.detach().clone())
            pixels = torch.randn(2, 3, 128, 128)
            tokens = torch.tensor([[BOS, v['⿰'], v['木'], v['日']], [BOS, v['⿱'], v['日'], v['木']]])
            memory = model.encode(pixels)
            self.assertEqual(tuple(memory.shape), (2, 320, 32))
            logits = model.decode(memory, tokens)
            self.assertEqual(tuple(logits.shape), (2, 4, len(v)))
            logits.square().mean().backward()
            self.assertTrue(all(p.grad is None or torch.isfinite(p.grad).all() for p in model.parameters()))
            self.assertTrue(any(p.grad is not None and p.grad.abs().sum() > 0 for p in model.encoder.parameters()))
            model.eval()
            with torch.no_grad():
                changed = tokens.clone()
                changed[:, -1] = v['月']
                first = model.decode(memory.detach(), tokens)
                second = model.decode(memory.detach(), changed)
            self.assertTrue(torch.allclose(first[:, :-1], second[:, :-1], atol=1e-5))
        self.assertTrue(torch.equal(*head_weights))


if __name__ == '__main__':
    unittest.main()
