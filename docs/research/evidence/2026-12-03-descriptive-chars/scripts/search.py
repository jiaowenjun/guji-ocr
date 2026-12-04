import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json, functools, unicodedata as ud
sys.path.insert(0,WORK)
import idslib as L
from targets import targets
from collections import Counter, defaultdict
U=L.unihan_table()
@functools.lru_cache(maxsize=None)
def X(ch):
    cp=ord(ch)
    ts=L.IDS.get(cp)
    if not ts: return ch
    return Xtree(ts[0],frozenset([cp]))
def Xtree(t,seen):
    if isinstance(t,str):
        cp=ord(t)
        if cp in seen: return t
        ts=L.IDS.get(cp)
        return Xtree(ts[0],seen|{cp}) if ts else t
    return (t[0],)+tuple(Xtree(c,seen) for c in t[1:])
def info(cp):
    u=U.get(cp,{})
    return (f"{L.ustr(cp)} {chr(cp)} {L.plane(cp)} 小字p0/p2/pf+大字={L.coverage(cp)} RS={u.get('kRSUnicode','-')} 康熙={u.get('kKangXi','-')} "
            f"G源={'Y' if 'kIRG_GSource' in u else '-'} 语义异体={u.get('kSemanticVariant','-')}")
for t in targets():
    print('='*100); print(f"@{t['page']} L{t['line']} {t['token']}  …{t['text'][:40]}")
    for label,alt in t['alts']:
        if alt is None: print('  [plain] 不是描述式生僻字'); continue
        exact=[];exp=[];loose=[];bad=[cp for cp in L.IDS if not L.IDS[cp]]
        if bad: print('  (no parsed IDS for',len(bad),'chars, e.g.',[L.ustr(c) for c in bad[:5]],')')
        tl=L.leaves(alt); tc=Counter(tl)
        for cp,ts in L.IDS.items():
            for tr in ts:
                if tr==alt: exact.append(cp); break
        for cp,ts in L.IDS.items():
            if cp in exact: continue
            for tr in ts:
                lv=L.leaves(tr)
                if len(lv)==len(tl) and Counter(lv)==tc: loose.append(cp); break
                try:
                    if Xtree(tr,frozenset([cp]))==Xtree(alt,frozenset()): exp.append(cp); break
                except RecursionError: pass
        print(f"  [{label}] {L.show(alt)}  精确结构={len(exact)} 同部件异构={len(loose)} 展开后同={len(exp)}")
        for cp in exact[:12]: print('     = ',info(cp))
        for cp in [c for c in exp if c not in exact][:12]: print('     ~ ',info(cp))
        for cp in [c for c in loose if c not in exact and c not in exp][:12]: print('     ? ',info(cp), '  IDS:', ' ; '.join(L.show(x) for x in L.IDS[cp])[:80])
