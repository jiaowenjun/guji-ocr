"""来源卡片回归：真实 HTML 摘录、错选/误删边界及旧缓存的生成链路。"""
import html
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / p) for p in ("crawl", "dataset")]
import kangxi_entry_parser as parser
import kangxi_page_tool as kpt
from kangxi_store import KangxiStore

FIXTURES = json.loads((Path(__file__).parent / "fixtures/kangxi-entry-cards.json").read_text())


def parsed(head, **selection):
    return parser.select_entry(parser.parse_detail(FIXTURES[head]["html"], head), **selection)


def source(query, og, cards):
    parts = [f'<meta property="og:description" content="{html.escape(query + ":" + og, quote=True)}">',
             f'字頭：<font color=blue>{query}</font>']
    for head, page, body in cards:
        parts.append(f'''<img src=../kxzt/0000s/{page:04d}-01-00001-{ord(head):X}.svg>
<font48>{head}</font48>部首：一<br>
<a>武英殿本</a>：{page}頁，第1字
<p><font20><font color=000000>{body}
<P align='right'>《論壇交流》</p>''')
    return "\n".join(parts)


class SourceCardsTest(unittest.TestCase):
    def test_pu_definition_and_guwen_belong_to_their_own_cards(self):
        entry = parsed("仆", page=402)
        self.assertEqual(kpt._norm("".join(entry["text_paragraphs"])),
                         "唐韻集韻韻會芳遇切正韻芳故切𠀤音赴偃也僵也唐書房杜傳贊興仆植僵又集韻普木切音攴義同又集韻韻會正韻𠀤敷救切否去聲頓也")
        self.assertIsNone(entry["guwen"])
        other = parser.select_entry(entry, head="僕", page=514)
        self.assertEqual(other["guwen"], "䑑")
        self.assertIn("給事者", "".join(other["text_paragraphs"]))
        self.assertEqual(entry["parser_version"], parser.PARSER_VERSION)

    def test_inline_attachment_and_its_guwen_and_editorial_are_separate(self):
        for head, page, length, own_guwen, other in [
            ("仅", 402, 25, None, "僅"), ("万", 316, 51, None, "萬"),
            ("丰", 334, 72, "𫵮", "豐"), ("乱", 356, 6, None, "亂"),
        ]:
            with self.subTest(head=head):
                entry = parsed(head, page=page)
                self.assertEqual(len(kpt._norm("".join(entry["text_paragraphs"]))), length)
                self.assertEqual(entry["guwen"], own_guwen)
                self.assertIn(other, [p.get("head") for p in entry["attached_segments"]])
                self.assertNotIn("考證", "".join(entry["text_paragraphs"]))
        self.assertTrue(any(p["kind"] == "editorial" for p in parsed("丰")["attached_segments"]))

    def test_same_codepoint_requires_source_page_and_splits_duplicate_subsection(self):
        unresolved = parsed("𠂳")
        self.assertEqual(unresolved["selection_status"], "unresolved")
        for page, text in [(350, "集韻總古作𠂳註詳糸部十一畫"), (4396, "集韻總古作𠂳註詳十一畫")]:
            self.assertEqual(kpt._norm("".join(parsed("𠂳", page=page)["text_paragraphs"])), text)
        entry = parsed("𠂳", svg="0000s/0350-05-00106-200B3.svg")
        self.assertEqual(entry["wuying_edition"]["page"], 350)
        mismatch = parser.select_entry(entry, page=4396, svg=entry["source_svg"])
        self.assertEqual(mismatch["selection_status"], "unresolved")
        self.assertNotIn("source_svg", mismatch)
        self.assertEqual(mismatch["text_paragraphs"], FIXTURES["𠂳"]["legacy"]["text_paragraphs"])

    def test_editorial_relocation_and_website_notes_are_not_rewritten(self):
        cloud = parsed("云", page=366)
        text = "".join(cloud["text_paragraphs"])
        self.assertIn("伊誰云憎", text)
        self.assertLess(text.index("秦文公"), text.index("陸佃"))  # 本任务不擅自还原引文移位
        self.assertNotIn("謹將此十七字", text)
        self.assertEqual(parsed("𠅬")["text_paragraphs"], FIXTURES["𠅬"]["legacy"]["text_paragraphs"])
        self.assertIn("仲尼曰", "".join(parsed("于")["text_paragraphs"]))

    def test_unmapped_html_supplement_keeps_original_and_reports_uncertainty(self):
        entry = parsed("刂", page=628)
        self.assertEqual(entry["selection_status"], "unresolved")
        self.assertEqual(entry["text_paragraphs"], FIXTURES["刂"]["legacy"]["text_paragraphs"])
        self.assertNotIn("飛火", "".join(entry["text_paragraphs"]))

    def test_repeated_og_copy_can_resolve_to_one_complete_card(self):
        entry = parsed("却")
        self.assertEqual(entry["selection_status"], "selected")
        self.assertEqual(entry["text_paragraphs"], ["《唐韻》俗卻字。"])

    def test_ordinary_parentheses_and_unproven_attachment_are_preserved(self):
        own = "正文有（乙）二字。"
        unproven = "（乙）另有未證的說法。"
        other = "另一詞條正文不相同。"
        raw = source("甲", own + unproven + other,
                     [("甲", 10, own + "<p>" + unproven), ("乙", 20, other)])
        entry = parser.parse_detail(raw, "甲")
        self.assertEqual("".join(entry["text_paragraphs"]), own + unproven)
        self.assertEqual(entry["attached_segments"], [])

    def test_matching_inline_text_is_not_deleted_without_subsection_boundary(self):
        own = "正文引另一詞條正文不相同。"
        other = "另一詞條正文不相同。"
        raw = source("甲", own + other, [("甲", 10, own), ("乙", 20, other)])
        self.assertEqual("".join(parser.parse_detail(raw, "甲")["text_paragraphs"]), own)

    def test_unlabelled_paragraph_matching_a_different_head_is_not_enough(self):
        own, quote = "本條正文。", "另一詞條正文不相同。"
        raw = source("甲", own + quote + quote,
                     [("甲", 10, own + "<p>" + quote), ("乙", 20, quote)])
        entry = parser.parse_detail(raw, "甲")
        self.assertEqual("".join(entry["text_paragraphs"]), own + quote)
        self.assertEqual(entry["attached_segments"], [])

    def test_entities_and_apostrophes_preserve_text_and_book_frames(self):
        og = "【書】can't&amp;字。"
        raw = source("甲", html.unescape(og), [("甲", 10, '<span class="rcornertext">書</span>can&#39;t&amp;字。')])
        entry = parser.parse_detail(raw, "甲")
        self.assertEqual(entry["text_paragraphs"], ["【書】can't&字。"])

    def test_leading_parenthesis_survives_a_card_slice(self):
        own, other = "（甲）本條正文。", "另一詞條正文。"
        raw = source("甲", own + other, [("甲", 10, own), ("乙", 20, other)])
        self.assertEqual(parser.parse_detail(raw, "甲")["text_paragraphs"], [own])


class CachedSourceIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "crawl.db"
        self.store = KangxiStore(self.db)

    def test_existing_legacy_cache_is_used_without_network_or_database_writes(self):
        f = FIXTURES["仆"]
        self.store.save_entry("仆", f["legacy"], raw_html=f["html"])
        before = self.db.read_bytes()
        read = KangxiStore(self.db, readonly=True)
        with patch.object(kpt, "run_fetch", side_effect=AssertionError("no network")):
            entry = kpt.entry_detail("仆", read, page=402)
        self.assertIsNone(entry["guwen"])
        self.assertEqual(len(kpt._norm("".join(entry["text_paragraphs"]))), 57)
        entry["cards"][0]["text_paragraphs"].append("不能污染缓存")
        self.assertNotIn("不能污染缓存", repr(kpt.entry_detail("仆", read, page=402)))
        self.assertEqual(self.db.read_bytes(), before)

    def test_legacy_without_html_is_preserved(self):
        original = {"head": "甲", "text_paragraphs": ["既有人工文本。"]}
        self.store.save_entry("甲", original)
        self.assertEqual(kpt.entry_detail("甲", self.store, page=10), original)

    def test_new_draft_uses_page_card_and_has_no_foreign_tail(self):
        head = "𠂳"
        f = FIXTURES[head]
        self.store.save_entry(head, f["legacy"], raw_html=f["html"])
        self.store.save_page_chars(350, [{"page": 350, "ord": 0, "page_seq": 5,
            "entry_no": "00106", "k_code": None, "codepoint": ord(head), "char": head,
            "svg": "0000s/0350-05-00106-200B3.svg"}])
        with patch.object(kpt, "_ocr_cache_read", return_value=None):
            draft, _ = kpt.build_draft_gj(350, self.store, fold=False)
        self.assertEqual(kpt._norm(draft.partition("#𠂳")[2]), "集韻總古作𠂳註詳糸部十一畫")

    def test_continuation_selects_host_page_not_current_or_first_card(self):
        original = "甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥天地玄黃宇宙洪荒。"
        other = "另一頁不同正文，不可混入。"
        raw = source("甲", other + original, [("甲", 20, other), ("甲", 10, original)])
        self.store.save_entry("甲", parser._legacy_detail(raw, "甲"), raw_html=raw)
        annotations = Path(self.tmp.name) / "annotations"
        annotations.mkdir()
        (annotations / "0010.gj").write_text("@10\n#甲\n" + original[:24] + "\n")
        with patch.object(kpt, "ANNOTATIONS", annotations):
            continuation, info = kpt.continuation_from_prev(11, self.store)
        self.assertEqual(info["host_page"], 10)
        self.assertEqual("".join(continuation), original[24:])


def legacy_row(head, html=None):
    """entries 表的一行，现存全库的形状：v1 旧记录（顶层字段是搜索页上第一张卡的）＋存档 HTML"""
    return {"codepoint": ord(head), "sword": head, "record_json": json.dumps(FIXTURES[head]["legacy"]),
            "raw_html": FIXTURES[head]["html"] if html is None else html}


def meta_card(head, svg, *, page, nth, strokes=(3, 8, 11), code=True):
    """只有元数据的一张卡，照站上的次序：缩略图 → 部首、笔画、统一碼、卷別、两版的页位 → 正文"""
    lines = [f'<img src=../kxzt/{svg}>', f'<font48>{head}</font48>部首：弓<br>']
    if strokes:
        lines.append(f'部首筆畫：{strokes[0]}<br>部外筆畫：{strokes[1]}<br>總筆畫：{strokes[2]}<br>')
    if code:
        lines.append(f'统一碼：{ord(head):X}<br>')
    lines.append(f'卷別：〈寅集下〉 <br><a href=/v2/index.php?page={page}>武英殿本</a>：{page}頁，第{nth}字')
    lines.append('<p><font20><font color=000000>巨良切。<P align=\'right\'>《論壇交流》</p>')
    return "\n".join(lines)


class CardMetadataTest(unittest.TestCase):
    """字头的部首、笔画按字头＋页位从来源卡取（page_cards / entry_card），不看正文：库里存的全是 v1 旧记录，
    顶层字段是搜索页上第一张卡的，未必是搜索字自己的。"""

    def test_search_word_takes_its_own_card_not_the_variant_in_front(self):
        # 搜索 强，异体 強 在前：旧记录的「部外 8／總 11」和页位都是 強 的；@1722 的圈注曾因此报「余画是 8」
        legacy = FIXTURES["强"]["legacy"]
        self.assertEqual((legacy["extra_strokes"], legacy["total_strokes"], legacy["wuying_edition"]), (8, 11, {"page": 1720, "nth_char": 3}))
        card = parser.entry_card(legacy_row("强"), ord("强"))
        self.assertEqual({k: card[k] for k in parser.CARD_FIELDS},
                         {"head": "强", "radical": "弓", "radical_strokes": 3, "extra_strokes": 9, "total_strokes": 12,
                          "juan": "〈寅集下〉", "wuying_edition": {"page": 1722, "nth_char": 4}})

    def test_headword_entered_twice_is_told_apart_by_page(self):
        cards = parser.page_cards(FIXTURES["𠂳"]["html"])
        self.assertEqual([(c["head"], c["radical"], c["extra_strokes"], c["wuying_edition"]["page"]) for c in cards],
                         [("𠂳", "糸", 4, 4396), ("𠂳", "丿", 7, 350)])
        row = legacy_row("𠂳")
        # 不给页位：两处收录选不出唯一的一张，仍是旧记录（第一处）
        self.assertEqual(parser.entry_card(row, ord("𠂳"))["extra_strokes"], 4)
        self.assertEqual(parser.entry_card(row, ord("𠂳"), page=350)["extra_strokes"], 7)
        self.assertEqual(parser.entry_card(row, ord("𠂳"), page=4396)["extra_strokes"], 4)
        # 页号不是它任一处收录的页（只是续文或互见）：只按字头选，仍选不出
        self.assertEqual(parser.entry_card(row, ord("𠂳"), page=999)["extra_strokes"], 4)

    def test_card_carrying_another_cards_thumbnail_is_still_read(self):
        # 厜 在 749 頁（餘 8）与 752 頁（餘 10）各有一条，站方给第一条挂了第二条的缩略图：_cards 不认它，
        # 它的笔画数却是真的
        html = FIXTURES["厜"]["html"]
        self.assertEqual(len(parser.parse_detail(html, "厜")["cards"]), 1)
        self.assertEqual([(c["wuying_edition"]["page"], c["extra_strokes"]) for c in parser.page_cards(html)], [(749, 8), (752, 10)])
        self.assertEqual(parser.entry_card(legacy_row("厜"), ord("厜"), page=749)["extra_strokes"], 8)
        self.assertEqual(parser.entry_card(legacy_row("厜"), ord("厜"), page=752)["extra_strokes"], 10)

    def test_segment_without_codepoint_or_edition_is_not_a_card(self):
        for head, svg in (("強", "1000s/1720-03-07519-5F37.svg"), ("强", "1000s/1722-04-07523-5F3A.svg")):
            self.assertEqual(parser.page_cards(meta_card(head, svg, page=1, nth=1, code=False)), [])
        without_mark = meta_card("强", "1000s/1722-04-07523-5F3A.svg", page=1722, nth=4).split("武英殿本")[0]
        self.assertEqual(parser.page_cards(without_mark), [])
        # 没有缩略图的元数据块也不是卡
        self.assertEqual(parser.page_cards(meta_card("强", "x.svg", page=1722, nth=4).replace("<img src=../kxzt/x.svg>", "")), [])

    def test_falls_back_to_the_record_when_no_unique_card(self):
        row = legacy_row("强")
        # 页上没有这个字头的卡（站方未收）：用记录顶层的
        self.assertEqual(parser.entry_card(row, ord("弸")), {k: FIXTURES["强"]["legacy"].get(k) for k in parser.CARD_FIELDS})
        # 没有存档 HTML：同样
        row["raw_html"] = None
        self.assertEqual(parser.entry_card(row, ord("强"))["extra_strokes"], 8)
        self.assertIsNone(parser.entry_card(None, ord("强")))

    def test_own_card_without_strokes_does_not_borrow_another_cards(self):
        # 自己那张卡唯一但没有笔画数：就是没有，不拿同页别的卡的
        html = "\n".join([meta_card("強", "1000s/1720-03-07519-5F37.svg", page=1720, nth=3),
                          meta_card("强", "1000s/1722-04-07523-5F3A.svg", page=1722, nth=4, strokes=None)])
        card = parser.entry_card(legacy_row("强", html), ord("强"))
        self.assertEqual((card["head"], card["extra_strokes"], card["wuying_edition"]), ("强", None, {"page": 1722, "nth_char": 4}))


if __name__ == "__main__":
    unittest.main()
