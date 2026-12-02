"""站点字形按语：段末的现代按语，起草时改成 //： 注释行。

站点（kangxizidian.com）在部分词条段末附了一两句字形说明——「堠字从𥎦作。」「𠨐，俗卬字。」
「又𡻱。」——武英殿原刻没有这些字，站点数据里也没有任何结构标记（同段、同字体）。校对时
它们要改成 //： 注释（不印出、不占格）。2026-12 初校编辑历史：126 页手工加过这类前缀，
有这类动作的页停留中位 44 秒（无手工的页 6 秒），是初校最大的手工负担。

判定三条都要满足，宁漏勿错：
1. 位置：词条最后一段的段末句（从段末往前连续命中的句子）。初校里 181/187 处按语在词条末尾。
2. 内容：命中下面的按语句式（NOTE_PATTERNS），且不是原书正文的同形句式（EXCLUDE）。
3. 原图：本页原图 OCR 里读不到这句（3 字片段一个都对不上）。按语不在原书上，原图 OCR 读
   不出来（初校 115 句按语 105 句零覆盖）；原书正文即使有生僻字误识，也总能对上几个片段。

误判的代价两边不对称：漏判的按语照旧手工加；误判的原文被注释掉不渲染，校对页的空格对照会在
那几格标出红格（原图有墨、渲染为空），一眼可见、删掉 //： 即还原。
"""
from __future__ import annotations

import re

MARK = "//："

# 1–3 个字（不含句读、空白、括号）
_X = r"[^\s　。，、；：！？【】《》「」（）()*#]"
_XS = _X + r"{1,3}"

NOTE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p) for p in (
    # 堠字从𥎦作。尵字从䝿。𡭒字下从寸作。哤字原从口从厖作。
    rf"^{_XS}字(?:原|上|下|左|右|中)?(?:从|作)",
    # 𦝮原从昏。𢫶原字从拜从下。
    rf"^{_XS}原字?(?:从|作|刻)",
    # 𡖕字从𠃨作，不从出。
    r"从.{1,14}，不(?:从|作)",
    # ①字作北下𤰞。
    r"^[①-⑳]字",
))

# 下面三种句式原书正文里也有（「示，古祇字。」「又甒屬，同壜。」「或从兀。」），只在被说的字是生僻字时算按语
# （_rare_subject）：站点按语说的几乎都是扩展区的字，原书这类句子说的多是常用字。
_RARE_SUBJECT: tuple[re.Pattern[str], ...] = tuple(re.compile(p) for p in (
    # 𠨐，俗卬字。𢒠，古文馬。䝿，古貴字。𢍃，奔本字。𠨑，譌字。又𡁅，俗嚵字。
    rf"^又?(?P<x>{_X}{{1,2}})，(?:俗|古文|古|籀文|譌|{_X}本字)" + _X + r"{0,3}字?。$",
    # 𢧌，同𡌳。𠮍，同。又𡓗、𨼰，同隓。
    rf"^又?(?P<x>{_X}{{1,2}}(?:、{_X}{{1,2}})*)，同{_X}{{0,3}}。$",
    # 𤆽从火从収。噴从𠦄作。㝹从免。（「或从兀。」「疑从𥥺譌。」的或、疑不是字头，下面 _FUNCTION 排除）
    rf"^(?P<x>{_X})从[^。，【】]{{1,6}}。$",
    # 又𡻱。又𡓗、𨼰。又𡕴𡕨㚆𠣾。
    rf"^又(?P<x>{_X}{{1,4}}(?:、{_X}{{1,4}})*)。$",
))

# 句首这些字是原文的虚词／术语，不是被说的字：或从兀、今从之、又作𠉔、又與𡎰同
_FUNCTION = set("或今應疑本俗別亦一又下上與當宜通省作同音義从即卽謂")

# 原书正文的同形句式：《說文》「X字从此」是原文（@706 鴇字从此。），带【】的是原书引文。
# 站点按语常以《》引书起句（《集韻》同豖。），但原书「○按《集韻》合爲一，非。」切句后同样以《》起句，
# 试过按《》判，初校数据上新增 8 处误判、0 处命中，不用。
EXCLUDE: tuple[re.Pattern[str], ...] = tuple(re.compile(p) for p in (
    r"字从此",
    r"[【】]",
))

def _is_rare(ch: str) -> bool:
    """CJK 基本区之外的字（扩展 A、B 及以后、兼容区、私用区）"""
    cp = ord(ch)
    return not (0x4E00 <= cp <= 0x9FFF) and (cp >= 0x3400)


def is_note_sentence(sentence: str) -> bool:
    """一句（含句末「。」）是不是站点字形按语的句式。只看内容，不看位置和原图。"""
    s = sentence.strip().lstrip("*　 ")
    if not s or any(p.search(s) for p in EXCLUDE):
        return False
    if any(p.search(s) for p in NOTE_PATTERNS):
        return True
    for p in _RARE_SUBJECT:
        m = p.match(s)
        if m:
            subject = m.group("x").replace("、", "")
            # 列举超过两个字的（又𡕴𡕨㚆𠣾。）要全是生僻字：「又作峵𡵓。」这样夹着常用字的是原文
            rare = [_is_rare(ch) for ch in subject]
            if subject[0] not in _FUNCTION and (all(rare) if len(subject) > 2 else any(rare)):
                return True
    return False


def _sentences(paragraph: str) -> list[str]:
    """按「。」切句，句末带「。」；最后不以「。」收尾的残句单独成一句"""
    return [s for s in re.split(r"(?<=。)", paragraph) if s]


def split_trailing_note(paragraph: str) -> tuple[str, str]:
    """段末连续命中按语句式的句子切出来：返回 (正文, 按语)，没有按语时按语为空串。
    正文末尾的空白随按语一起去掉；整段都是按语时正文为空串。"""
    parts = _sentences(paragraph)
    k = len(parts)
    while k > 0 and parts[k - 1].strip() and parts[k - 1].rstrip().endswith("。") and is_note_sentence(parts[k - 1]):
        k -= 1
    if k == len(parts):
        return paragraph, ""
    return "".join(parts[:k]).rstrip(), "".join(parts[k:]).strip()


_NORM_DROP = re.compile(r"[\s　，。、【】；：！？《》「」（）()·─—\-*#$○〇]")


def scan_text(ocr_text: str) -> str:
    """原图 OCR 全文 → 比对口径（去句读空白），给 absent_from_scan / note_lines 用"""
    return _NORM_DROP.sub("", ocr_text)


def _grams(text: str, n: int = 3) -> set[str]:
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def absent_from_scan(note: str, ocr_norm: str) -> bool:
    """按语在原图 OCR 里读不到：3 字片段一个都对不上。ocr_norm 是本页原图 OCR 去掉句读空白的全文。
    不足 3 字的（「又𡻱。」「𠮍，同。」，只有生僻字句式会切出这么短的按语）没有片段可比，只凭句式：
    初校里词条末的「又＋生僻字。」14 处有 13 处是按语。"""
    grams = _grams(_NORM_DROP.sub("", note))
    return not any(g in ocr_norm for g in grams)


def note_lines(paragraph: str, ocr_norm: str | None) -> list[str]:
    """词条最后一段 → 草稿行：段末的站点按语（原图 OCR 里读不到的）单独成一行 //： 注释，接在正文之后。
    ocr_norm 是 scan_text 归一化过的本页原图 OCR；为 None（原图 OCR 不可用）时不动：没有原图旁证不注释。"""
    if ocr_norm is None:
        return [paragraph]
    body, note = split_trailing_note(paragraph)
    if not note or not absent_from_scan(note, ocr_norm):
        return [paragraph]
    return [body, f"{MARK}{note}"] if body else [f"{MARK}{note}"]
