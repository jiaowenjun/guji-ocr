"""CHISE IDS index + tree search + Unihan + font cmap helpers."""
import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import glob, os, re, zipfile, unicodedata, functools
from collections import defaultdict
REPO='/Users/jwj/workspace/guji-ocr'
IDS_DIR=REPO+'/apps/ids-font-tools/references/chise-ids'
UNIHAN=REPO+'/var/unihan/Unihan.zip'
FONTS={n:REPO+'/apps/guji-preview-grid/public/fonts/'+n for n in ('guji-plane0.ttf','guji-plane2.ttf','guji-planef.ttf','guji-large.ttf')}
OPS={'⿰':2,'⿱':2,'⿲':3,'⿳':3,'⿴':2,'⿵':2,'⿶':2,'⿷':2,'⿸':2,'⿹':2,'⿺':2,'⿻':2}
def _kangxi_radicals():
    # radical number -> representative unified ideograph, from Unihan kRSUnicode n.0 (Unihan_IRGSources.txt)
    cands=defaultdict(list)
    with zipfile.ZipFile(UNIHAN) as z:
        for raw in z.open('Unihan_IRGSources.txt'):
            line=raw.decode('utf-8')
            if not line or line.startswith('#'): continue
            p=line.rstrip('\n').split('\t')
            if len(p)==3 and p[1]=='kRSUnicode':
                cp=int(p[0][2:],16)
                for rs in p[2].split():
                    rs=rs.replace("'","")
                    if rs.endswith('.0') and rs.split('.')[0].isdigit():
                        cands[int(rs.split('.')[0])].append(cp)
    out={}
    for n,l in cands.items():
        bmp=[c for c in l if 0x4E00<=c<=0x9FFF]
        out[n]=chr(min(bmp) if bmp else min(l))
    return out
RAD=_kangxi_radicals()
NORM={chr(0x2F00+i):RAD[i+1] for i in range(214) if (i+1) in RAD}

NORM.update({'⺠':'民','⻌':'辵','⻍':'辵','⻏':'阜','⻖':'邑','⻑':'長','⻙':'韋','⻜':'飛','⻝':'食','⻠':'食','⻢':'馬','⻣':'骨','⻤':'鬼','⻥':'魚','⻦':'鳥','⻧':'鹵','⻨':'麥','⻩':'黃','⻬':'齊','⻭':'齒','⻮':'齒','⻰':'龍','⻳':'龜','⻘':'青','⻉':'人','⺅':'人','⻖':'邑',
 '忄':'心','⺗':'心','⺖':'心','⺘':'手','扌':'手','氵':'水','⺡':'水','⺢':'水','艹':'艸','⺾':'艸','⺿':'艸','⻀':'網','罒':'網','罓':'網','亻':'人','犭':'犬','⺨':'犬','礻':'示','⺭':'示','⺬':'示','⺪':'示','衤':'衣','糹':'糸','⺮':'竹','⺊':'卜','⺌':'小','⺍':'小','⻊':'足','攵':'攴','牜':'牛','⺶':'羊','⺷':'羊','王':'玉','⺫':'目','⻄':'西','覀':'西','⺭':'示','⺯':'彳','⻗':'阜','⺣':'火','⺤':'爪','⺥':'父','⺦':'爻','⺭':'示','⺙':'戈','⺬':'示','⺲':'網','⺳':'網','⺴':'網','⺵':'網','⺶':'羊','⺷':'羊','⺸':'岡','⺹':'韭','⺺':'艸','⺻':'艸','⺼':'肉','⺽':'舟','⺾':'艸','⺿':'艸','⻀':'網','⻁':'網','⻂':'網','⻃':'網','⻄':'西','⻅':'見','⻆':'角','⻇':'言','⻈':'谷','⻉':'人','⻊':'足','⻋':'車','⻌':'辵','辶':'辵','⻎':'金','⻏':'阜','⻐':'長','⻑':'長','⻒':'門','⻓':'長','⻔':'門','⻕':'門','⻖':'邑','⻗':'阜','⻘':'青','⻙':'韋','⻚':'頁','⻛':'風','⻜':'飛','⻝':'食','⻞':'食','⻟':'食','⻠':'食','⻢':'馬','⻣':'骨','⻤':'鬼','⻥':'魚','⻦':'鳥','⻧':'鹵','⻨':'麥','⻩':'黃','⻪':'黃','⻫':'齊','⻬':'齊','⻭':'齒','⻮':'齒','⻯':'龍','⻰':'龍','⻱':'龜','⻲':'龜','⻳':'龜','丬':'爿','⺆':'冂','⺇':'冖','⺈':'刍','⺉':'刀','⺊':'卜','⺋':'工','⺌':'小','⺍':'小','⺎':'尢','⺏':'幺','⺐':'巾','⺑':'彐','⺒':'巾','⺓':'干','⺔':'彑','⺕':'彐','⺖':'心','⺗':'心','⺘':'手','⺙':'戈','⺚':'黹','⺛':'毋','⺜':'氏','⺝':'气','⺞':'歹','⺟':'母','⺠':'民','⺡':'水','⺢':'水','⺣':'火','⺤':'爪','⺥':'父','⺦':'爻','⺧':'癶','⺨':'犬','⺩':'玉','⺪':'疋','㇀':'一','㇂':'戈','㇃':'乙','㇄':'乙','㇅':'乙','㇆':'乙','㇇':'乙','㇈':'乙','㇉':'乙','㇊':'辵','㇋':'辵','㇌':'辵','㇍':'辵','㇎':'辵','㇏':'人','㇐':'一','㇑':'丨','㇒':'丿','㇓':'丿','㇔':'丶','㇕':'匚','㇖':'冖','㇗':'凵','㇘':'囗','㇙':'匚','㇚':'亅','㇛':'彐','㇜':'厶','㇝':'卜','㇞':'心','㇟':'心','㇠':'戈','㇡':'戈','㇢':'龠','㇣':'乚','㇤':'乚','㇥':'乚','㇦':'乚','㇧':'乚','㇨':'乚','㇩':'乚','㇪':'乚','㇫':'乚','㇬':'乚','㇭':'乚','㇮':'乚','㇯':'乚','ㇰ':'乚','ㇱ':'乚','ㇲ':'丨','ㇳ':'丨','ㇵ':'く','ㇶ':'か','ㇷ':'や','ㇸ':'ま','ㇹ':'は','ㇺ':'こ','ㇻ':'い','ㇼ':'り','ㇽ':'也','ㇾ':'ろ','ㇿ':'わ','々':'亻','〻':'亻','ヰ':'彑','ヽ':'丶','ヾ':'丶','ゝ':'丶','ゞ':'丶','〱':'亻','〲':'亻','〳':'彳','〴':'彳','〵':'工'})
def norm_leaf(ch): return NORM.get(ch,ch)
def parse_ids(s):
    pos=[0]
    def rec():
        i=pos[0]; ch=s[i]; pos[0]+=1
        if ch in OPS:
            n=OPS[ch]; return (ch,)+tuple(rec() for _ in range(n))
        return norm_leaf(ch)
    t=rec()
    if pos[0]!=len(s): raise ValueError(('trailing',s,pos[0]))
    return t
def show(t):
    if isinstance(t,str): return t
    return t[0]+''.join(show(c) for c in t[1:])
def leaves(t):
    return [t] if isinstance(t,str) else [x for c in t[1:] for x in leaves(c)]
def build_index():
    ids=defaultdict(list)
    files=sorted(glob.glob(IDS_DIR+'/IDS-UCS-*.txt'))+[REPO+'/apps/ids-font-tools/references/cjkvi-ids/ids.txt',REPO+'/apps/ids-font-tools/references/cjkvi-ids/ws2015-ids.txt']
    for f in files:
        for line in open(f,encoding='utf-8'):
            if line.startswith(';;') or not line.strip(): continue
            parts=line.rstrip('\n').split('\t')
            if len(parts)<3: continue
            m=re.match(r'U[+-]([0-9A-Fa-f]{4,6})$',parts[0])
            if not m: continue
            cp=int(m.group(1),16)
            for d in parts[2:]:
                try: ids[cp].append(parse_ids(d))
                except Exception: pass
    return {k:v for k,v in ids.items() if v}
IDS=build_index()
def first_tree(ch,depth=0):
    cp=ord(ch)
    if cp in IDS and depth<6:
        return IDS[cp][0]
    return norm_leaf(ch)
def expand(t,depth=0):
    if isinstance(t,str):
        return first_tree(t,depth) if depth<4 else t
    return (t[0],)+tuple(expand(c,depth+1) if isinstance(c,str) else expand(c,depth) for c in t[1:])
@functools.lru_cache(maxsize=None)
def full_char_tree(ch): return expand(norm_leaf(ch))
def expand_all(t):
    """expand only leaves (one level each, recursively)"""
    if isinstance(t,str): return full_char_tree(ch=t)
    return (t[0],)+tuple(expand_all(c) for c in t[1:])
def unihan_table():
    want={'kKangXi','kRSUnicode','kSemanticVariant','kZVariant','kIRG_GSource','kTotalStrokes','kSpecializedSemanticVariant'}
    out=defaultdict(dict)
    with zipfile.ZipFile(UNIHAN) as z:
        for name in z.namelist():
            if not name.endswith('.txt'): continue
            for raw in z.open(name):
                line=raw.decode('utf-8').rstrip('\n')
                if not line or line.startswith('#'): continue
                p=line.split('\t')
                if len(p)==3 and p[1] in want:
                    out[int(p[0][2:],16)][p[1]]=p[2]
    return dict(out)
_cache={}
def cmap(font):
    if font not in _cache:
        from fontTools.ttLib import TTFont
        _cache[font]=set(TTFont(FONTS[font],lazy=True).getBestCmap())
    return _cache[font]
def coverage(cp): return ''.join('✓' if cp in cmap(f) else '✗' for f in ('guji-plane0.ttf','guji-plane2.ttf','guji-planef.ttf','guji-large.ttf'))
_BLOCK={'CJK Unified Ideographs Extension B':'Ext-B','CJK Unified Ideographs Extension C':'Ext-C','CJK Unified Ideographs Extension D':'Ext-D',
        'CJK Unified Ideographs Extension E':'Ext-E','CJK Unified Ideographs Extension F':'Ext-F','CJK Unified Ideographs Extension G':'Ext-G',
        'CJK Unified Ideographs Extension H':'Ext-H','CJK Unified Ideographs Extension I':'Ext-I','CJK Unified Ideographs Extension J':'Ext-J'}
def plane(cp):
    # 区块名取自 fontTools 自带的 Unicode 区块表（Blocks.txt），不按码位区间手算
    if cp<=0xFFFF: return 'BMP'
    from fontTools.unicodedata import block
    return _BLOCK.get(block(chr(cp)), block(chr(cp)))
def ustr(cp): return f'U+{cp:04X}' if cp<=0xFFFF else f'U+{cp:05X}'
