import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json
sys.path.insert(0,WORK)
import idslib as L
from collections import Counter
U=L.unihan_table()
print('index size',len(L.IDS))
def leaves(t): return [t] if isinstance(t,str) else [x for c in t[1:] for x in leaves(c)]
def Xtree(t,seen):
    if isinstance(t,str):
        cp=ord(t); ts=L.IDS.get(cp)
        if cp in seen or not ts: return t
        return Xtree(ts[0],seen|{cp})
    return (t[0],)+tuple(Xtree(c,seen) for c in t[1:])
def info(cp):
    u=U.get(cp,{}); return f"{L.ustr(cp)}{chr(cp)} {L.plane(cp)} cov={L.coverage(cp)} RS={u.get('kRSUnicode','-')} KX={u.get('kKangXi','-')}"
FULL={}
def full(cp):
    if cp not in FULL:
        ts=L.IDS.get(cp)
        FULL[cp]=Counter(L.norm_leaf(x) for x in leaves(Xtree(ts[0],frozenset([cp])))) if ts else None
    return FULL[cp]
targets={
 762:['⿰𠔿几','⿰𠘭几','𠘭'],775:['⿰出叕'],897:['⿱𣪫心','⿰𣪫心','⿱⿱癹殳心'],902:['⿰虫亨'],918:['⿱炙肉','⿱⿱⺼火肉'],945:['⿰氵造'],983:['⿰口默','⿰口黙'],
 1226:['⿰土吉'],1327:['⿱重孚','⿰重孚'],1329:['⿰嘼𡥉'],1369:['⿱宷火','⿱宷灬'],1520:['⿱𡷈甫','⿳八八甫'],1708:['⿱丸弓'],1776:['⿰足𢾿'],
 1877:['⿱卻心','⿰卻心','⿰谷卩心'],1970:['⿰牛戎'],2081:['⿰扌𠂹','⿰手𠂹'],2102:['⿰𢪓𢪓'],2656:['⿰木䕏'],2734:['⿰𡏳欠'],2749:['⿱牛匕'],
 2765:['⿰𠂤來','⿱䜌正'],2803:['⿱𣪫心'],2841:['⿰羊毛'],744:['⿱厂巾','⿸厂巾'],1624:['⿰盾支'],1917:['⿱𢞎心'],1947:['⿰忄兾'],
}
for page,idsl in targets.items():
    if not idsl: continue
    for ids in idsl:
        try: tree=L.parse_ids(ids)
        except Exception as e: print(page,ids,'parse fail',e); continue
        tc=Counter(L.norm_leaf(x) for x in leaves(Xtree(tree,frozenset())))
        exact=[cp for cp,ts in L.IDS.items() if any(t==tree for t in ts)]
        deep=[cp for cp,ts in L.IDS.items() if cp not in exact and full(cp)==tc]
        print(f"@{page} {ids}: 精确={[L.ustr(c) for c in exact]} 深层同={[info(c) for c in deep[:6]]}")
for ch in '𣪫𢾿𡥉𡷈𢪓𡏳𠂹𢞎':
    cp=ord(ch); print(L.ustr(cp),ch,'IDS:',' ; '.join(L.show(t) for t in L.IDS.get(cp,[])) or '(无)')
