"""IDS helpers shared by the simulation scripts: plain structural reading of an IDS sequence, what a simulated composition took from where, visible PUA marks."""
import re


def vis(s): return re.sub(r'[\ue700-\ue7ff]', lambda m: f'⟨{ord(m.group(0)):04X}⟩', s)

# IDS -> plain structural reading (the dotted operator glyphs read as boxes at label sizes)
BIN = {'⿰': ('左', '右'), '⿱': ('上', '下')}
TERN = {'⿲': ('左', '中', '右'), '⿳': ('上', '中', '下')}
ENV = {'⿴': '全包', '⿵': '自上包', '⿶': '自下包', '⿷': '自左包', '⿸': '自右上罩', '⿹': '自左下包', '⿺': '自左上罩'}
def ids_read(s):
    """'⿰⿱予林攴' -> '左（上「予」下「林」）右「攴」'; None when s is not a well-formed IDS"""
    def parse(s):
        ch = s[0]
        if ch in BIN or ch in TERN or ch in ENV:
            n = 3 if ch in TERN else 2; kids = []; rest = s[1:]
            for _ in range(n):
                if not rest: raise ValueError
                k, rest = parse(rest); kids.append(k)
            s = rest
            k = lambda t: t if t.startswith('「') else f'（{t}）'
            if ch in BIN: return f'{BIN[ch][0]}{k(kids[0])}{BIN[ch][1]}{k(kids[1])}', s
            if ch in TERN: return f'{TERN[ch][0]}{k(kids[0])}{TERN[ch][1]}{k(kids[1])}{TERN[ch][2]}{k(kids[2])}', s
            if ch == '⿻': return f'{k(kids[0])}與{k(kids[1])}疊合', s
            return f'{k(kids[0])}{ENV[ch]}{k(kids[1])}', s
        return '「'+ch+'」', s[1:]
    try:
        txt, rest = parse(s)
        return txt if not rest else None
    except (ValueError, IndexError): return None
def parts_txt(t):
    """what the simulated composition took from where"""
    out = []
    for p in t['parts']:
        s = f"{p[0]}←{p[1]}"
        if t.get('custom'):
            role = p[2]
            if role.startswith('outside(') and role.endswith(')'): s += f" 的{role[8:-1]}（包圍外側）"
            else: s += "（包圍內側）" if role == 'inside' else f"（{role}）"
            s += f" 縮×{p[4][0]:.2f}" if len(p[4]) > 1 and p[4][0] != 1 else ''
        else:
            s += f"（{p[1] and p[2] or ''}）" if False else (f"（獨體輪廓）" if p[3] == 'whole' else f"（{p[3]}：{p[2]}）")
            if p[4]:
                if p[4][0] < 0.99: s += f" 橫×{p[4][0]:.2f}"
                if abs(p[4][3]-1) > 0.01: s += f" 直×{p[4][3]:.2f}"
        out.append(s)
    return '；'.join(out)
