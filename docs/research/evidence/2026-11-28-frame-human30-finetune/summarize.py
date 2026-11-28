"""Derive experiment tables from frozen artifacts after training completion."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def read(name):
    return json.loads((HERE/name).read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize_geometry(report):
    from eval_frame_pilot import summarize
    if report['pending_pages']:
        raise ValueError('Human validation must not silently omit confirmed pages')
    if len(report['pages']) != 38:
        raise ValueError('Expected all 38 held-out validation pages')
    return summarize(report['pages'])


def main():
    import sys
    sys.path.insert(0,str(ROOT/'tools/eval'))
    protocol,selection,complete = read('protocol.json'),read('selection.json'),read('complete.json')
    if (HERE/'runner.exitcode').read_text().strip() != '0':
        raise ValueError('Training must exit successfully')
    assert complete['status']=='complete' and complete['selected']==selection['selected']
    assert complete['test_used_for_selection'] is False and selection['test_used_for_selection'] is False
    assert selection['protocol_sha256']==sha(HERE/'protocol.json')
    records=[dict(read('baseline.json'),epoch=0,eligible=True,new_best=False,early_stop=False)]
    records += [json.loads(p.read_text()) for p in sorted((HERE/'geometry').glob('epoch-*.json'))]
    rows=[{'epoch':r['epoch'],'overall':summarize_geometry(r),'by_tier':r['summaries'],
           'eligible':r['eligible'],'new_best':r['new_best'],'early_stop':r['early_stop']} for r in records]
    report={'created_at_utc':datetime.now(timezone.utc).isoformat(),'experiment_id':'ft60-human30-lr1e4-960-v3',
            'protocol_sha256':sha(HERE/'protocol.json'),'selection':selection,'completion':complete,
            'validation_rows':rows,'test_used_for_selection':False,'production_updated':False}
    (HERE/'experiment-summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    lines=['| 追加轮数 | 38 页角点均值 | 角点 P95 | Pass@8 | 核心 / 挑战均值 | 选择结果 |',
           '| ---: | ---: | ---: | ---: | --- | --- |']
    for row in rows:
        s=row['overall'];core=row['by_tier']['core'];challenge=row['by_tier']['challenge']
        choice='起点' if row['epoch']==0 else ('入选' if row['new_best'] else '未入选')
        if row['early_stop']: choice+='，早停'
        lines.append(f'| {row["epoch"]} | {s["corner_mean_px"]:.3f} | {s["corner_p95_px"]:.3f} | '
                     f'{s["pass8_pages"]}/38 | {core["corner_mean_px"]:.3f} / {challenge["corner_mean_px"]:.3f} | {choice} |')
    (HERE/'validation-table.md').write_text('\n'.join(lines)+'\n')
    print('\n'.join(lines))


if __name__=='__main__':
    main()
