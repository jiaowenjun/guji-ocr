import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json, sqlite3, re, unicodedata as ud
sys.path.insert(0,WORK)
import idslib as L
ROOT='/Users/jwj/workspace/guji-ocr'
rows=[r for r in json.load(open(WORK+'/rows.json')) if r['status']=='draft']
m=json.load(open(ROOT+'/datasets/kangxi-gold/manifest.json'))
status={p['page']:p.get('status') for p in m['pages']}
db=sqlite3.connect(f"file:{ROOT}/var/crawl/kangxi-crawl.sqlite3?immutable=1",uri=True)
out=[]
cache={}
def head_of(sword):
    if sword in cache: return cache[sword]
    r=db.execute('SELECT codepoint, record_json FROM entries WHERE sword=?',(sword,)).fetchone()
    cache[sword]=r; return r
for r in rows:
    lines=open(f"{ROOT}/datasets/kangxi-gold/annotations/{r['page']:04d}.gj",encoding='utf-8').read().split('\n')
    hw=None;hwl=None;head_page=r['page']
    def last_head(pg,upto=None):
        ls=open(f"{ROOT}/datasets/kangxi-gold/annotations/{pg:04d}.gj",encoding='utf-8').read().split('\n')
        rng=range(upto-1,-1,-1) if upto is not None else range(len(ls)-1,-1,-1)
        for i in rng:
            s=ls[i]
            # 字头行：可带圈注前缀，如「#(九)#𢧔」；排除大字空位「#*」与注释
            if re.match(r'^(?:#\([^)]*\))*#(?!\(|\*)\S', s):
                return s,i+1
        return None,None
    hw,hwl=last_head(r['page'],r['line'])
    # 页首续文：字头在前面几页，最多回看 3 页
    back=0
    while hw is None and back<3:
        back+=1; hw,hwl=last_head(r['page']-back); head_page=r['page']-back
    if back: hwl=f"{head_page}:L{hwl}"
    hwchar=None
    if hw:
        mm=re.match(r'^(?:#\([^)]*\))*#(\S)',hw); hwchar=mm.group(1) if mm else None
    rec=head_of(hwchar) if hwchar else None
    info=dict(page=r['page'],head_line=hwl,head=hw,head_char=hwchar,head_page=head_page)
    if rec:
        d=json.loads(rec[1]); info.update(unicode=d.get('unicode'),kx_page=(d.get('wuying_edition') or {}).get('page'),pua_other=d.get('pua_other'),guwen=d.get('guwen'))
        paras=[p for p in d.get('text_paragraphs',[]) if r['token'] in p and p.strip()]
        if paras: info['site_para']=paras[0]; info['site_match']='token'
        else:
            # 站方写法与草稿不同：按 .gj 该行的四字片段找重合最多的一段
            t=re.sub(r'[\s*〈〉]','',r['text']); grams={t[i:i+4] for i in range(max(0,len(t)-3))}
            best=None;bs=0
            for p in d.get('text_paragraphs',[]):
                if not p.strip(): continue
                sc=sum(1 for g in grams if g in p)
                if sc>bs: best,bs=p,sc
            info['site_para']=best; info['site_match']=f'4gram:{bs}'
    else:
        info['unicode']=None; info['site_para']='(站方无此字头: %s)'%hwchar
    out.append(info)
json.dump(out,open(WORK+'/site.json','w'),ensure_ascii=False,indent=1)
for o in out:
    print(f"@{o['page']} 字头 {o['head']!r} L{o['head_line']} 码位 {o['unicode']} 武英殿页 {o.get('kx_page')} pua_other {o.get('pua_other')} guwen {o.get('guwen')}")
    print('     ', (o.get('site_para') or '')[:150])
print('--- components ---')
for ch in '𡏳𠂹𢞎𣪍𡦳𣪌':
    cp=ord(ch); u=L.unihan_table().get(cp,{})
    print(L.ustr(cp),ch,ud.name(ch,'?'),'cov',L.coverage(cp),'RS',u.get('kRSUnicode'),'KX',u.get('kKangXi'),'G','kIRG_GSource' in u)
