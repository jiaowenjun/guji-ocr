# -*- coding: utf-8 -*-
"""index.css after the write: the plane0 @font-face gets the cache stamp the patch tool recorded (patch-results.jsonl:
cache_version) and its comment names the new code point. The stamp is taken from the tool's record, not typed, and the
old one is checked against the registry's previous history (the E739 event's cache stamp).

    python3 cache_stamp.py          (system python3 is enough; run once — a second run finds the new stamp already there)"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REPO, T  # noqa: E402

CSS = REPO / 'apps/guji-preview-grid/src/index.css'
FONT = 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'
OLD_MARK = '、U+E720–E739 v1（草稿页描述式生僻字 D 类 26 字，按页序分配，2026-12-05；逐字构形见 pua-registry.json 与补录 Changelog）：均仅在小字字体收录。 */'
NEW_MARK = ('、U+E720–E739 v1（草稿页描述式生僻字 D 类 26 字，按页序分配，2026-12-05；逐字构形见 pua-registry.json 与补录 Changelog）、'
            'U+E740 v1〈⿰氏攵〉（@3010 草稿页描述式生僻字，单字补录，2026-12-07）：均仅在小字字体收录。 */')
assert NEW_MARK.count('\u2ff0') == 1 and '\u23d8c' not in NEW_MARK


def main():
    rec = json.loads((EVID / 'patch-results.jsonl').read_text(encoding='utf-8').splitlines()[-1])
    assert rec['returncode'] == 0 and rec['result']['font'] == FONT
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    e740 = next(g for g in reg['glyphs'] if g['cp'] == 'E740')
    new = e740['history'][-1]['cache_version']                 # the tool records the stamp in the registry's history event
    assert rec['cmd'].endswith('--cache-version ' + new) and new.endswith('-e740-1')
    e739 = next(g for g in reg['glyphs'] if g['cp'] == 'E739')
    # the 2026-12-05 batch recorded only its own part of the stamp (e720-1 … e739-1); the CSS stamp is that part appended to the earlier one
    batch_part = e739['history'][-1].get('cache_version')
    assert batch_part and batch_part.startswith('e720-1') and batch_part.endswith('-e739-1')
    text = CSS.read_text(encoding='utf-8')
    pat = re.compile(r'url\("/fonts/guji-plane0\.ttf\?v=([^"]+)"\)')
    found = pat.findall(text)
    assert len(found) == 1, found
    old = new[:-len('-e740-1')]
    if found[0] == new:
        assert NEW_MARK in text and OLD_MARK not in text
        print('already stamped:', new[-20:])
        return
    assert found[0] == old and old.endswith(batch_part) and 'e740' not in old, ('the stamp in index.css does not continue the E739 event', found[0][-30:], batch_part[-30:])
    assert text.count(OLD_MARK) == 1 and NEW_MARK not in text
    text = pat.sub(f'url("/fonts/guji-plane0.ttf?v={new}")', text).replace(OLD_MARK, NEW_MARK)
    CSS.write_text(text, encoding='utf-8')
    print('stamp', old[-16:], '→', new[-24:], '| comment names U+E740')


if __name__ == '__main__':
    main()
