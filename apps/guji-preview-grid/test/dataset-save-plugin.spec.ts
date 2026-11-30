import { EventEmitter } from 'node:events'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import type { Connect } from 'vite'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DocChange } from '../src/components/editor/changes'
import {
  applyOps, datasetSavePlugin, planHistory, replayHistory, saveAnnotation, textHash,
  type HistoryRecord,
} from '../scripts/dataset-save-plugin'

let dir: string;
let annotations: string;
let history: string;
const file = () => path.join(annotations, '0655.gj');
const historyFile = () => path.join(history, '0655.jsonl');
const diskText = '@655\n\n#甲乙丙\n丁戊己\n';

beforeEach(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guji-save-'));
  annotations = path.join(dir, 'annotations');
  history = path.join(dir, 'edit-history');
  fs.mkdirSync(annotations);
  fs.writeFileSync(file(), diskText);
});

afterEach(() => {
  fs.rmSync(dir, { recursive: true, force: true });
});

const save = (extra: Partial<Parameters<typeof saveAnnotation>[0]> = {}) =>
  saveAnnotation({ annotationsDir: annotations, historyDir: history, page: 655, content: diskText, ...extra });
const historyLines = () =>
  fs.existsSync(historyFile()) ? fs.readFileSync(historyFile(), 'utf8').split('\n').filter(Boolean) : [];
const record = () => historyLines().map((line) => JSON.parse(line) as HistoryRecord);
const change = (event: string | null, t: number, ...ops: DocChange['ops']): DocChange => ({ ops, event, t });

/** 两步校对：把 乙 改成 改，再在 丁 前补一个占位 * */
const at = (glyph: string) => diskText.indexOf(glyph);
const fixYi = change('input.type', 1, { from: at('乙'), to: at('乙') + 1, insert: '改' });
const addStar = change('input.hint', 2, { from: at('丁'), to: at('丁'), insert: '*' });
const fixed = applyOps(diskText, fixYi.ops);
const starred = applyOps(fixed, addStar.ops);

describe('planHistory', () => {
  it('逐处改动能从磁盘文本得到新内容：只记改动，每条带施行后的 hash', () => {
    const records = planHistory({ disk: diskText, content: starred, changes: [fixYi, addStar], lastHash: textHash(diskText), now: 9 });
    expect(records.map((r) => r.k)).toEqual(['edit', 'edit']);
    expect(records[0]).toEqual({
      v: 1, k: 'edit', t: 1, event: 'input.type', ops: [{ from: at('乙'), to: at('乙') + 1, insert: '改' }], hash: textHash(fixed),
    });
    expect(records[1]).toEqual({ v: 1, k: 'edit', t: 2, event: 'input.hint', ops: [{ from: at('丁'), to: at('丁'), insert: '*' }], hash: textHash(starred) });
  });

  it('历史里没有起点（首次记录）先记磁盘上的全文为基线', () => {
    const records = planHistory({ disk: diskText, content: starred, changes: [fixYi, addStar], lastHash: null, now: 9 });
    expect(records[0]).toEqual({ v: 1, k: 'baseline', t: 9, hash: textHash(diskText), text: diskText });
    expect(records.map((r) => r.k)).toEqual(['baseline', 'edit', 'edit']);
    expect(replayHistory(records.map((r) => JSON.stringify(r))).map((s) => s.text)).toEqual([diskText, fixed, starred]);
  });

  it('.gj 在编辑器之外被改过：以现在的磁盘文本重新起链', () => {
    const records = planHistory({ disk: diskText, content: starred, changes: [fixYi, addStar], lastHash: textHash('@655\n别的'), now: 9 });
    expect(records.map((r) => r.k)).toEqual(['baseline', 'edit', 'edit']);
  });

  it('改动对不上新内容（另一个标签页先写过）：只记一份全文', () => {
    const other = applyOps(diskText, [{ from: at('己'), to: at('己') + 1, insert: '庚' }]);
    const records = planHistory({ disk: diskText, content: other, changes: [fixYi], lastHash: textHash(diskText), now: 9 });
    expect(records).toEqual([{ v: 1, k: 'text', t: 9, reason: 'unverified', hash: textHash(other), text: other }]);
  });

  it('位置越界的改动同样对不上', () => {
    const records = planHistory({
      disk: diskText, content: starred, changes: [change('input.type', 1, { from: 999, to: 1000, insert: '改' })], lastHash: textHash(diskText), now: 9,
    });
    expect(records.map((r) => r.k)).toEqual(['text']);
  });

  it('没有逐处改动的整篇改写：记全文，来源由调用方给出', () => {
    const formatted = '@655\n\n#甲 乙丙\n丁戊己';
    expect(planHistory({ disk: diskText, content: formatted, changes: [], reason: 'format', lastHash: textHash(diskText), now: 9 }))
      .toMatchObject([{ k: 'text', reason: 'format', text: formatted }]);
    expect(planHistory({ disk: diskText, content: formatted, lastHash: textHash(diskText), now: 9 }))
      .toMatchObject([{ k: 'text', reason: 'replace' }]);
  });

  it('内容没变就没有记录；改了又改回去的两步都记', () => {
    expect(planHistory({ disk: diskText, content: diskText, lastHash: null, now: 9 })).toEqual([]);
    const back = [fixYi, change('undo', 2, { from: at('乙'), to: at('乙') + 1, insert: '乙' })];
    const records = planHistory({ disk: diskText, content: diskText, changes: back, lastHash: textHash(diskText), now: 9 });
    expect(records.map((r) => r.k)).toEqual(['edit', 'edit']);
    expect(records.at(-1)).toMatchObject({ hash: textHash(diskText) });
  });
});

describe('saveAnnotation', () => {
  it('写回 .gj，历史逐条追加；首条是改动前的全文', () => {
    const out = save({ content: fixed, changes: [fixYi] });
    expect(out).toEqual({ file: file(), changed: true, recorded: 2 });
    expect(fs.readFileSync(file(), 'utf8')).toBe(fixed);
    const records = record();
    expect(records.map((r) => r.k)).toEqual(['baseline', 'edit']);
    expect(records[0]).toMatchObject({ text: diskText });
    expect(records[1]).toMatchObject({ event: 'input.type', ops: fixYi.ops });
  });

  it('连续保存沿同一条链：第二次不再记基线', () => {
    save({ content: fixed, changes: [fixYi] });
    const out = save({ content: starred, changes: [addStar] });
    expect(out.recorded).toBe(1);
    const states = replayHistory(historyLines());
    expect(states.map((s) => s.text)).toEqual([diskText, fixed, starred]);
    expect(states.at(-1)?.record).toMatchObject({ k: 'edit', event: 'input.hint' });
  });

  it('页码不在数据集内或首行不是 @页码：不写盘、不记历史', () => {
    expect(() => saveAnnotation({ annotationsDir: annotations, historyDir: history, page: 1, content: '@1\n' }))
      .toThrow('页码不在数据集内');
    expect(() => save({ content: '@654\n\n#甲乙丙\n' })).toThrow('内容首行应为 @655');
    expect(historyLines()).toEqual([]);
    expect(fs.readFileSync(file(), 'utf8')).toBe(diskText);
  });

  it('缓冲与磁盘同形：不写盘、不记历史', () => {
    expect(save()).toEqual({ file: file(), changed: false, recorded: 0 });
    expect(fs.existsSync(history)).toBe(false);
  });

  it('.gj 在编辑器之外被改过后再保存：先记磁盘现状为基线，再记这次改动', () => {
    save({ content: fixed, changes: [fixYi] });
    const noted = `${fixed}// 脚本加的注\n`;
    fs.writeFileSync(file(), noted);
    const restored = `${starred}// 脚本加的注\n`;
    const out = save({ content: restored, reason: 'restore' });
    expect(out.recorded).toBe(2);
    expect(record().map((r) => r.k)).toEqual(['baseline', 'edit', 'baseline', 'text']);
    expect(replayHistory(historyLines()).map((s) => s.text)).toEqual([diskText, fixed, noted, restored]);
  });

  it('改动对不上的保存照样写回正文，历史记全文', () => {
    const out = save({ content: starred, changes: [fixYi] });
    expect(out).toMatchObject({ changed: true, recorded: 2 });
    expect(fs.readFileSync(file(), 'utf8')).toBe(starred);
    expect(record().map((r) => r.k)).toEqual(['baseline', 'text']);
  });

  it('历史写不了：正文照常写回，原因随应答返回', () => {
    fs.mkdirSync(history, { recursive: true });
    fs.mkdirSync(historyFile()); // 同名目录：读不了也追加不了
    const out = save({ content: fixed, changes: [fixYi] });
    expect(out).toMatchObject({ changed: true, recorded: 0 });
    expect(out.historyError).toBeTruthy();
    expect(fs.readFileSync(file(), 'utf8')).toBe(fixed);
  });
});

describe('applyOps / replayHistory', () => {
  it('位置越界或不是整数即抛错', () => {
    expect(applyOps('abc', [{ from: 1, to: 2, insert: 'x' }])).toBe('axc');
    for (const op of [{ from: 2, to: 5 }, { from: -1, to: 0 }, { from: 1.5, to: 2 }, { from: 2, to: 1 }]) {
      expect(() => applyOps('abc', [{ ...op, insert: '' }])).toThrow('越界');
    }
  });

  it('改动之前没有起点、施行不了或 hash 不符都报错', () => {
    const edit = JSON.stringify({ v: 1, k: 'edit', t: 1, event: 'input.type', ops: [{ from: 0, to: 1, insert: '改' }], hash: textHash('改bc') });
    expect(() => replayHistory([edit])).toThrow('之前没有起点');
    const baseline = JSON.stringify({ v: 1, k: 'baseline', t: 0, hash: textHash('abc'), text: 'abc' });
    expect(() => replayHistory([baseline, edit.replace(textHash('改bc'), textHash('xbc'))])).toThrow('hash 不符');
    expect(replayHistory([baseline, edit]).map((s) => s.text)).toEqual(['abc', '改bc']);
    expect(() => replayHistory([baseline.replace('"v":1', '"v":2')])).toThrow('版本不符');
  });
});

describe('datasetSavePlugin', () => {
  async function post(handler: Connect.NextHandleFunction, body: string) {
    const req = Object.assign(new EventEmitter(), { method: 'POST', setEncoding: () => {} }) as unknown as Connect.IncomingMessage;
    const res = {
      statusCode: 0,
      headers: {} as Record<string, string>,
      setHeader: (k: string, v: string) => { res.headers[k] = v; },
      end: (payload: string) => { res.payload = payload; },
      payload: '',
    };
    handler(req, res as never, () => { throw new Error('不应落到下一个中间件'); });
    req.emit('data', body);
    req.emit('end');
    return { status: res.statusCode, payload: JSON.parse(res.payload) as Record<string, unknown>, headers: res.headers };
  }

  it('仅 dev 生效；POST /dataset/save 写回并记历史，应答里说明记了几条', async () => {
    const plugin = datasetSavePlugin({ annotationsDir: annotations, historyDir: history });
    expect(plugin.apply).toBe('serve');
    const mounted: [string, Connect.NextHandleFunction][] = [];
    plugin.configureServer!({ middlewares: { use: (p: string, h: Connect.NextHandleFunction) => mounted.push([p, h]) } } as never);
    expect(mounted.map(([p]) => p)).toEqual(['/dataset/save']);
    const next = vi.fn();
    mounted[0][1]({ method: 'GET' } as never, {} as never, next);
    expect(next).toHaveBeenCalledTimes(1);

    const ok = await post(mounted[0][1], JSON.stringify({ page: 655, content: fixed, changes: [fixYi] }));
    expect(ok.status).toBe(200);
    expect(ok.headers['content-type']).toBe('application/json');
    expect(ok.payload).toMatchObject({ ok: true, changed: true, recorded: 2 });
    expect(fs.readFileSync(file(), 'utf8')).toBe(fixed);

    const bad = await post(mounted[0][1], JSON.stringify({ page: 655, content: '@1\n' }));
    expect(bad.status).toBe(400);
    expect(bad.payload).toEqual({ ok: false, error: '内容首行应为 @655，实际是 @1' });
    const malformed = await post(mounted[0][1], 'not json');
    expect(malformed.status).toBe(400);
    expect(malformed.payload).toMatchObject({ ok: false });
  });
});
