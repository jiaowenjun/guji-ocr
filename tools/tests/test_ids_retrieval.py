import unittest

from tools.train.ids_retrieval import leaf_components, make_splits, tokenize_ids


class IdsRetrievalTests(unittest.TestCase):
    def test_tokenizer_keeps_entities_atomic(self):
        self.assertEqual(tokenize_ids('⿰亻&CDP-8BF0;'), ['⿰', '亻', '&CDP-8BF0;'])

    def test_leaf_components_follow_the_ordered_tree(self):
        tree = {'operator': '⿰', 'children': [
            {'char': '亻'}, {'operator': '⿱', 'children': [{'char': '一'}, {'entity': '&CDP-X;'}]},
        ]}
        self.assertEqual(leaf_components(tree), {'亻', '一', '&CDP-X;'})

    def test_splits_keep_pages_and_codepoints_disjoint(self):
        ids = '⿰亻一'
        tree = {'operator': '⿰', 'children': [{'char': '亻'}, {'char': '一'}]}
        rows = []
        references = []
        for n in range(40):
            cp = f'U+{0x4E00 + (n % 20):04X}'
            page = 300 + (n // 4)
            rows.append({'codepoint': cp, 'source': {'page': page}, 'target_ids': [ids]})
            references.append({'codepoint': cp, 'ids_candidates': [
                {'ids': ids, 'status': 'supported_tree', 'tree': tree},
            ]})
        split = make_splits(rows, references, seed=11)
        train_pages = {row['source']['page'] for row in split['train']}
        eval_pages = {row['source']['page'] for row in split['page_eval']}
        train_cps = {row['codepoint'] for row in split['train']}
        eval_cps = {row['codepoint'] for row in split['codepoint_eval']}
        self.assertFalse(train_pages & eval_pages)
        self.assertFalse(train_cps & eval_cps)
        self.assertTrue(all(row['codepoint'] in train_cps for row in split['page_eval']))
        self.assertTrue(all(set(row['evaluation_target_ids']) == {ids}
                            for row in split['codepoint_eval']))


if __name__ == '__main__':
    unittest.main()
