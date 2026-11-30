import json
import tempfile
import unicodedata
import unittest
from pathlib import Path

from tools.eval.ids_equivalence import (alias, ambiguous_leaves, canonical_key, collision_safe, match_equivalent, equivalence_hit, equivalent, expand,
                                         parse_tree, recompute)

FALLBACK = {'𠈇': '⿰亻㐁', '𡉀': '⿱八土', '𭗼': '⿱𭗼𭗼', '甲': '乙', '丙': '⿻一&X;'}


class IDSEquivalenceTests(unittest.TestCase):
    def test_leaf_expansion_matches_both_directions(self):
        self.assertTrue(equivalent('⿱宀𠈇', '⿱宀⿰亻㐁', FALLBACK))
        self.assertTrue(equivalent('⿱宀⿰亻㐁', '⿱宀𠈇', FALLBACK))
        self.assertEqual(canonical_key('⿱宀𠈇', FALLBACK), canonical_key('⿱宀⿰亻㐁', FALLBACK))

    def test_different_structure_or_leaf_is_not_equivalent(self):
        self.assertFalse(equivalent('⿱宀𠈇', '⿱宀⿰亻因', FALLBACK))
        self.assertFalse(equivalent('⿱宀𠈇', '⿰宀𠈇', FALLBACK))
        self.assertFalse(equivalent('⿱宀𠈇', '⿱宀⿱亻㐁', FALLBACK))

    def test_chained_expansion(self):
        fallback = {'A': '⿰B𡉀', 'B': '⿱日月', '𡉀': '⿱八土'}
        self.assertTrue(equivalent('⿰A木', '⿰⿰⿱日月⿱八土木', fallback))

    def test_cycle_terminates_and_keeps_leaf_atomic(self):
        # 𭗼 -> ⿱𭗼𭗼 contains itself: the leaf stays atomic, so the key is idempotent.
        self.assertEqual(expand(parse_tree('𭗼'), FALLBACK), ('𭗼', ()))
        self.assertEqual(canonical_key('⿰亻𭗼', FALLBACK), ('⿰', (('亻', ()), ('𭗼', ()))))
        once = canonical_key('⿰亻⿱𭗼𭗼', FALLBACK)
        self.assertEqual(once, ('⿰', (('亻', ()), ('⿱', (('𭗼', ()), ('𭗼', ()))))))
        # Conservative miss: cyclic leaves are never expanded, so no false equivalence.
        self.assertFalse(equivalent('⿰亻𭗼', '⿰亻⿱𭗼𭗼', FALLBACK))

    def test_mutual_cycle_members_stay_atomic(self):
        fallback = {'P': '⿰Q木', 'Q': '⿱P日'}
        self.assertEqual(canonical_key('P', fallback), ('P', ()))
        self.assertEqual(canonical_key('Q', fallback), ('Q', ()))

    def test_single_leaf_and_unparseable_fallback_stay_atomic(self):
        self.assertEqual(canonical_key('甲', FALLBACK), ('甲', ()))
        self.assertEqual(canonical_key('丙', FALLBACK), ('丙', ()))

    def test_compatibility_ideograph_alias_only(self):
        compat, unified = chr(0x2F829), chr(0x5305)
        self.assertEqual(unicodedata.normalize('NFKC', compat), unified)
        self.assertTrue(equivalent('⿰⿸广' + compat + '刂', '⿰⿸广' + unified + '刂', FALLBACK))
        self.assertTrue(equivalent(chr(0xF900), chr(0x8C48), FALLBACK))
        # Strict hit logic is untouched: the raw strings differ, so no strict rank.
        hit = equivalence_hit(['⿰⿸广' + unified + '刂'], ['⿰⿸广' + compat + '刂'], FALLBACK)
        self.assertIsNone(hit['strict_rank'])
        self.assertEqual(hit['equiv_rank'], 1)
        # Leaves outside the two compatibility blocks are never folded.
        self.assertEqual(alias('甲'), '甲')
        self.assertEqual(alias(chr(0x2F08)), chr(0x2F08))

    def test_collision_guard_blocks_distinct_leaves_with_identical_expansion(self):
        fallback = {'土': '⿱十一', '士': '⿱十一', '𠈇': '⿰亻㐁'}
        self.assertTrue(equivalent('⿰木土', '⿰木士', fallback))  # unguarded: false hit
        self.assertEqual(ambiguous_leaves(fallback), {'土', '士'})
        safe = collision_safe(fallback)
        self.assertFalse(equivalent('⿰木土', '⿰木士', safe))
        # Conservative by design: a blocked leaf no longer matches its own expansion either.
        self.assertFalse(equivalent('⿰木土', '⿰木⿱十一', safe))
        # Unambiguous leaves still expand.
        self.assertTrue(equivalent('⿱宀𠈇', '⿱宀⿰亻㐁', safe))

    def test_compatibility_alias_is_not_a_collision(self):
        fallback = {chr(0x8C48): '⿱十一', chr(0xF900): '⿱十一'}
        self.assertEqual(ambiguous_leaves(fallback), set())

    def test_match_leaf_vs_own_expansion_both_directions(self):
        self.assertTrue(match_equivalent('⿱宀𠈇', '⿱宀⿰亻㐁', FALLBACK))
        self.assertTrue(match_equivalent('⿱宀⿰亻㐁', '⿱宀𠈇', FALLBACK))
        fallback = {'𥫠': '⿱竹廾', '𥫲': '⿱竹廾'}
        # Two leaves share an expansion, but each still matches its own decomposition.
        self.assertTrue(match_equivalent('⿰亻𥫠', '⿰亻⿱竹廾', fallback))
        self.assertTrue(match_equivalent('⿰亻𥫲', '⿰亻⿱竹廾', fallback))
        self.assertFalse(match_equivalent('⿰亻𥫠', '⿰亻𥫲', fallback))

    def test_match_never_equates_leaves_with_coincident_expansions(self):
        fallback = {'土': '⿱十一', '士': '⿱十一', '艹': '⿻十丨', '卄': '⿻十丨'}
        self.assertFalse(match_equivalent('⿰木土', '⿰木士', fallback))
        self.assertFalse(match_equivalent('⿱艹木', '⿱卄木', fallback))

    def test_match_requires_same_operator_and_arity(self):
        self.assertFalse(match_equivalent('⿱宀𠈇', '⿰宀⿰亻㐁', FALLBACK))
        self.assertFalse(match_equivalent('⿱宀𠈇', '⿱宀⿱亻㐁', FALLBACK))
        self.assertFalse(match_equivalent('⿱宀𠈇', '⿱宀⿰亻因', FALLBACK))

    def test_match_terminates_on_cycles_and_rejects_invalid(self):
        fallback = {'P': '⿰Q木', 'Q': '⿱P日'}
        self.assertFalse(match_equivalent('P', '⿰⿱⿰Q木日木', fallback))
        self.assertFalse(match_equivalent('⿰木', '⿰木', FALLBACK))
        self.assertFalse(match_equivalent('⿼木日', '⿼木日', FALLBACK))

    def test_match_folds_compatibility_ideograph(self):
        compat, unified = chr(0x2F829), chr(0x5305)
        self.assertTrue(match_equivalent('⿰⿸广' + compat + '刂', '⿰⿸广' + unified + '刂', FALLBACK))

    def test_invalid_sequences_never_match(self):
        self.assertIsNone(canonical_key('⿰木', FALLBACK))
        self.assertIsNone(canonical_key('⿼木日', FALLBACK))
        self.assertFalse(equivalent('⿰木', '⿰木', FALLBACK))

    def test_axis_flattening_is_opt_in(self):
        self.assertFalse(equivalent('⿳木日月', '⿱⿱木日月', FALLBACK))
        self.assertTrue(equivalent('⿳木日月', '⿱⿱木日月', FALLBACK, flatten=True))
        self.assertTrue(equivalent('⿲木日月', '⿰木⿰日月', FALLBACK, flatten=True))
        self.assertFalse(equivalent('⿳木日月', '⿲木日月', FALLBACK, flatten=True))

    def test_rank_and_gain(self):
        refs = ['⿱宀𠈇']
        candidates = ['⿱日西', '⿱宀陋', '⿱宀因', '⿱宀⿰亻㐁', '⿱宀低']
        hit = equivalence_hit(candidates, refs, FALLBACK)
        self.assertIsNone(hit['strict_rank'])
        self.assertEqual(hit['equiv_rank'], 4)
        self.assertFalse(hit['top1_equiv'])
        self.assertTrue(hit['top5_equiv'])
        self.assertFalse(hit['top5_strict'])
        exact = equivalence_hit(['⿱宀𠈇'], refs, FALLBACK)
        self.assertTrue(exact['top1_strict'] and exact['top1_equiv'])

    def test_equivalence_never_loses_a_strict_hit(self):
        hit = equivalence_hit(['⿱八土', '⿰木日'], ['⿰木日', '⿱八土'], FALLBACK)
        self.assertEqual(hit['strict_rank'], 1)
        self.assertEqual(hit['equiv_rank'], 1)

    def test_recompute_from_predictions_file(self):
        rows = [
            {'sample_id': 'a', 'codepoint': 'U+375B', 'references': ['⿱宀𠈇'],
             'candidates': [{'ids': x} for x in ['⿱日西', '⿱宀陋', '⿱宀因', '⿱宀⿰亻㐁', '⿱宀低']]},
            {'sample_id': 'b', 'codepoint': 'U+340D', 'references': ['⿱爫乙'],
             'candidates': [{'ids': '⿱爫乙'}]},
            {'sample_id': 'c', 'codepoint': 'U+F0000', 'references': [],
             'candidates': [{'ids': '⿰氵鑾'}]},
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'predictions.jsonl'
            path.write_text(''.join(json.dumps(r, ensure_ascii=False) + chr(10) for r in rows),
                            encoding='utf-8')
            summary, gains = recompute(path, FALLBACK)
        self.assertEqual(summary['samples'], 2)
        self.assertEqual((summary['top1_strict'], summary['top1_equiv']), (1, 1))
        self.assertEqual((summary['top5_strict'], summary['top5_equiv']), (1, 2))
        self.assertEqual([g['sample_id'] for g in gains], ['a'])
        self.assertEqual(gains[0]['equiv_rank'], 4)


if __name__ == '__main__':
    unittest.main()
