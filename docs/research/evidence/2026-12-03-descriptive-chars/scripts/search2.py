import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json, functools, unicodedata as ud
sys.path.insert(0,WORK)
import idslib as L
from targets import targets
from collections import Counter
U=L.unihan_table()
def Xtree(t,seen):
    if isinstance(t,str):
        cp=ord(t); ts=L.IDS.get(cp)
        if cp in seen or not ts: return t
        return Xtree(ts[0],seen|{cp})
    return (t[0],)+tuple(Xtree(c,seen) for c in t[1:])
def leavesT(t): return [t] if isinstance(t,str) else [x for c in t[1:] for x in leavesT(c)]
FULL={}
def full(cp):
    if cp not in FULL:
        ts=L.IDS.get(cp)
        FULL[cp]=Counter(L.norm_leaf(x) for x in leavesT(Xtree(ts[0],frozenset([cp])))) if ts else None
    return FULL[cp]
def info(cp):
    u=U.get(cp,{})
    return (f"{L.ustr(cp)}{chr(cp)} {L.plane(cp)} cov={L.coverage(cp)} RS={u.get('kRSUnicode','-')} KX={u.get('kKangXi','-')} G={'Y' if 'kIRG_GSource' in u else '-'} def={u.get('kDefinition','')[:20]}")
extra_ids={
 744:['⿸厂巾'],1327:['⿱重孚'],983:['⿰口黙','⿰口⿱黑犬'],902:['⿰虫亯'],918:['⿱炙⺼','⿱⿱⺼火肉'],1226:['⿰土𠮷','⿰土⿱士口'],
 1708:['⿰丸弓'],1624:['⿰盾攵'],2289:['⿹戈各','㓢','㦴'],2841:['⿺毛羊','⿱羊毛'],2749:['⿰牛匕','⿱牛匕','⿱牛𠤎'],
 1595:['幘','𭘵'],1947:['懻'],1917:['懚'],2246:['呚'],2937:['沿'],2741:['孉','嬽'],1877:['⿰谷欠心','⿰卻心','⿰㱿心','⿰厺心'],
 1978:['𢦟','⿹戈旾'],762:['𠘭'],2656:['⿰木⿱艸義'],1776:['⿰足⿰𡉫攴'],1329:['⿰嘼𡥉','⿰嘼子','⿰嘼⿰亻子'],
 2765:['⿰𠂤來','⿱來𠂤'],2081:['⿰手𠂹','⿰扌𠂹'],2102:['⿰𢪓𢪓','⿰九攴⿰九攴'],2734:['⿰𡏳欠'],1520:['⿱𡷈甫','⿱八八甫'],2803:['⿱𣪫心','⿱⿱癹殳心'],897:['⿱𣪫心','⿱⿱癹殳心'],
}
seen=set()
for t in targets():
    page=t['page']
    if page in seen: continue
    seen.add(page)
    print('='*90); print(f"@{page} {t['token']}")
    for ids in extra_ids.get(page,[]):
        try: tree=L.parse_ids(ids) if len(ids)>1 else ids
        except Exception as e: print('  parse fail',ids,e); continue
        if isinstance(tree,str):
            cp=ord(tree); print(f"  [{ids}] {info(cp)}  IDS:{' ; '.join(L.show(x) for x in L.IDS.get(cp,[]))}"); continue
        tc=Counter(L.norm_leaf(x) for x in leavesT(Xtree(tree,frozenset())))
        hits=[]
        for cp,ts in L.IDS.items():
            f=full(cp)
            if f==tc: hits.append(cp)
        print(f"  [{L.show(tree)}] 深层部件全同={len(hits)}")
        for cp in hits[:8]: print('     ',info(cp),' IDS:',' ; '.join(L.show(x) for x in L.IDS[cp])[:60])
print('='*90)
for ch in '𣪫𢾿𡥉𡷈𢪓𡏳𠘭𠂹𢞎𣪍𡦳𣪌':
    cp=ord(ch); print(info(cp), '| IDS:', ' ; '.join(L.show(x) for x in L.IDS.get(cp,[])))
