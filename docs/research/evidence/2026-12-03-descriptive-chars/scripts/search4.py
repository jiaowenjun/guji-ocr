"""Audit pass (2026-12-04): encoded-character search for the re-read structures (same index and method as the survey's search3.py)."""
import os as _os; import sys, json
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
targets = {
 1226: ['⿰土吉', '⿱吉土'],
 897: ['⿱殿心', '⿱𣪫心', '⿰殿心', '⿰𣪫心', '⿱⿰⿱尸𠦒⿱几又心'],
 2803: ['⿱殿心', '⿱𣪫心'],
 1877: ['⿱卻心', '⿰卻心', '⿱⿰谷卩心', '⿱⿰㣇卩心'],
 2937: ['⿰氵臽', '⿰水臽', '⿰氵⿱𠂊臼', '⿰氵㕣', '⿰氵⿱𠂊口', '沿'],
 983: ['⿰日默', '⿰曰默', '⿰口默', '⿰目默', '⿰日黑犬', '⿰日黙', '⿰口黙', '⿰日𪐗'],
}
out = []
for page, idsl in targets.items():
    for ids in idsl:
        try: tree = L.parse_ids(ids)
        except Exception as e: out.append(f'@{page} {ids}: parse fail {e}'); continue
        tc = Counter(L.norm_leaf(x) for x in leaves(Xtree(tree, frozenset())))
        exact = [cp for cp, ts in L.IDS.items() if any(t == tree for t in ts)]
        deep = [cp for cp, ts in L.IDS.items() if cp not in exact and full(cp) == tc]
        out.append(f'@{page} {ids}: 精确={[info(c) for c in exact]} 深层同={[info(c) for c in deep[:8]]}')
open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'ids-search', 'search4-audit.txt'), 'w').write('\n'.join(out) + '\n'); print('\n'.join(out))
