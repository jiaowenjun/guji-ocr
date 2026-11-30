from pathlib import Path
import json,statistics
P=Path('/tmp/orig-routeb-v4-20261130');V=Path('/tmp/orig-routeb-v3-20261130');S=json.loads((P/'selection.json').read_text());G={x['page']:x for x in json.loads((P/'gold_layout.json').read_text())}
def read(f):return json.loads(f.read_text()) if f.exists() else {}
def metrics(rows):
 if not rows:return {'n':0}
 chars=sum(x['gold_chars'] for x in rows);ed=sum(x['edit_distance'] for x in rows)
 return {'n':len(rows),'chars':chars,'errors':ed,'cer':ed/chars,'median_cer':statistics.median(x['cer'] for x in rows)}
def group(ids):
 out=[]
 for n in ids:
  g=read(P/'grids'/f'{n:04d}.json');b=read(V/'grids'/f'{n:04d}.json') or read(P/'v3-controls/grids'/f'{n:04d}.json');rs={arm:read(P/'reads'/f'{n:04d}-{arm}.json') for arm in ['v4','v3','site']};rings=read(P/'rings'/f'{n:04d}.json');out.append({'page':n,'done':bool(g),'accepted':g.get('accepted'),'v3_accepted':b.get('accepted'),'error':g.get('error'),'recovered':g.get('accepted') is True and b.get('accepted') is False,'new_reject':g.get('accepted') is False and b.get('accepted') is True,'adaptation':{k:g.get('adaptation',{}).get(k) for k in ['active_bands','sparse','shifts','small_cells','longest_small_run']},'geometry_v4':g.get('geometry_eval'),'geometry_v3':b.get('geometry_eval'),'reads':rs,'rings':{k:rings[k] for k in ['tp','fp','fn'] if k in rings}})
 site=[r for r in out if all(r['reads'][a].get('cer') is not None for a in ['v4','site'])];prior=[r for r in out if all(r['reads'][a].get('cer') is not None for a in ['v4','v3'])];common=[r for r in out if r['accepted'] and r['v3_accepted']]
 res={'n':len(ids),'done':sum(x['done'] for x in out),'accepted':sum(x['accepted'] is True for x in out),'v3_accepted':sum(x['v3_accepted'] is True for x in out),'rejected':[{'page':x['page'],'error':x['error'],'new':x['new_reject']} for x in out if x['accepted'] is False],'recovered':[x['page'] for x in out if x['recovered']],'ocr_outputs':{a:sum('prediction' in x['reads'][a] for x in out) for a in ['site','v3','v4']},'paired_site':{a:metrics([r['reads'][a] for r in site]) for a in ['site','v4']},'paired_v3':{a:metrics([r['reads'][a] for r in prior]) for a in ['v3','v4']},'geometry_common':{a:{k:sum(r[a].get(k,0) for r in common if r[a]) for k in ['large_tp','large_fp','large_fn','blank_on_annotated_ink']} for a in ['geometry_v3','geometry_v4']},'rings':{'pages':sum('tp' in x['rings'] for x in out),**{k:sum(r['rings'].get(k,0) for r in out) for k in ['tp','fp','fn']}}}
 res['v4_worse_than_v3']=[{'page':r['page'],'before':r['reads']['v3']['cer'],'after':r['reads']['v4']['cer']} for r in prior if r['reads']['v4']['cer']>r['reads']['v3']['cer']+1e-9];res['site_worse_2pp']=[{'page':r['page'],'site':r['reads']['site']['cer'],'v4':r['reads']['v4']['cer']} for r in site if r['reads']['v4']['cer']>r['reads']['site']['cer']+.02]
 res['per_page']=[]
 for r in out:
  r['reads']={a:{k:x[k] for k in ['cer','gold_chars','edit_distance','n_chunks','error'] if k in x} for a,x in r['reads'].items()};res['per_page'].append(r)
 return res
res={k:group(ids) for k,ids in S.items()};res['validation_all']=group(sum([S[k] for k in ['validation_dense','validation_sparse']],[]));(P/'summary.json').write_text(json.dumps(res,ensure_ascii=False,indent=2))
for k,v in res.items():print(k,{a:v[a] for a in ['n','done','accepted','v3_accepted','ocr_outputs','paired_site','paired_v3','recovered','rings','v4_worse_than_v3']})
