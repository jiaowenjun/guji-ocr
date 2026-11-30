#!/usr/bin/env python3
'''Fallback-expansion equivalence for IDS evaluation. Pure Python, no torch.

The strict string metrics stay untouched; these are extra, parallel metrics.
A leaf with a fallback decomposition is expanded recursively (cycle and depth guarded)
so a reference like ⿱宀𠈇 and a candidate like ⿱宀⿰亻㐁 get the same canonical key.
Optional same-axis flattening treats ⿳ABC as ⿱⿱ABC (and ⿲ as ⿰⿰); it is off by default.
'''
from __future__ import annotations

import argparse
import json
from pathlib import Path
import unicodedata

IDC_ARITY = {ch: (3 if ch in '⿲⿳' else 2) for ch in '⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻'}
AXIS = {'⿱': 'v', '⿳': 'v', '⿰': 'h', '⿲': 'h'}
MAX_DEPTH = 16


class _Cycle(Exception):
    '''A leaf's decomposition leads back to itself; that leaf stays atomic.'''

    def __init__(self, token):
        super().__init__(token)
        self.token = token
DEFAULT_FALLBACK = 'apps/ids-font-tools/web/public/chise-fallback.json'


def alias(token):
    '''Map a CJK Compatibility Ideograph to its unified code point; every other leaf is unchanged.

    Only these two blocks are folded. Full NFKC would also merge Kangxi and supplement radicals
    into other characters, which may not be visually equivalent components.
    '''
    if len(token) != 1:
        return token
    cp = ord(token)
    if 0xF900 <= cp <= 0xFAFF or 0x2F800 <= cp <= 0x2FA1F:
        folded = unicodedata.normalize('NFKC', token)
        return folded if len(folded) == 1 else token
    return token


def load_fallback(path):
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    return {chr(int(key, 16)): value for key, value in raw.items()}


def parse_tree(sequence):
    '''Parse one classical IDS tree into (token, children); leaves have no children.'''
    def visit(index):
        if index >= len(sequence):
            raise ValueError('Unclosed IDS')
        ch = sequence[index]
        if ch in '[]&;' or (0x2FF0 <= ord(ch) <= 0x2FFF and ch not in IDC_ARITY):
            raise ValueError('Unresolved or unsupported IDS token')
        if ch not in IDC_ARITY:
            ch = alias(ch)
        kids, index = [], index + 1
        for _ in range(IDC_ARITY.get(ch, 0)):
            kid, index = visit(index)
            kids.append(kid)
        return (ch, tuple(kids)), index
    tree, end = visit(0)
    if end != len(sequence):
        raise ValueError('More than one tree')
    return tree


def expand(node, fallback, stack=(), depth=0):
    '''Replace every leaf that has a fallback decomposition by that decomposition, recursively.'''
    token, kids = node
    if kids:
        return (token, tuple(expand(kid, fallback, stack, depth) for kid in kids))
    alternative = fallback.get(token)
    if alternative is None:
        alternative = fallback.get(alias(token))
    if token in stack:
        raise _Cycle(token)
    if alternative is None or depth >= MAX_DEPTH:
        return node
    try:
        sub = parse_tree(alternative)
    except ValueError:
        return node
    if not sub[1]:
        return node
    try:
        return expand(sub, fallback, stack + (token,), depth + 1)
    except _Cycle as cycle:
        # Only the leaf that closes the cycle turns atomic, so the canonical form is idempotent.
        if cycle.token != token:
            raise
        return node


def flatten_axes(node):
    '''Same-axis flattening: ⿱/⿳ become one v sequence, ⿰/⿲ one h sequence.'''
    token, kids = node
    if not kids:
        return node
    axis = AXIS.get(token, token)
    out = []
    for kid in map(flatten_axes, kids):
        if axis in ('v', 'h') and kid[1] and kid[0] == axis:
            out.extend(kid[1])
        else:
            out.append(kid)
    return (axis, tuple(out))


def canonical_key(sequence, fallback, flatten=False):
    '''Hashable canonical form, or None when the sequence is not one valid IDS tree.'''
    try:
        tree = expand(parse_tree(sequence), fallback)
    except ValueError:
        return None
    return flatten_axes(tree) if flatten else tree


def ambiguous_leaves(fallback):
    '''Leaves whose full expansion equals that of a different leaf (e.g. 土 and 士 both -> ⿱十一).

    Expanding such a leaf erases the difference between the two, so it would create false hits.
    Compatibility ideographs and their unified forms are one leaf, not a collision.
    '''
    groups = {}
    for leaf in fallback:
        try:
            tree = expand(parse_tree(leaf), fallback)
        except ValueError:
            continue
        if tree[1]:
            groups.setdefault(tree, set()).add(alias(leaf))
    return {leaf for members in groups.values() if len(members) > 1 for leaf in members}


def collision_safe(fallback):
    '''Fallback map without the ambiguous leaves; those leaves stay atomic when canonicalized.'''
    blocked = ambiguous_leaves(fallback)
    return {leaf: ids for leaf, ids in fallback.items() if alias(leaf) not in blocked}


def _match(a, b, fallback, flatten, depth, stack):
    '''Node-aligned equivalence of two parsed trees.

    Leaf vs leaf must be the same token. A leaf facing a structure is replaced by that leaf's own
    fallback decomposition and compared again. Group vs group needs the same operator and arity.
    Two different leaves are never made equal just because their expansions happen to coincide.
    '''
    if a == b:
        return True
    if depth >= MAX_DEPTH:
        return False
    a_leaf, b_leaf = not a[1], not b[1]
    if a_leaf and b_leaf:
        return False
    if a_leaf or b_leaf:
        leaf, other = (a, b) if a_leaf else (b, a)
        token = leaf[0]
        if token in stack:
            return False
        alternative = fallback.get(token) or fallback.get(alias(token))
        if not alternative:
            return False
        try:
            sub = parse_tree(alternative)
        except ValueError:
            return False
        if not sub[1]:
            return False
        if flatten:
            sub = flatten_axes(sub)
        return _match(sub, other, fallback, flatten, depth + 1, stack + (token,))
    if a[0] != b[0] or len(a[1]) != len(b[1]):
        return False
    return all(_match(x, y, fallback, flatten, depth, stack) for x, y in zip(a[1], b[1]))


def match_equivalent(left, right, fallback, flatten=False):
    '''Pairwise, node-aligned equivalence of two IDS strings; invalid sequences never match.'''
    try:
        a, b = parse_tree(left), parse_tree(right)
    except ValueError:
        return False
    if flatten:
        a, b = flatten_axes(a), flatten_axes(b)
    return _match(a, b, fallback, flatten, 0, ())


def equivalent(left, right, fallback, flatten=False):
    a = canonical_key(left, fallback, flatten)
    return a is not None and a == canonical_key(right, fallback, flatten)


def equivalence_hit(predictions, references, fallback, flatten=False, k=5):
    '''1-based ranks of the first strict and first equivalent hit among the top k, or None.'''
    top = list(predictions[:k])
    strict = next((i for i, p in enumerate(top, 1) if p in references), None)
    # A strict hit always counts as an equivalent hit, even if the reference cannot be parsed.
    equiv = next((i for i, p in enumerate(top, 1)
                  if p in references
                  or any(match_equivalent(ref, p, fallback, flatten) for ref in references)), None)
    return {'strict_rank': strict, 'equiv_rank': equiv,
            'top1_strict': strict == 1, 'top1_equiv': equiv == 1,
            'top5_strict': strict is not None, 'top5_equiv': equiv is not None}


def recompute(predictions_path, fallback, flatten=False, k=5):
    '''Recompute strict and equivalence Top-1/Top-5 from a reference-bearing predictions.jsonl.'''
    lines = Path(predictions_path).read_text(encoding='utf-8').splitlines()
    count = {'samples': 0, 'top1_strict': 0, 'top1_equiv': 0, 'top5_strict': 0, 'top5_equiv': 0}
    gains = []
    for line in lines:
        if not line.strip():
            continue
        row = json.loads(line)
        if not row['references']:
            continue
        candidates = [item['ids'] for item in row['candidates']]
        hit = equivalence_hit(candidates, row['references'], fallback, flatten, k)
        count['samples'] += 1
        for name in ('top1_strict', 'top1_equiv', 'top5_strict', 'top5_equiv'):
            count[name] += int(hit[name])
        if hit['equiv_rank'] is not None and hit['equiv_rank'] != hit['strict_rank']:
            gains.append({'sample_id': row['sample_id'], 'codepoint': row['codepoint'],
                          'references': row['references'], 'candidates': candidates[:k],
                          'strict_rank': hit['strict_rank'], 'equiv_rank': hit['equiv_rank']})
    total = max(count['samples'], 1)
    summary = {**count, **{name + '_rate': count[name] / total for name in count if name != 'samples'},
               'flatten_axes': flatten, 'k': k, 'gain_rows': len(gains)}
    return summary, gains


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--predictions', action='append', required=True,
                        help='predictions.jsonl with references; repeatable')
    parser.add_argument('--fallback', default=DEFAULT_FALLBACK)
    parser.add_argument('--output', required=True, help='new directory; existing ones are refused')
    parser.add_argument('--flatten-axes', action='store_true')
    args = parser.parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=False)
    fallback = load_fallback(args.fallback)
    for path in args.predictions:
        name = Path(path).parent.name
        summary, gains = recompute(path, fallback, args.flatten_axes)
        summary['source'] = str(path)
        summary['matcher'] = 'node-aligned'
        (output / (name + '.summary.json')).write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + chr(10), encoding='utf-8')
        (output / (name + '.gains.jsonl')).write_text(
            ''.join(json.dumps(row, ensure_ascii=False) + chr(10) for row in gains), encoding='utf-8')
        print(json.dumps({name: summary}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
