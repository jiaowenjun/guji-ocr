"""Second user correction (2026-12-04): encoded-character search for the structures the user gave for @762, @775, @1917, @1947, @2246,
@2289 and @2937 (same index and method as the survey's search3.py). Also prints the IDS records of the characters named in the discussion.
Third round (same day): @2937 is 氵 left, 八 over 口 right — the searches for it cover that form and the two it had been taken for
(沿 ⿰氵⿱几口, 𣲵 ⿰氵只); 㕣, 㳂 and 只 are added to the named characters."""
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
 762: ['⿰𠘭几', '⿱𠘭几'],
 775: ['⿰出叕', '⿰叕出'],
 1917: ['⿱𢞎心', '⿰𢞎心', '⿰忄㥯', '⿱⿰忄㥯心'],
 1947: ['⿰忄兾', '⿰忄冀', '⿰心兾', '⿰忄⿱北八'],
 2246: ['⿰口攴', '⿰口攵', '⿰口卜又', '⿰口⿱卜又'],
 2289: ['⿰各戈', '⿹戈各', '⿰夂口戈', '⿰⿱夂口戈'],
 2937: ['⿰氵⿱八口', '⿰水⿱八口', '⿰氵⿱𠂊口', '⿰氵㕣', '⿰水㕣', '⿰氵⿱口八', '⿰氵只', '⿰氵⿱几口', '⿰氵臽'],
}
NAMED = [0x20AE0, 0x2062D, 0x20B74, 0x2278E, 0x61DA, 0x618A, 0x517E, 0x5180, 0x61FB, 0x2D1C5, 0x545A, 0x22F24, 0x3ABE, 0x39B4, 0x6CBF, 0x6DCA, 0x23CB5, 0x3563, 0x81FD, 0x3CC2, 0x53EA]
out = [f'{info(cp)} IDS={" ; ".join(L.show(t) for t in L.IDS.get(cp, [])) or "-"}' for cp in NAMED] + ['']   # the characters named in the discussion
for page, idsl in targets.items():
    for ids in idsl:
        try: tree = L.parse_ids(ids)
        except Exception as e: out.append(f'@{page} {ids}: parse fail {e}'); continue
        tc = Counter(L.norm_leaf(x) for x in leaves(Xtree(tree, frozenset())))
        exact = [cp for cp, ts in L.IDS.items() if any(t == tree for t in ts)]
        deep = [cp for cp, ts in L.IDS.items() if cp not in exact and full(cp) == tc]
        out.append(f'@{page} {ids}: 精确={[info(c) for c in exact]} 深层同={[info(c) for c in deep[:8]]}')
open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'ids-search', 'search5-user.txt'), 'w').write('\n'.join(out) + '\n'); print('\n'.join(out))
