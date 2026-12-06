"""Simulated repair, step 3: replace every 〈…〉 placeholder on the draft pages with its target character — in COPIES only.
    B / C  -> the standard codepoint character
    D      -> the proposed PUA character (U+E720…)
    A      -> not touched (user's ruling, 2026-12-04: @2494 holds no rare character, the page is ignored); listed under "skipped"
Outputs: OUT/annotations/NNNN.gj (patched copies of the affected pages), OUT/patch-index.json, OUT/diffs/NNNN.diff.
The real annotations under datasets/ are only read; every replacement is re-read from the current file so a page edited
since the survey is detected instead of being patched at a stale position."""
import sys, json, re, difflib
from pathlib import Path
REPO = Path('/Users/jwj/workspace/guji-ocr'); ANN = REPO/'datasets/kangxi-gold/annotations'
EVID = Path(sys.argv[1]); OUT = Path(sys.argv[2]); (OUT/'annotations').mkdir(parents=True, exist_ok=True); (OUT/'diffs').mkdir(exist_ok=True)
R = json.load(open(EVID/'tokens.json'))
man = json.load(open(REPO/'datasets/kangxi-gold/manifest.json'))
status = {p['page']: p.get('status') for p in man['pages']}
PAT = re.compile(r'〈[^〈〉\n]*〉')

def replacement(r):
    if r['category'] in ('B', 'C'): return chr(int(r['codepoint'][2:], 16)), r['codepoint']
    if r['category'] == 'D': return chr(int(r['pua_slot'][2:], 16)), r['pua_slot']
    return r['token'][1:-1], None

by_page, skipped = {}, []
for r in R:
    if r['category'] == 'A': skipped.append({'page': r['page'], 'line': r['line'], 'column': r['column'], 'token': r['token'], 'reason': 'A: no rare character (user: ignore this page)'}); continue
    by_page.setdefault(r['page'], []).append(r)
index, problems, changed_pages = [], [], []
for page, recs in sorted(by_page.items()):
    src = ANN/f'{page:04d}.gj'
    if not src.exists(): problems.append({'page': page, 'problem': 'annotation file missing'}); continue
    text = src.read_text(encoding='utf-8'); lines = text.split('\n')
    edits = []   # (line_idx, start, end, new, record)
    for r in recs:
        li = r['line']-1; tok = r['token']; new, code = replacement(r)
        hit = None
        if 0 <= li < len(lines) and lines[li][r['column']-1:r['column']-1+len(tok)] == tok:
            hit = (li, r['column']-1)
        else:   # the page changed since the survey: look for the token anywhere in the page
            cands = [(i, m.start()) for i, ln in enumerate(lines) for m in PAT.finditer(ln) if m.group(0) == tok]
            if len(cands) == 1: hit = cands[0]; problems.append({'page': page, 'problem': 'page edited since survey; token re-located', 'token': tok, 'now_at': [hit[0]+1, hit[1]+1]})
        if hit is None:
            problems.append({'page': page, 'problem': 'token not found; left untouched', 'token': tok}); continue
        edits.append((hit[0], hit[1], hit[1]+len(tok), new, r, code))
    # apply from the end so earlier offsets stay valid
    for li, a, b, new, r, code in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        lines[li] = lines[li][:a]+new+lines[li][b:]
        index.append({'page': page, 'line': li+1, 'column': a+1, 'before': r['token'], 'after': new, 'codepoint': code, 'category': r['category'],
                      'ids_print': r['ids_print'], 'position': r['position'], 'note': r['note'], 'context_after': lines[li][max(0, a-12):a+len(new)+12]})
    patched = '\n'.join(lines)
    left = [(i+1, m.group(0)) for i, ln in enumerate(lines) for m in PAT.finditer(ln)]
    if left: problems.append({'page': page, 'problem': 'placeholder still present after patch', 'left': left})
    if status.get(page) != 'draft': problems.append({'page': page, 'problem': f"status is now {status.get(page)!r}, not draft"})
    (OUT/'annotations'/src.name).write_text(patched, encoding='utf-8')
    diff = difflib.unified_diff(text.split('\n'), lines, fromfile=f'annotations/{src.name}', tofile=f'simulated/{src.name}', lineterm='', n=1)
    (OUT/'diffs'/f'{page:04d}.diff').write_text('\n'.join(diff)+'\n', encoding='utf-8')
    changed_pages.append(page)
index.sort(key=lambda e: (e['page'], e['line'], e['column']))
# any 〈…〉 on draft pages that the survey did not cover?
surveyed = {(r['page'], r['line'], r['column']) for r in R}
extra = []
for p, s in status.items():
    if s != 'draft' or p in {r['page'] for r in R}: continue      # every surveyed page, touched or skipped, is "covered"
    f = ANN/f'{p:04d}.gj'
    if not f.exists(): continue
    for i, ln in enumerate(f.read_text(encoding='utf-8').split('\n'), 1):
        for m in PAT.finditer(ln): extra.append({'page': p, 'line': i, 'column': m.start()+1, 'token': m.group(0)})
json.dump({'pages': changed_pages, 'replacements': index, 'skipped': skipped, 'problems': problems, 'placeholders_on_other_draft_pages': extra,
           'source': 'datasets/kangxi-gold/annotations (read-only); copies written to '+str(OUT/'annotations')},
          open(OUT/'patch-index.json', 'w'), ensure_ascii=False, indent=1)
print(len(changed_pages), 'pages,', len(index), 'replacements,', len(skipped), 'skipped (A),', len(problems), 'problems,', len(extra), 'placeholders on other draft pages')
for pb in problems: print('  !', pb)
