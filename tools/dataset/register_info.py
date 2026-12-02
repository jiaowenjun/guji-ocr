"""书脑（鱼尾栏）下半格的信息：卷名、部首、余画、页码，按原图书脑的口径从 .gj 文本推。

武英殿版的写法（2026-12-01 读 55 叶的书脑定下来的）：下半格只在偶数页（半叶的 b 面）印，自上而下是
卷名、部首、余画、页码；奇数页只有书名和鱼尾。页码是卷内叶号，卷的第一个正文叶算一；卷首的总目页
另行从一起算。余画区间管整个叶：两面同部时，从奇数页上起头的字头所在的组算到偶数页最后一个组；
部首起首页只算偶数页这一面。部首自身（及其 0 画变体）不计。只有一种画数写「八畫」，相邻两种写
「一畫 二畫」，更多写「十九畫至二十四畫」。

余画组取圈注：数字圈标一个新组，「增」圈是当前组补的字，没有圈的字头属于当前组。部首开头的第一组
没有圈：若部首自身之外还有字头起头，这一组就是第一个数字圈的前一组，否则不计。页首续文不算起头；
圈在上一页页尾、字头在下一页的，圈跟着字头走。古文变体不算起头。

纯函数，不读盘。离线核对脚本 register_check.py 与以后的渲染共用。
"""
from __future__ import annotations

import re

import kangxi_semantics as ks

# 总目条目：标题写法之后再带一个 * 和说明，如 #*子集中*二画$、#**人部*⺅同$、#**刀部*刂同$（不是标题行）
MULU = re.compile(r'^#\*+([子丑寅卯辰巳午未申酉戌亥]集[上中下])\*')
MULU_ENTRY = re.compile(r'^#\*+[^*#]+\*')
# 部题行。词表只认 214 部的标准形，文本里的写法不一定是（如「𡯁部」）：两个空位 + X + 部 + 行尾
RADICAL_LINE = re.compile(r'^#\*\*(\S)部\$?$')
DIGITS = '零一二三四五六七八九'
CONTENT = ('head', 'text', 'label')


def cn(n: int) -> str:
    """普通数字写法：一…十、十一…十九、二十、二十一…、一百、一百零一（不用廿、卅）。"""
    if n < 0:
        raise ValueError('负数')
    if n < 10:
        return DIGITS[n]
    if n == 10:
        return '十'
    if n < 20:
        return '十' + DIGITS[n % 10]
    if n < 100:
        return DIGITS[n // 10] + '十' + (DIGITS[n % 10] if n % 10 else '')
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        head = DIGITS[hundreds] + '百'
        if rest == 0:
            return head
        if rest < 10:
            return head + '零' + DIGITS[rest]
        if rest < 20:
            return head + '一十' + (DIGITS[rest % 10] if rest % 10 else '')
        return head + DIGITS[rest // 10] + '十' + (DIGITS[rest % 10] if rest % 10 else '')
    if n < 10000:
        thousands, rest = divmod(n, 1000)
        head = DIGITS[thousands] + '千'
        if rest == 0:
            return head
        if rest < 10:
            return head + '零' + DIGITS[rest]
        if rest < 100:
            return head + '零' + cn(rest)
        return head + cn(rest)
    raise ValueError(f'页码超出四位数：{n}')


def num(text: str) -> int | None:
    """中文数字（也认阿拉伯数字）→ 整数；不是数字返回 None。"""
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if text in DIGITS:
        return DIGITS.index(text)
    m = re.fullmatch(r'十([一二三四五六七八九])', text)
    if m:
        return 10 + DIGITS.index(m.group(1))
    m = re.fullmatch(r'([一二三四五六七八九])?十([一二三四五六七八九])?', text)
    if m:
        tens = DIGITS.index(m.group(1)) if m.group(1) else 1
        return tens * 10 + (DIGITS.index(m.group(2)) if m.group(2) else 0)
    m = re.fullmatch(r'([一二三四五六七八九])?百(([一二三四五六七八九])?十)?([一二三四五六七八九])?', text)
    if m:
        hundreds = (DIGITS.index(m.group(1)) if m.group(1) else 1) * 100
        tens = (DIGITS.index(m.group(3)) if m.group(3) else 1) * 10 if m.group(2) else 0
        return hundreds + tens + (DIGITS.index(m.group(4)) if m.group(4) else 0)
    return None


def strokes_text(groups) -> str:
    """叶上起头的各组 → 写法：一组「八畫」；两组并列「一畫 二畫」（不相邻也并列，@1290 原书
    「十六畫 十九畫」）；三组以上取首尾「十九畫至二十四畫」。"""
    groups = sorted(set(groups))
    if not groups:
        raise ValueError('没有组')
    if len(groups) == 1:
        return f'{cn(groups[0])}畫'
    if len(groups) == 2:
        return f'{cn(groups[0])}畫 {cn(groups[1])}畫'
    return f'{cn(groups[0])}畫至{cn(groups[-1])}畫'


def _heading(line: str):
    """section_heading 认不出的标题：总目条目 → ('mulu', 卷名)、写法非标准形的部题行 → ('radical', 部名)。"""
    m = MULU.match(line)
    if m:
        return 'mulu', m.group(1)
    if MULU_ENTRY.match(line):
        return 'mulu', None
    m = RADICAL_LINE.fullmatch(line)
    if m:
        return 'radical', m.group(1) + '部'
    return None


CIRCLE = re.compile(r'[(（]([^()（）]*)[)）]')
BOOK = re.compile(r'【[^】]*】|〔[^〕]*〕')


def _line_parts(line: str):
    """一行 → (# 之前的小字, 各圈的内容, # 之后的大字序列)。行尾注释、书名框里的字不算。
    圈里的字数不限：「(二十一)」三位标签也是一圈（kangxi_semantics 的词法只认一两字，这里自己拆）。"""
    line = line.split('//', 1)[0]
    circles = CIRCLE.findall(line)
    rest = BOOK.sub('', CIRCLE.sub('', line))
    idx = rest.find('#')
    head, tail = (rest, '') if idx < 0 else (rest[:idx], rest[idx:])
    small = ks._content(head)
    glyphs = [ch for ch in tail[1:] if ks._content(ch) and ks._han(ch)]
    return small, circles, glyphs


def _circle(content: str) -> tuple:
    """圈的内容 → (组, 是否增)：数字标新组；「增」是当前组补的字；别的（如空圈）两者都不是。"""
    value = num(content)
    if value is not None:
        return value, False
    return None, '增' in content


def page_events(text: str) -> list[tuple]:
    """一页 .gj → 事件序列。事件：
    ('collection', 卷名) ('radical', 部名) ('mulu', 卷名)
    ('label', 组|None, 是否增)  ('head', 字头)  ('text',)
    大字行上的圈按出现顺序记在该行字头之前；只有圈的行记 label，留给下一个起头的字头。
    """
    events: list[tuple] = []
    marker = ''
    variants = False
    has_current = False
    for raw in text.splitlines():
        line = raw.rstrip('\r\n')
        stripped = line.strip()
        if re.fullmatch(r'@\d+|=+', stripped):
            marker, variants, has_current = '', False, False
            continue
        if not stripped:
            continue
        classified = ks.section_heading(line)
        heading = (classified['kind'], classified['text']) if classified else _heading(line)
        if heading:
            if heading[0] != 'book':
                events.append(heading)
            marker, variants, has_current = '', False, False
            continue
        small, circles, glyphs = _line_parts(line)
        if small:
            if small == '古文' or (marker == '古' and small == '文'):
                marker, variants = '古文', True
            elif small == '古':
                marker = '古'
            else:
                marker, variants = '', False
        if not glyphs and not circles:
            # 没有大字也没有圈：有小字是正文，什么都没有是空壳行
            if small:
                events.append(('text',))
            continue
        labels = [('label', *_circle(c)) for c in circles]
        if glyphs and not (variants and has_current):
            events.extend(labels)
            events.append(('head', glyphs[-1]))
            has_current = True
        else:
            events.extend(labels)
    return events


def _is_mulu(events: list[tuple], prev_mulu: bool) -> bool:
    """总目页：带 #*卷名*说明$ 的条目；或者只有一串部题行、且前一页是总目（总目续页）。"""
    if any(e[0] == 'mulu' for e in events):
        return True
    return prev_mulu and any(e[0] == 'radical' for e in events) and not any(e[0] in CONTENT for e in events)


def _starts_radical(events: list[tuple]) -> bool:
    """本页自身起头了一个部（部题行在本页正文之前）。"""
    seen_content = False
    for event in events:
        if event[0] == 'radical' and not seen_content:
            return True
        if event[0] in CONTENT:
            seen_content = True
    return False


def register_info(pages, strokes=None) -> dict[int, dict]:
    """逐页推书脑信息。pages 是页号 → .gj 全文（带 @页码 行）；要从数据集开头给起，卷名、部首、
    余画组都从前面的页延续下来。strokes 是可选的字头余画查询 strokes(字头, 页号)（如
    kangxi_page_tool.head_strokes；同一字头在书里几处收录时余画随页而异，所以带页号）：
    部首开头没有圈的那一组原书不标，有查询就按字头自己的余画定，没有就按第一个数字圈的前一组推。
    返回页号 → dict：
    kind    'blank'（没有正文）/ 'mulu'（卷首总目页）/ 'text'
    juan    卷名（如「子集中」）；radical 部名（文本写法，如「𡯁部」）
    leaf    页码（卷内叶号；总目页是总目自己的叶号）。只算偶数页
    strokes 余画写法（如「十九畫至二十四畫」），groups 是叶上起头的各组，lo、hi 是首尾。只算偶数页
    top     页首内容所在的组（续文属于上一页起头的字头）
    seq     本页起头的各字头所在的组（按起头顺序；未知为 None）
    flags   推导时的情况说明
    奇数页下半格本来就不印，所以 leaf、strokes 只对偶数页算。
    """
    items = sorted(pages.items())
    events = {n: page_events(text) for n, text in items}
    mulu = {}
    prev = False
    for n, _ in items:
        prev = mulu[n] = _is_mulu(events[n], prev)
    out: dict[int, dict] = {}
    juan = radical = None
    group = None                 # 当前组；None 表示未知（部首开头还没有数字圈）
    pending: list[tuple] = []    # 上一个字头之后出现的圈：属于下一个起头的字头
    last_group = None            # 最近一个起头的字头所在的组：页首续文属于它
    unlabeled: list[tuple[int, int]] = []   # 部首开头、数字圈出现之前起头的成员（页, seq 下标）
    after_radical = False        # 部题行之后是否已有字头起头（第一个就是部首自身）
    heads_seen = 0
    juan_start = None
    mulu_start = None

    def settle(first: int | None):
        """部内无圈起头的成员归组：有字头余画查询就取其中最小的正数（部首自身及其 0 画变体不计），
        否则按第一个数字圈的前一组推；都没有按一畫。"""
        values = set()
        for page, index in unlabeled:
            host = out[page]['hosts'][index]
            value = strokes(host, page) if strokes and host else None
            if value:
                values.add(value)
        if not values and first is not None:
            values = {first - 1}
        if not values:
            values = {1}
        how = '无圈组按字头余画' if strokes else ('无圈组按前一圈推定' if first is not None else '无圈组按一畫推定')
        for page, index in unlabeled:
            out[page]['seq'][index] = min(values)
            out[page]['flags'].append(how)
        unlabeled.clear()

    for n, _text in items:
        info = out[n] = dict(kind='blank', juan=None, radical=None, leaf=None, strokes=None, groups=[],
                             lo=None, hi=None, top=None, seq=[], hosts=[], flags=[], start=None)
        if mulu[n]:
            if not mulu.get(n - 1, False):
                mulu_start = n
            info['kind'] = 'mulu'
            info['start'] = mulu_start
            listed = next((e[1] for e in events[n] if e[0] == 'mulu'), None)
            info['juan'] = listed or (out[n - 1]['juan'] if n - 1 in out and mulu.get(n - 1) else None)
            continue
        first_content = None
        unset = True
        for event in events[n]:
            kind = event[0]
            if kind == 'collection':
                juan, juan_start = event[1], n
                group = last_group = None
                pending = []
                unlabeled = []
                after_radical = heads_seen = 0
                continue
            if kind == 'radical':
                radical = event[1]
                group = last_group = None
                pending = []
                unlabeled = []
                after_radical, heads_seen = True, 0
                continue
            if kind == 'label':
                if event[1] is not None and unlabeled:
                    settle(event[1])
                pending.append(event)
                continue
            if kind == 'head':
                numeric = [e[1] for e in pending if e[1] is not None]
                pending = []
                if numeric:
                    if unlabeled:
                        settle(numeric[-1])
                    group = numeric[-1]
                elif group is None:
                    # 部题行后起的第一个字头是部首自身，不计；之后、第一个数字圈之前起头的才是无圈组的成员
                    if after_radical and heads_seen >= 1:
                        unlabeled.append((n, len(info['seq'])))
                    elif not after_radical:
                        info['flags'].append('组未知')
                heads_seen += 1
                info['seq'].append(group)
                info['hosts'].append(event[1])
                last_group = group
                if unset:
                    first_content, unset = group, False
                continue
            if kind == 'text':
                if unset:
                    first_content, unset = last_group, False
        # 一页里没有数字圈时，无圈成员留着等后面的页
        info['juan'], info['radical'], info['top'] = juan, radical, first_content
        info['start'] = juan_start
        if info['seq'] or not unset or any(e[0] == 'label' for e in events[n]):
            info['kind'] = 'text'
    # 部到最后都没有数字圈
    if unlabeled:
        settle(None)
    for n, info in out.items():
        if n % 2 or info['kind'] == 'blank':
            continue
        start = info['start']
        if info['kind'] == 'mulu':
            info['leaf'] = (n - start) // 2 + 1
            continue
        if start is None or n < start:
            info['flags'].append('卷首页不在前面')
            continue
        if (n - start) % 2:
            info['flags'].append('与卷首页奇偶不同')
            continue
        info['leaf'] = (n - start) // 2 + 1
        before = out.get(n - 1)
        same = (n - 1 in pages and before is not None and before['kind'] == 'text'
                and before['radical'] == info['radical'] and before['juan'] == info['juan']
                and not _starts_radical(events[n]))
        if n - 1 not in pages:
            info['flags'].append('缺上一页')
        a_groups = list(before['seq']) if same and before is not None else []
        groups = {g for g in a_groups + info['seq'] if g is not None and g > 0}
        if not groups:
            # 整叶没有起头的字头（或只有部首自身）：按页首续文所在的组；部首自身所在页就不印余画。
            # 本页页首没有内容（如整页只有部首自身）时只能问 a 面，a 面还须同部——上一部的末页就在 a 面时
            # 它的续文组不是本叶的（@1704 弓部首页，a 面是弋部末页）
            top = info['top'] if info['top'] is not None else (before['top'] if same and before is not None else None)
            if top is not None and top > 0:
                groups = {top}
        info['groups'] = sorted(groups)
        if not groups:
            # 只有部首自身（0 画）或整叶续文而组未知：原书这样的叶不印余画
            info['flags'].append('本叶没有余画组' if all(g is None for g in a_groups + info['seq']) else '余画推不出')
            continue
        info['lo'], info['hi'] = min(groups), max(groups)
        info['strokes'] = strokes_text(groups)
        if not any(e[0] == 'label' for e in events[n]) and not (same and any(e[0] == 'label' for e in events[n - 1])):
            info['flags'].append('本叶没有圈注')
    return out
