"""Per-token IDS alternatives: 'site' = parsed from the 〈…〉 description; 'print' = read from the woodblock."""
import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import json, re, sys
sys.path.insert(0,WORK)
import idslib as L
rows=[r for r in json.load(open(WORK+'/rows.json')) if r['status']=='draft']
def site_ids(tok):
    m=re.match(r'^〈(.+?)〉$',tok); body=m.group(1)
    if '下' in body:
        top,bottom=body.split('下',1)
        return L.parse_ids('⿱'+top+bottom)
    chars=list(body)
    if len(chars)!=2: return None   # plain text, not a described character
    return L.parse_ids('⿰'+''.join(chars))
EXTRA={
 # page: list of extra ids strings (labels print)
 762:['𠘭','⿱𠘭几'],
 897:['⿰𣪫心','⿰𣢍心','⿰殿心'],
 918:['⿰月炙','⿰肉炙'],
 1057:['坋'],
 1624:['⿰盾攴','⿰盾文','𢧕'],
 1877:['⿰卻心','⿰㔿心'],
 1917:['⿰忄㜄','⿰忄㢗','⿰忄彥','⿰忄產','⿰忄㥯','𢞎'],
 1947:['⿰忄冀','⿰忄異'],
 1978:['𢦟','⿱戈春','⿰或攴'],
 2289:['⿰各刂','⿰各刀'],
 2497:['⿰夭夭','㚐','𠑹'],
 2741:['⿰女雚','嬽'],
 2937:["沿"],
}
def targets():
    out=[]
    for r in rows:
        page=r['page']
        si=site_ids(r['token'])
        if si is None:
            out.append(dict(page=page,line=r['line'],col=r['col'],token=r['token'],text=r['text'],alts=[('plain',None)])); continue
        alts=[('site',si)]
        for e in EXTRA.get(page,[]):
            try: alts.append(('print',L.parse_ids(e) if len(e)>1 or ord(e[0]) in L.OPS else e))
            except Exception as ex: print('parse fail',page,e,ex,file=sys.stderr)
        out.append(dict(page=page,line=r['line'],col=r['col'],token=r['token'],text=r['text'],alts=alts))
    return out
if __name__=='__main__':
    for t in targets():
        print(t['page'],t['token'],' | '.join(l+':'+(L.show(a) if a else '') for l,a in t['alts']))
