# 草稿变动历史

每页一个 `NNNN.jsonl`，记录这一页在 guji-preview-grid 校对页里被改动的全过程：一行一条 JSON，
只在末尾追加，不改动已有的行。目的在于攒下「草稿 → 每一步校对 → 终稿」的轨迹，日后用它训练
自动校对模型——带上下文的「错字 → 订正」逐处样本、一次校对的改动序列、点提示补字的正例。

写入方是 `apps/guji-preview-grid/scripts/dataset-save-plugin.ts`：编辑器里每次改动都会自动保存，
保存时把改动逐条追加进来。脚本在编辑器之外改 `.gj` 时，由脚本自己把过程追加进来（见「脚本改动」）。
读取与校验用 `datasets/kangxi-gold/scripts/edit_history.py`。

## 入库

历史文件随金标一起入 git，与对应页的 `.gj` 同一批提交，不留在本地。文件只在末尾追加，
每次提交多出的只是新增的行。不要改写、截断或「清理」已有的历史：它是校对过程的留痕，
丢了无法重建。提交前用 `edit_history.py` 过一遍（重放并核对 hash）。

## 记录

| 字段 | 含义 |
| --- | --- |
| `v` | 格式版本，现为 `1`；字段有不兼容改动时递增 |
| `k` | 记录类型：`baseline` / `edit` / `text` |
| `t` | 毫秒时间戳。`edit` 取编辑器里改动发生的时刻，其余取服务端写下的时刻 |
| `hash` | 施行这条记录之后全文的 SHA-256（对 UTF-8 字节），十六进制 |
| `text` | `baseline` / `text` 的全文 |
| `event` | `edit` 的来源：编辑器里是 CodeMirror 的 userEvent，脚本写的是 `script.<名字>` |
| `ops` | `edit` 的改动，见下 |
| `reason` | `text` 的来源，见下 |

- **baseline**：一段链的起点，给出此后的改动所依据的全文。历史文件的第一条；
  `.gj` 在编辑器之外被改过（脚本、git、`ocr-fold`、另一个标签页）之后的第一条也是它。
- **edit**：编辑器里的一步，`ops` 是若干处改动，按顺序施行到上一条记录的状态上。
  每处是 `{ "from": 起始, "to": 结束, "insert": 换成的文本 }`，即把 `[from, to)` 换成 `insert`。
  `event` 常见值：`input.type` 键入与输入法（输入法的中间态 `input.type.compose` 也逐条记）、
  `delete.*` 删除、`paste` 粘贴、`undo` / `redo`、`input.hint` 点提示补 `*` 或圈注、
  `input.heading` 点工具栏「插入标题行」（在页首第一个字头前插入 `#**X部$`）、
  `input.comment` 点工具栏「注释」（在光标处，或选区首行的选区起点与其后各行行首插入 `//：`；一次点击记一条）、
  `input.title-marks` 点工具栏「《》→【】」（书名号归一化：把本页成对的 `《书名》` 逐处换成 `【书名】`，每处换一个字符；一次点击记一条）、
  `input.ring-confirm`、`input.star-confirm` 点「格式化」时自动补上的预览（先于格式化逐处补圈注 `#(标签)`、缺的 `*`，
  每处一条；逐个左键确认的仍记 `input.hint`）、
  `input.format-truncate` 点「格式化」时截去排不进版面的页尾（排在整篇的 `format` 之后，一步一条：把第 9 大列起的
  内容换成留下来的页尾注释行）；
  自定义键位的改动没有事件名，记 `null`。
  脚本自己追加的 `edit` 记 `script.<名字>`（见「脚本改动」）。
- **text**：没有逐处改动的整篇改写，直接给出改写后的全文。`reason` 取值：
  `format` 点了「格式化」；`restore` 恢复了上次离开页面时没写盘的改动；
  `unverified` 送来的改动与磁盘上的文本对不上（通常是另一个标签页先写过）；
  `replace` 没送改动，也没说明来源。

## 脚本改动

脚本在编辑器之外改 `.gj` 时，把过程也记下来，而不是只给应用留下一个新的 `baseline`：

1. 动手之前读这一页的历史，取最后一条记录的 `hash`。
2. 先替换 `.gj`（写临时文件、`fsync`、改名），随后在历史末尾追加：最后一条的 `hash` 不等于替换前
   文件的 SHA-256（或还没有历史）时，先追加一条 `baseline`（替换前的全文），再追加一条 `edit`——
   `event` 记 `script.<名字>`，`ops` 按同一格式逐处给出改动（UTF-16 偏移，按顺序施行），
   `hash` 是替换后全文的 SHA-256。
3. 文件在先、历史在后：两步之间中断，最坏是这次改动在历史里退化成一个没有过程的 `baseline`
   （应用下次保存时会补上）；反过来则历史里会有一条与文件对不上的 `edit`。
4. 写完用 `edit_history.py --pages N` 重放核对。`ops` 与 `hash` 直接用它的 `utf16`、`apply_ops`、
   `text_hash` 来算，位置才不会在扩展区汉字之后错位。
5. 脚本改过一页之后，开着这一页的编辑器标签页要重新载入；否则下一次改动会把编辑器里的旧全文
   写回磁盘（历史里是一条 `unverified` 的 `text`），脚本的改动要从历史里找回。

第一次这样记的是 2026-12-07 把 44 页里的描述式生僻字换成字位（`script.descriptive-chars`，
一页一条、逐处 `ops`）：`docs/research/evidence/2026-12-07-descriptive-chars-copy/scripts/apply_text.py`。

## 读法

- 一页的历史是一条线：从 `baseline` 的全文起，依次施行每条 `edit` 的 `ops`，遇到 `text` 就换成它的
  全文，遇到新的 `baseline` 就换成它的全文（中间那一步是编辑器之外发生的，没有过程）。
  任何一条之后的全文都可以由 `hash` 核对；最后一条的状态就是 `.gj` 当时在磁盘上的内容。
- **位置是 UTF-16 偏移**，与编辑器、JS 字符串的下标一致。扩展区汉字（𠀤 等）占两个单位，
  而 Python 字符串按码点索引，直接用 Python 下标切片会在这些字之后错位。
  `edit_history.py` 全程在 UTF-16 字节上切片，可以直接照它的办法写。

```sh
python3 -I datasets/kangxi-gold/scripts/edit_history.py                       # 全部页：记录构成与校验结果
python3 -I datasets/kangxi-gold/scripts/edit_history.py --pages 312,320-325   # 只看这些页
python3 -I datasets/kangxi-gold/scripts/edit_history.py --pages 312 --states  # 逐条列出重放出的全文
```

## 边界

- 只记自动保存上线（2026-11-25）之后的改动；此前已经校对过的页没有历史。
- 编辑器之外的改动只有结果（新的 `baseline`），没有过程。
- 同一页若在两个标签页里同时改，后写的会覆盖先写的（与从前的手动保存一样），历史里表现为
  一条 `unverified` 的 `text` 或一个新的 `baseline`。
- 右键删除提示（表示「这里不用补」）不动文本，不在这份历史里。
