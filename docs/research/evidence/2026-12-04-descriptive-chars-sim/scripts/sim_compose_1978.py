"""Custom rough composition for ⿹戈旾 (U+304AB @1978): the IDS composer has no enclosing layout.
Layout analog = the font's own 𢧔 U+229D4 (⿹戈春, plane2): keep its 戈 strokes (contours 1 and 4) untouched and put a
scaled 旾 where 春 sits. Produces the same package structure as ids_font_compose.build, so the staging code treats it alike."""
import sys, json, hashlib
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
REPO = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(REPO/'tools/fonts'))
import ids_font_compose as C
from guji_songti_components import contours, bbox, moved
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.misc.transform import Transform

OUT = Path(sys.argv[1]); SCALE = float(sys.argv[2]) if len(sys.argv) > 2 else 0.52; X0 = float(sys.argv[3]) if len(sys.argv) > 3 else 45; Y0 = float(sys.argv[4]) if len(sys.argv) > 4 else -120
f0 = TTFont(C.FONT_DIR/'guji-plane0.ttf', recalcTimestamp=False)
f2 = TTFont(C.FONT_DIR/'guji-plane2.ttf', recalcTimestamp=False)
def gsha(font, ch):
    gn = font.getBestCmap()[ord(ch)]
    return hashlib.sha256(font['glyf'][gn].compile(font['glyf'])).hexdigest()
ge = contours(f2, '𢧔')        # 0 春 outer, 1 戈 横+斜钩, 2/3 日 holes, 4 点
zhen = contours(f0, '旾')       # 0 日, 1 屯, 2/3 日 holes
assert len(ge) == 5 and len(zhen) == 4
T = Transform(SCALE, 0, 0, SCALE, X0 - SCALE*35, Y0 - SCALE*(-132))   # 旾's native bbox (35,-132,990,854) -> bottom-left at (X0,Y0)
parts = []
for idx in (1, 4):
    parts.append(dict(source_char='𢧔', codepoint='U+229D4', source_font='guji-plane2.ttf', role='outside(戈的橫、斜鉤、點)', contours=[idx],
                      path=C.path_of(ge[idx]), source_path=C.path_of(ge[idx]), transform=[1, 0, 0, 1, 0, 0], donor_sha256=gsha(f2, '𢧔')))
pen_all = RecordingPen()
for c in zhen:
    c.replay(pen_all)
parts.append(dict(source_char='旾', codepoint='U+65FE', source_font='guji-plane0.ttf', role='inside', contours='all',
                  path=C.path_of(moved(pen_all, T)), source_path=C.path_of(pen_all), transform=list(T.transform(Transform())), donor_sha256=gsha(f0, '旾')))
glyph = TTGlyphPen(None)
for p in parts:
    C.recording(p['path']).replay(glyph)
glyph = glyph.glyph(); glyf = f0['glyf']; glyph.recalcBounds(glyf)
assert glyph.numberOfContours > 0 and glyph.xMin >= 0 and glyph.xMax <= 1024 and glyph.yMin >= -176 and glyph.yMax <= 1024, (glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax)
recipe = {'schema': 2, 'scheme': 'compose', 'construction': 'ids-native-components-v1', 'review_status': 'proposed',
          'description': 'IDS 工坊候选（模擬）：⿹戈旾——戈的筆畫取字體自己的 𢧔（⿹戈春），旾按比例放在春的位置',
          'descriptive_ids': '⿹戈旾', 'font': 'guji-plane0.ttf', 'units_per_em': 1024, 'generator': 'tools/fonts/ids_font_compose.py（模擬專用補充：sim_compose_1978.py）',
          'components': parts, 'donor_glyph_sha256': {'65FE': gsha(f0, '旾')},
          'external_donors': [{'font': 'apps/guji-preview-grid/public/fonts/guji-plane2.ttf', 'glyph_sha256': {'229D4': gsha(f2, '𢧔')}}],
          'approved_glyph': C.freeze(glyph, glyf), 'metrics': {'hmtx': [1024, glyph.xMin], 'vmtx': [1024, 870 - glyph.yMax]},
          'verification': {'note': '候選僅通過工程檢查；包圍結構的比例與位置是模擬時助手定的，需按規範完成同形字搜索與字形審閱後才可正式補錄'},
          'sim_layout': {'scale': SCALE, 'x0': X0, 'y0': Y0, 'analog': 'U+229D4 𢧔'}}
rec = RecordingPen(); glyph.draw(rec, glyf)
result = {'schema': C.SCHEMA, 'generated_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='milliseconds'),
          'ids': '⿹戈旾', 'mode': 'composed', 'existing_cp': None, 'identity': {'candidates': [], 'shape_search': 'pending', 'note': '模擬'},
          'nodes': [], 'warnings': ['包圍結構：戈取自 𢧔、旾縮放並左移，比例為模擬時所定'], 'request': {'ids': '⿹戈旾', 'custom': 'sim_compose_1978', 'scale': SCALE, 'x0': X0, 'y0': Y0},
          'recipe': recipe, 'outline': C.path_of(rec), 'bounds': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
          'source_fonts': {n: C.file_hash(C.FONT_DIR/n) for n in C.FONT_NAMES}, 'svg': C.svg_document(C.path_of(rec), '⿹戈旾'),
          'checks': {'contours': glyph.numberOfContours, 'points': len(glyph.coordinates), 'missing_components': 0, 'source_fonts_unchanged': True, 'production_ready': False},
          'next_steps': ['核對原刻／選用構形與編碼身份', '完成規範 §3.1 同形字搜索及候選複核', '審閱關鍵筆畫、留白與小字號橫豎排', '按補錄規範發布並生成正式留痕']}
if OUT.exists():
    import shutil; shutil.rmtree(OUT)
C.write_package(result, OUT)
print(json.dumps({'output': str(OUT), 'bounds': result['bounds'], 'contours': glyph.numberOfContours}, ensure_ascii=False))
