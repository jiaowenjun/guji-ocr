"""Correction found while cutting the verify crops for the real replenishment (2026-12-04): the print of @1708 is
丸 left, 弓 right (⿰丸弓), not 丸 over 弓; the head character 𢎫 U+223AB is 弓 left, 丸 right. Same index and
method as search3.py／search5.py: exact IDS matches and characters with the same expanded leaves."""
import os as _os; import sys
from collections import Counter
sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import idslib as L
U = L.unihan_table()
def leaves(t): return [t] if isinstance(t, str) else [x for c in t[1:] for x in leaves(c)]
def Xtree(t, seen):
    if isinstance(t, str):
        cp = ord(t); ts = L.IDS.get(cp)
        if cp in seen or not ts: return t
        return Xtree(ts[0], seen | {cp})
    return (t[0],) + tuple(Xtree(c, seen) for c in t[1:])
def info(cp):
    u = U.get(cp, {}); return f"{L.ustr(cp)}{chr(cp)} {L.plane(cp)} cov={L.coverage(cp)} RS={u.get('kRSUnicode','-')} KX={u.get('kKangXi','-')}"
FULL = {}
def full(cp):
    if cp not in FULL:
        ts = L.IDS.get(cp)
        FULL[cp] = Counter(L.norm_leaf(x) for x in leaves(Xtree(ts[0], frozenset([cp])))) if ts else None
    return FULL[cp]
NAMED = [0x223AB, 0x4E38, 0x5F13]
out = [f'{info(cp)} IDS={" ; ".join(L.show(t) for t in L.IDS.get(cp, [])) or "-"}' for c in NAMED for cp in [c]] + ['']
for ids in ['⿰丸弓', '⿱丸弓', '⿰弓丸', '⿱弓丸']:
    tree = L.parse_ids(ids)
    tc = Counter(L.norm_leaf(x) for x in leaves(Xtree(tree, frozenset())))
    exact = [cp for cp, ts in L.IDS.items() if any(t == tree for t in ts)]
    deep = [cp for cp, ts in L.IDS.items() if cp not in exact and full(cp) == tc]
    out.append(f'@1708 {ids}: 精确={[info(c) for c in exact]} 深层同={[info(c) for c in deep[:8]]}')
open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'ids-search', 'search6-1708.txt'), 'w').write('\n'.join(out) + '\n'); print('\n'.join(out))
