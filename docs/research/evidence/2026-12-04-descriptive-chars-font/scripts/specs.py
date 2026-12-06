"""Structure of each target for build_glyphs.py: the two parts as IDS strings (a single character, or an IDS that stands
for a component), and the position each is looked for / placed in.

    'lr' = ⿰ left right, 'tb' = ⿱ above below, 'ge' = ⿹ enclosing inside (⿹戈旾, built from the frame of 𢧔)
    plan (optional): left_width / top_height fix the first part's extent in units when the searched split is not wanted
Of the 34 targets, 31 are built here. Not built (the user decides where their glyph comes from, 2026-12-05): the three
that have a same-form glyph already — U+30007 ⿰丂丂 (planef U+F708C), U+32746 ⿰山不 (planef U+F0017),
U+317AB ⿰忄柬 (plane2 U+2F8A4 / planef U+F1D45)."""
SPECS = {
    'e720': dict(structure='lr', parts=['𠘭', '几']),
    'e721': dict(structure='lr', parts=['出', '叕']),
    'e722': dict(structure='tb', parts=['𣪫', '心']),
    'e723': dict(structure='lr', parts=['虫', '亨']),
    'e724': dict(structure='tb', parts=['炙', '肉']),
    'e725': dict(structure='lr', parts=['氵', '造']),
    'e726': dict(structure='lr', parts=['口', '默']),
    'e727': dict(structure='lr', parts=['重', '孚']),
    'e728': dict(structure='lr', parts=['嘼', '𡥉']),
    'e729': dict(structure='tb', parts=['宷', '火']),
    'e72a': dict(structure='tb', parts=['𡷈', '甫']),
    'e72b': dict(structure='lr', parts=['丸', '弓']),
    'e72c': dict(structure='lr', parts=['足', '𢾿']),
    'e72d': dict(structure='tb', parts=['卻', '心']),
    'e72e': dict(structure='tb', parts=['𢞎', '心']),
    'e72f': dict(structure='lr', parts=['忄', '兾']),
    'e730': dict(structure='lr', parts=['牛', '戎']),
    'e731': dict(structure='lr', parts=['扌', '𠂹']),
    'e732': dict(structure='lr', parts=['𢪓', '𢪓']),
    'e733': dict(structure='lr', parts=['各', '戈']),
    'e734': dict(structure='lr', parts=['木', '䕏']),
    'e735': dict(structure='lr', parts=['𡏳', '欠']),
    'e736': dict(structure='tb', parts=['牛', '匕']),
    'e737': dict(structure='lr', parts=['𠂤', '來']),
    'e738': dict(structure='tb', parts=['䜌', '正']),
    'e739': dict(structure='lr', parts=['氵', '⿱八口']),
    '2ec1f': dict(structure='tb', parts=['亦', '土']),
    '32797': dict(structure='lr', parts=['山', '鬳']),
    '304ab': dict(structure='ge', parts=['戈', '旾']),
    '31674': dict(structure='lr', parts=['女', '歡']),
    '31ecb': dict(structure='lr', parts=['羊', '毛']),
}
# a component written as an IDS, and the encoded character of the same structure that the analogy search looks for
ALIAS = {'⿱八口': '㕣'}


# The station's entry text did not line up with the page for these two (audit.json: site.para is None), so the sentence
# is quoted from the page's transcription (.gj, tracked, unchanged) instead. Without this the generators wrote 「None」.
NO_SITE_TEXT = {
    'U+E72C': dict(gj_line=10, text='【集韻】或作〈足𢾿〉。'),
    'U+31674': dict(gj_line=49, text='【集韻】或作 孉。亦作〈女歡〉。'),
}


def context(code, para):
    """Where the form stands: the station's paragraph, or — when none lined up — the page's own transcription."""
    if para:
        return f'条「{para}」'
    n = NO_SITE_TEXT[code]
    return f"条（站方词条库没有对上这一条的正文；本页转写第 {n['gj_line']} 行「{n['text']}」）"
