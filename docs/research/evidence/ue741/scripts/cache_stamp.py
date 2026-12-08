# -*- coding: utf-8 -*-
"""index.css after the write: the plane0 @font-face gets the cache stamp the patch tool recorded (patch-results.jsonl and
the registry entry's history: cache_version) and its comment names the new code point after U+E740's. The stamp is taken
from the tool's record, not typed; the old one is checked against the registry's previous event (the E740 write) and
against the E740 comment already in the file. Only these two substrings are replaced: another session may have its own
uncommitted change in the same file (the large font's stamp), which is left as it is.

    python3 cache_stamp.py          (system python3 is enough; run once — a second run finds the new stamp already there)"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REPO, RIGHT, T  # noqa: E402

CSS = REPO / 'apps/guji-preview-grid/src/index.css'
FONT = 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'
MINE = f"{T['code']} v1〈⿰火{RIGHT}〉（@{T['page']} 草稿页描述式生僻字，单字补录，2026-12-08）"
# the tail of the comment as the E740 event left it: the U+E740 item closes the list
TAIL = re.compile(r"(U\+E740 v1〈⿰氏攵〉（@3010 草稿页描述式生僻字，单字补录，2026-12-07）)：均仅在小字字体收录。 \*/")
assert '\u2ff0\u6c0f\u6535' in TAIL.pattern and '\u2ff0\u706b' in MINE and MINE.startswith('U+E741 v1')


def main():
    rec = json.loads((EVID / 'patch-results.jsonl').read_text(encoding='utf-8').splitlines()[-1])
    assert rec['returncode'] == 0 and rec['result']['font'] == FONT
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in reg['glyphs'] if g['cp'] == 'E741')
    new = entry['history'][-1]['cache_version']                 # the tool records the stamp in the registry's history event
    assert rec['cmd'].endswith('--cache-version ' + new) and new.endswith('-e741-1')
    prev = next(g for g in reg['glyphs'] if g['cp'] == 'E740')
    prev_part = prev['history'][-1].get('cache_version')
    assert prev_part and prev_part.endswith('-e740-1') and '-e739-1-e740-1' in prev_part      # the E740 write recorded the whole stamp it was given
    text = CSS.read_text(encoding='utf-8')
    pat = re.compile(r'url\("/fonts/guji-plane0\.ttf\?v=([^"]+)"\)')
    found = pat.findall(text)
    assert len(found) == 1, found
    old = new[:-len('-e741-1')]
    if found[0] == new:
        assert MINE in text and len(TAIL.findall(text)) == 0
        print('already stamped:', new[-20:])
        return
    assert found[0] == old == prev_part and 'e741' not in old, ('the stamp in index.css does not continue the E740 event', found[0][-30:], prev_part[-30:])
    assert len(TAIL.findall(text)) == 1 and MINE not in text
    text = pat.sub(f'url("/fonts/guji-plane0.ttf?v={new}")', text)
    text = TAIL.sub(lambda m: m.group(1) + '、' + MINE + '：均仅在小字字体收录。 */', text)
    assert MINE in text and len(pat.findall(text)) == 1
    CSS.write_text(text, encoding='utf-8')
    print('stamp', old[-16:], '→', new[-24:], '| comment names U+E741')


if __name__ == '__main__':
    main()
