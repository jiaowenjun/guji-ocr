"""书脑（鱼尾栏）下半格信息的推导：卷名、部首、余画区间、页码（register_info）。
用例按原图书脑的写法构造（2026-12-01 读 55 叶定下的口径），关键几页取自真实初校页的行。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
import register_info as ri


def page(no, body):
    return f"@{no}\n\n{body}\n"


class NumeralsTest(unittest.TestCase):
    def test_cn_ordinary_forms(self):
        self.assertEqual([ri.cn(n) for n in (1, 8, 10, 11, 19, 20, 21, 30, 99, 100, 101, 110, 115, 200, 205, 210, 321)],
                         ['一', '八', '十', '十一', '十九', '二十', '二十一', '三十', '九十九', '一百', '一百零一', '一百一十', '一百一十五', '二百', '二百零五', '二百一十', '三百二十一'])

    def test_num_parses_chinese_and_arabic(self):
        self.assertEqual(ri.num('二十一'), 21)
        self.assertEqual(ri.num('十五'), 15)
        self.assertEqual(ri.num('百'), 100)
        self.assertEqual(ri.num('3'), 3)
        self.assertIsNone(ri.num('增'))
        self.assertIsNone(ri.num(''))

    def test_strokes_text_forms(self):
        self.assertEqual(ri.strokes_text([8]), '八畫')
        self.assertEqual(ri.strokes_text([1, 2]), '一畫 二畫')
        self.assertEqual(ri.strokes_text([16, 19]), '十六畫 十九畫')
        self.assertEqual(ri.strokes_text([19, 20, 21, 22, 23, 24]), '十九畫至二十四畫')
        self.assertEqual(ri.strokes_text([19, 21, 24]), '十九畫至二十四畫')


class RegisterInfoTest(unittest.TestCase):
    def test_volume_start_unlabeled_group_and_leaf_numbers(self):
        pages = {
            398: page(398, "#康熙字典$\n\n#*子集中*二画$\n\n#**人部*⺅同$"),      # 卷首总目
            399: page(399, ""),
            400: page(400, "#康熙字典$\n\n#*子集中$\n\n#**人部$\n\n#人\n古文：\n#𠔽\n【唐韻】如鄰切\n\n#𠆣\n【玉篇】\n\n#(二)𠆤\n註詳一部一畫。"),
            401: page(401, "#(三)今\n【唐韻】\n\n#介\n【唐韻】"),
            402: page(402, "文也。\n\n#仍\n【唐韻】\n\n#㐰\n【唐韻】"),
        }
        info = ri.register_info(pages)
        self.assertEqual(info[398]['kind'], 'mulu')
        self.assertEqual(info[398]['juan'], '子集中')
        self.assertEqual(info[398]['leaf'], 1)                    # 总目另有自己的叶号
        self.assertEqual(info[399]['kind'], 'blank')
        text = info[400]
        self.assertEqual((text['kind'], text['juan'], text['radical'], text['leaf']), ('text', '子集中', '人部', 1))
        # 部首自身不计；古文变体不算起头；𠆣 没有圈，是第一个数字圈（二）前面那一组
        self.assertEqual(text['seq'], [None, 1, 2])
        self.assertEqual(text['strokes'], '一畫 二畫')
        # 奇数页不算余画和页码
        self.assertIsNone(info[401]['leaf'])
        self.assertIsNone(info[401]['strokes'])
        # 叶 2：a 面 401 起头 (三)，b 面 402 仍在三畫
        self.assertEqual((info[402]['leaf'], info[402]['strokes']), (2, '三畫'))

    def test_range_spans_the_leaf(self):
        pages = {
            400: page(400, "#*子集中$\n\n#**人部$\n\n#人\n\n#(五)亻\n文。\n\n#(六)仃\n文。\n\n#(七)仃\n文"),
            401: page(401, "也。\n\n#仝\n文\n\n#(八)代\n文"),
            402: page(402, "也。\n\n#仙\n文。\n\n#(十)仟\n文。\n\n#(十一)仠\n文"),
        }
        info = ri.register_info(pages)
        # a 面顶部是续文（不算起头，仍属七畫组）；a 面起头 7、8；b 面起头 8、10、11 → 七畫至十一畫
        self.assertEqual(info[402]['strokes'], '七畫至十一畫')
        self.assertEqual(info[402]['top'], 8)

    def test_new_radical_counts_the_b_side_only(self):
        pages = {
            400: page(400, "#*子集中$\n\n#**人部$\n\n#人\n文\n\n#(十二)亻\n文"),
            401: page(401, "也。\n\n#(二十)仟\n文\n\n#(二十一)佡\n文"),
            402: page(402, "#**儿部$\n\n#儿\n文\n\n#兀\n文\n\n#(二)元\n文"),
        }
        info = ri.register_info(pages)
        self.assertEqual((info[402]['radical'], info[402]['leaf']), ('儿部', 2))
        self.assertEqual(info[402]['strokes'], '一畫 二畫')

    def test_radical_with_only_itself_before_first_label(self):
        pages = {400: page(400, "#*子集下$\n\n#**冖部$\n\n#冖\n文\n\n#(二)冗\n文\n\n#(三)㝛\n文")}
        info = ri.register_info(pages)
        # 部首自身之外没有无圈成员：从二畫起；两种画数并列写
        self.assertEqual(info[400]['strokes'], '二畫 三畫')

    def test_trailing_label_belongs_to_next_page_head(self):
        pages = {
            400: page(400, "#*子集中$\n\n#**人部$\n\n#人\n文\n\n#(二)仃\n文\n\n#(三)"),
            401: page(401, "#令\n文"),
            402: page(402, "也。\n\n#今\n文"),
        }
        info = ri.register_info(pages)
        self.assertEqual(info[402]['strokes'], '三畫')
        self.assertEqual(info[401]['seq'], [3])

    def test_contents_pages_and_blank_pages(self):
        pages = {
            554: page(554, "文\n\n#(增)亻\n文"),
            555: page(555, "#*子集下*二畫$\n\n#**儿部$\n\n#**入部$"),
            556: page(556, "#**八部$"),
            557: page(557, "#**刀部*刂同$"),
            558: page(558, ""),
            559: page(559, ""),
            560: page(560, "#*子集下$\n\n#**儿部$\n\n#儿\n文\n\n#兀\n文"),
        }
        info = ri.register_info(pages)
        self.assertEqual([info[n]['kind'] for n in (555, 556, 557, 558, 559, 560)],
                         ['mulu', 'mulu', 'mulu', 'blank', 'blank', 'text'])
        self.assertEqual((info[556]['leaf'], info[560]['leaf']), (1, 1))
        self.assertIsNone(info[558]['strokes'])

    def test_two_non_adjacent_groups_are_listed(self):
        pages = {
            400: page(400, "#*丑集下$\n\n#**女部$\n\n#女\n文\n\n#(十四)奴\n文"),
            401: page(401, "也。\n\n#(十六)好\n文\n\n#(十七)如\n文"),
            402: page(402, "也。\n\n#妥\n文\n\n#(十九)妝\n文"),
        }
        info = ri.register_info(pages)
        # a 面 401 起头十六、十七，b 面 402 起头十七（妥）、十九 → {16, 17, 19}
        self.assertEqual(info[402]['groups'], [16, 17, 19])
        self.assertEqual(info[402]['strokes'], '十六畫至十九畫')
        pages[401] = page(401, "也。\n\n#(十六)好\n文")
        info = ri.register_info(pages)
        self.assertEqual(info[402]['strokes'], '十六畫 十九畫')

    def test_unlabeled_group_from_stroke_lookup(self):
        pages = {400: page(400, "#*子集下$\n\n#**冫部$\n\n#冫\n文\n\n#㓅\n文\n\n#(三)冬\n文")}
        # 没有查询：第一个数字圈（三）的前一组；两组并列写
        self.assertEqual(ri.register_info(pages)[400]['strokes'], '二畫 三畫')
        # 有查询：㓅 自己的余画是 2
        info = ri.register_info(pages, strokes=lambda ch, page: {'㓅': 2}.get(ch))
        self.assertEqual(info[400]['seq'], [None, 2, 3])
        self.assertEqual(info[400]['strokes'], '二畫 三畫')
        # 刀部：部首自身的 0 画变体（刂）不计，刃 一畫
        pages = {400: page(400, "#*子集下$\n\n#**刀部$\n\n#刀\n文\n\n#刁\n文\n\n#刂\n文\n\n#刃\n文")}
        info = ri.register_info(pages, strokes=lambda ch, page: {'刁': 0, '刂': 0, '刃': 1}.get(ch))
        self.assertEqual((info[400]['seq'], info[400]['strokes']), ([None, 1, 1, 1], '一畫'))
        # 查询带页号：同一字头在书里几处收录时余画随页而异
        asked = []
        ri.register_info(pages, strokes=lambda ch, page: asked.append((ch, page)) or {'刁': 0, '刂': 0, '刃': 1}.get(ch))
        self.assertEqual(asked, [('刁', 400), ('刂', 400), ('刃', 400)])

    def test_radical_only_page_has_no_strokes_line(self):
        pages = {400: page(400, "#*子集中$\n\n#**人部$\n\n#人\n古文：\n#𠔽\n文")}
        info = ri.register_info(pages)
        self.assertIsNone(info[400]['strokes'])
        self.assertIn('本叶没有余画组', info[400]['flags'])

    def test_radical_only_page_ignores_the_other_radical_on_the_a_side(self):
        # @1703 是弋部末页（页首是五畫的续文），@1704 弓部首页只有部首自身：原书 @1704 不印余画行。
        # a 面不同部，它页首续文所在的组不能当成本叶的组
        pages = {
            400: page(400, "#*寅集下$\n\n#**弋部$\n\n#弋\n文\n\n#(五)𢎃\n文\n\n#(六)𢎆\n文"),
            401: page(401, "也。\n\n#(二十)𢎡\n文"),
            402: page(402, "#**弓部$\n\n#弓\n文"),
        }
        info = ri.register_info(pages)
        self.assertEqual((info[401]['radical'], info[401]['top']), ('弋部', 6))
        self.assertIsNone(info[402]['strokes'])
        self.assertIn('本叶没有余画组', info[402]['flags'])

    def test_radical_heading_in_text_form_outside_the_standard_list(self):
        pages = {400: page(400, "#*寅集上$\n\n#**𡯁部$\n\n#𡯁\n文\n\n#尥\n文")}
        info = ri.register_info(pages)
        self.assertEqual(info[400]['radical'], '𡯁部')
        # 始终没有数字圈：无圈成员按一畫
        self.assertEqual(info[400]['strokes'], '一畫')

    def test_page_missing_before_dataset_start(self):
        pages = {540: page(540, "#*子集中$\n\n#**人部$\n\n#(十九)儻\n文\n\n#儵\n文")}
        info = ri.register_info(pages)
        self.assertIn('缺上一页', info[540]['flags'])
        self.assertEqual(info[540]['strokes'], '十九畫')


class PageToolCommandTest(unittest.TestCase):
    """kangxi_page_tool.py register-info：前面各页读盘上的 .gj，本页用 stdin 给的文本；字头余画查爬取库（打桩）。"""

    def test_cmd_register_info(self):
        import json
        import tempfile
        from unittest.mock import patch
        import kangxi_page_tool as kpt

        class Store:
            def __init__(self):
                self.asked = []

            def get_entry(self, cp):
                self.asked.append(chr(cp))
                # 冫部开头没有圈的 㓅 是二畫
                return {"record_json": json.dumps({"extra_strokes": 2}), "raw_html": None} if chr(cp) == "㓅" else None

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "0604.gj").write_text(page(604, "#*子集下$\n\n#**冫部$\n\n#冫\n文\n\n#㓅\n文\n\n#(三)冬\n文\n\n#(四)冰\n文"), encoding="utf-8")
            (root / "0606.gj").write_text(page(606, "#(六)凌\n文"), encoding="utf-8")
            store = Store()
            with patch.object(kpt, "ANNOTATIONS", root):
                # 盘上：606 起头六畫，a 面 605 不在数据集里
                out = kpt.cmd_register_info(606, None, store=store)
                self.assertEqual((out["ok"], out["juan"], out["radical"], out["leaf"], out["strokes"]), (True, "子集下", "冫部", 2, "六畫"))
                # 本页文本换成编辑缓冲：加了 (七) 组
                edited = kpt.cmd_register_info(606, page(606, "#(六)凌\n文\n\n#(七)冽\n文"), store=store)
                self.assertEqual(edited["strokes"], "六畫 七畫")
                self.assertIn('缺上一页', edited["flags"])
                self.assertNotIn("seq", edited)
                # 空白 stdin 等于没给
                self.assertEqual(kpt.cmd_register_info(606, "\n", store=store)["strokes"], "六畫")
            self.assertIn("㓅", store.asked)
            # preview 是「补上待确定圈注之后」的文本：余画按它显示，并标明靠的是待确定的圈注；
            # 圈注写进文本后（text 与 preview 相同）就不再是待确定
            with patch.object(kpt, "ANNOTATIONS", root):
                shown = kpt.cmd_register_info(606, page(606, "#凌\n文"), store=store, preview=page(606, "#(六)凌\n文"))
                self.assertEqual((shown["strokes"], shown["strokesPending"]), ("六畫", True))
                same = kpt.cmd_register_info(606, page(606, "#(六)凌\n文"), store=store, preview=page(606, "#(六)凌\n文"))
                self.assertEqual((same["strokes"], same["strokesPending"]), ("六畫", False))
                # 预览里的圈不改变余画时不算待确定
                mid = kpt.cmd_register_info(606, page(606, "#(六)凌\n文"), store=store, preview=page(606, "#(六)凌\n文\n\n#(六)凍\n文"))
                self.assertEqual((mid["strokes"], mid["strokesPending"]), ("六畫", False))

    def test_strokes_follow_the_page_for_a_headword_entered_twice(self):
        # 𠂳 两处收录：350 頁（丿部餘 7）、4396 頁（糸部餘 4）。部首开头无圈的一组按本页页号查字头余画；
        # 库里是 v1 旧记录，只存了第一处（4），不带页号两页都会推成「四畫」
        import json
        import tempfile
        from unittest.mock import patch
        import kangxi_page_tool as kpt
        fixture = json.loads((Path(__file__).parent / "fixtures/kangxi-entry-cards.json").read_text(encoding="utf-8"))["𠂳"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "crawl.sqlite3"
            kpt.kangxi_store.KangxiStore(db).save_entry("𠂳", fixture["legacy"], raw_html=fixture["html"])
            read = kpt.kangxi_store.KangxiStore(db, readonly=True)
            with patch.object(kpt, "ANNOTATIONS", root):
                def strokes_at(page_no, radical):
                    text = page(page_no, f"#*未集中$\n\n#**{radical}部$\n\n#{radical}\n文\n\n#𠂳\n文\n\n#(十一)甲\n文")
                    return kpt.cmd_register_info(page_no, text, store=read)["strokes"]
                self.assertEqual((strokes_at(350, "丿"), strokes_at(4396, "糸")), ("七畫 十一畫", "四畫 十一畫"))


if __name__ == '__main__':
    unittest.main()
