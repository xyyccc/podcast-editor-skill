# 播客重组台技术工作流

面向 AI/脚本执行的技术说明。产品级 SOP 见 [sop.md](sop.md)。

## 总览

| 阶段 | 执行者 | 输入 → 产物 |
|---|---|---|
| 1 会议分段合并 | 脚本 | 多段会议录音 → `meeting_full.m4a` + manifest |
| 2 转写与说话人确认 | LLM + 脚本 | 音频 → SRT → `cues.json` |
| 3 审稿标注 | 嘉宾 + 脚本 | `cues.json` → `审稿稿.md` → `review.json` |
| 4 方案生成 | LLM + 脚本 | 大纲 + review → `blocks.json` + `config.json` |
| 5 工作台迭代 | 用户 | 数据 → HTML → TSV 剪辑清单 |
| 6 本地多轨对齐 | 脚本 | 本地 SRT + `cues.json` → `alignment.json` |
| 7 渲染 | 脚本 | TSV + alignment → 成片 mp3 |

## 阶段 1：会议分段合并

```bash
python merge_meeting_audio.py meeting_parts/*.m4a -o meeting_full.m4a --gap 0
```

脚本用 ffmpeg `concat` filter 重新编码，输出 manifest：

```json
{
  "output": "meeting_full.m4a",
  "gap": 0.0,
  "segments": [
    {"file": "meeting_parts/a.m4a", "index": 1, "start_hint": 0.0}
  ]
}
```

`start_hint` 只是提示值；真正时间码以合并后转写为准。

## 阶段 2：转写与说话人确认

- AudioTranscribe 逐字稿 → SRT：`transcript_to_srt.py --s0 姓名 --s1 姓名`
- SRT → cues：`parse_srt.py podcast.srt -o cues.json --part1-file meeting_full.m4a`

LLM 只读前 20–30 条 cue，询问用户确认说话人标签对应关系，然后把真名写回 SRT 和审稿稿对照表。

## 阶段 3：审稿标注

```bash
python export_transcript.py cues.json -o 审稿稿.md
python apply_review_marks.py 审稿稿.md cues.json -o review.json
```

审稿稿行格式：

```text
[0001] [新元] 00:00:08.500 大家好，欢迎来到野话
1 [0002] [小薇] 00:00:12.300 我是小薇
0 [0003] [新元] 00:00:13.900 这是我们的第一期
```

`review.json`：

```json
{
  "total_cues": 606,
  "keep": [2],
  "delete": [3],
  "by_cue": {"2": "keep", "3": "delete"}
}
```

同一句既标必留又标必删时，SOP 层要求必删优先并把冲突列给用户确认。

## 阶段 4：方案生成

```bash
python build_blocks.py cues.json --review review.json -o blocks.json
```

`build_blocks.py` 会给每个 cue 加 `idx` 和 `review`，给每个 block 加：

- `must_keep`：块内必留句数量
- `must_delete`：块内必删句数量

LLM 生成 `config.json` 时：

- `must_delete > 0` 的块默认排除
- `must_keep > 0` 的块优先纳入
- presets 每条需唯一 `id`；空数组会落到自由组合

## 阶段 5：工作台

```bash
python build_html.py blocks.json -c config.json -a alignment.json -o ./
```

`--state draft.json` 可内嵌草稿，便于分享。模板支持导出/导入草稿 JSON。

试听走精确区间：点 cue 时间码播放 `[s,e]`，点 ▶ 播放块 `[start,end]`，到尾自动暂停；工作台不做 pre/post roll。

用户定稿后从重组台导出 TSV。TSV 每行含：参考入/出点、本地入/出点、所用声轨、标题。

## 阶段 6：本地多轨文本对齐

每人每段本地录音单独转写成 SRT，配置：

```json
{
  "小薇": [
    {"file": "locals/xiaowei_p1.mp3", "srt": "locals/xiaowei_p1.srt", "part": 1},
    {"file": "locals/xiaowei_p2.mp3", "srt": "locals/xiaowei_p2.srt", "part": 2}
  ]
}
```

```bash
python align_local_text.py --cues cues.json --config local_recordings.json -o alignment.json
```

脚本把本地 cue 文本规范化（去标点、去空格、去短语气词），用 `difflib.SequenceMatcher` 在参考逐字稿里找匹配块，多句求 `Δ = ref_start - local_start` 的中位数。

输出：

```json
{
  "tracks": [{"speaker": "小薇", "file": "...", "delta": 1.29, "method": "text"}],
  "parts": {"小薇": {"1": {"file": "...", "delta": 1.29}}},
  "segments": [
    {
      "speaker": "小薇", "segment": 1,
      "file": "locals/xiaowei_p1.mp3",
      "delta": 1.29, "method": "text", "confidence": 0.83,
      "matched": 41, "local_cues": 50,
      "local_start": 1.2, "local_end": 4701.4,
      "ref_start": 2.49, "ref_end": 4702.69
    }
  ]
}
```

低置信度段（锚点少于 2 或文本太短）需人工核对并改 `method=manual`。

## 阶段 7：渲染

```bash
python render_local_audio.py 剪辑清单.json \
  --alignment alignment.json \
  --pre-roll 0.15 --post-roll 0.15 --fade 0.03 \
  --gains loudness_gains.json \
  -o 成片.mp3
```

渲染器按说话人 + 参考时间选对应本地段：

```text
local_in  = ref_in  - delta - pre_roll
local_out = ref_out - delta + post_roll
```

首尾 `afade`，避免直接硬切产生爆音。若某句没有本地轨，回落到同一人的其它段或会议混音。

同一本地文件里若相邻段的预留区间重叠，渲染器会合并为一个 clip（取 `min(local_in)` 到 `max(local_out)`），内部不再切分、不再加淡入淡出——相当于直接用这一整段本地录音。

## 依赖

- 标准库：parse / build / review / text alignment
- `imageio-ffmpeg`：merge / render
- `numpy`：音频模板对齐备选脚本
- `pymediainfo`：部分素材探测

## 文件结构

```
工作目录/
├── meeting_parts/
├── meeting_full.m4a
├── meeting_full.manifest.json
├── podcast.srt
├── cues.json
├── 审稿稿.md
├── review.json
├── blocks.json
├── config.json
├── alignment.json
├── locals/
├── 播客-重组台.html
├── 播客-录制分析.html
└── 成片.mp3
```
