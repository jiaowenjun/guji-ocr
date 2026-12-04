import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import json, os, re, collections, sys
ROOT='/Users/jwj/workspace/guji-ocr/datasets/kangxi-gold'
m=json.load(open(f'{ROOT}/manifest.json'))
status={p['page']:p.get('status') for p in m['pages']}
pat_a=re.compile(r'〈[^〈〉\n]*〉')   # 〈…〉
pat_b=re.compile(r'<[^<>\n]*>')       # <…>
rows=[]
for fn in sorted(os.listdir(f'{ROOT}/annotations')):
    if not fn.endswith('.gj'): continue
    page=int(fn[:-3])
    st=status.get(page,'UNTRACKED')
    for i,line in enumerate(open(f'{ROOT}/annotations/{fn}',encoding='utf-8'),1):
        for pat,kind in ((pat_a,'〈〉'),(pat_b,'<>')):
            for mm in pat.finditer(line):
                rows.append(dict(page=page,status=st,line=i,col=mm.start()+1,kind=kind,token=mm.group(0),text=line.rstrip('\n')))
json.dump(rows,open(WORK+'/rows.json','w'),ensure_ascii=False,indent=1)
by=collections.Counter((r['status'],r['kind']) for r in rows)
print(by)
pages_by=collections.defaultdict(set)
for r in rows: pages_by[(r['status'],r['kind'])].add(r['page'])
print({k:len(v) for k,v in pages_by.items()})
print('--- draft 〈〉 rows ---')
for r in rows:
    if r['status']=='draft':
        print(f"@{r['page']} L{r['line']} C{r['col']} [{r['kind']}] {r['token']}  |  {r['text'][:60]}")
