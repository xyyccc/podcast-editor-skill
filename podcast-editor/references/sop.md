# 播客剪辑 SOP（协作审稿 + 本地多轨成片）

适用：腾讯会议多人混音、无 VIP 导致会议录音被切成多段；参与者另有自己的本地单轨录音（起点不同、可能中途暂停，一人多段）；最终成片必须用各人本地录音拼成。

## 一句话流程

**合并会议分段 → 转写并确认说话人 → 导出逐句审稿稿 → 嘉宾标必留/必删 → AI 按大纲和标注生成方案 → 工作台人工排序 → 本地多轨逐句对齐 → 带预留尾音和淡入淡出渲染成片。**

---

## 阶段 0：输入与命名

工作目录建议：

```
meeting_parts/       # 腾讯会议导出的多段混音
transcript/          # 合并后音频的逐字稿与审稿稿
locals/              # 嘉宾各自的本地单轨录音与其转写
output/              # 工作台、对齐文件、成片
```

统一规则：

- 会议混音合并后叫 `meeting_full.m4a`。
- 本地录音用 `姓名_p1.mp3`、`姓名_p2.mp3`；对应转写用 `姓名_p1.srt`。
- 所有时间码默认以**合并后的会议混音**为参考时间轴。

---

## 阶段 1：合并腾讯会议分段录音

腾讯会议免费版会把长录音切成多段。先把它们按顺序拼成一条参考音轨，后续转写、审稿、时间码都以它为准。

```bash
python merge_meeting_audio.py meeting_parts/*.m4a \
  -o meeting_full.m4a --gap 0
```

产物：

- `meeting_full.m4a`：合并后的参考音轨
- `meeting_full.manifest.json`：每段源文件的顺序和在合并轨里的起始提示

注意：

- 文件顺序必须按录制顺序传参；用通配符前先 `ls` 看一眼。
- 默认 `--gap 0`；若会议分段之间有明显停顿且想保留，可设 `--gap 0.2`。
- 合并只做一次；之后不要再改源分段顺序，否则时间码全部失效。

---

## 阶段 2：转写 + 确认说话人

1. 对 `meeting_full.m4a` 做语音转写。可用通义听悟导出 SRT，也可用 AudioTranscribe 得到 `[起,止,说话人]` 逐字稿后转 SRT：
   ```bash
   python transcript_to_srt.py 逐字稿.md -o podcast.srt --s0 小薇 --s1 新元
   ```
2. **必须先问用户**：`说话人 1 / 2 / 3` 分别是谁？用户能从对话内容判断。得到答案后，把真实姓名写回 SRT 的 speaker 字段。
3. 在审稿文档开头写一张说话人对照表：
   ```markdown
   | 转写标签 | 真实姓名 | 角色 |
   |---|---|---|
   | 说话人 1 | 新元 | 主持 |
   | 说话人 2 | 小薇 | 嘉宾 |
   ```
4. 生成结构化数据：
   ```bash
   python parse_srt.py podcast.srt -o cues.json --part1-file meeting_full.m4a
   ```

这一步只让 LLM 读前 20–30 条 cue 做判断，不加载全文。

---

## 阶段 3：导出逐句审稿稿，交给嘉宾标注

导出带行号的 Markdown：

```bash
python export_transcript.py cues.json -o 审稿稿.md
```

发给所有参与者，请他们在句首加标记：

- 在 `[00xx]` 前加 `1`：这句是**一定要留的高光句**
- 在 `[00xx]` 前加 `0`：这句是**一定不要的避雷句**
- **不标**：口水话和普通聊天句子不用标，由 AI 和大纲决定
- 旧风格 `✅必留` / `❌必删` 也兼容；导出时用 `export_transcript.py --mark-style emoji` 切换

也可以写 `MUST_KEEP` / `MUST_DELETE` / `保留` / `删除`。**不要改句子内容和 `[0001]` 序号。**

收齐后回写：

```bash
python apply_review_marks.py 审稿稿.md cues.json -o review.json
```

`review.json` 结构：

```json
{
  "total_cues": 606,
  "keep": [12, 45],
  "delete": [8, 99],
  "by_cue": {"8": "delete", "12": "keep"}
}
```

冲突处理：同一句同时被标必留和必删时，**必删优先**，并把冲突句列给用户确认。

---

## 阶段 4：大纲 + 标注 → 生成工作台方案

用户提供：

1. 节目大纲（几幕、每幕想聊什么）
2. 嘉宾标好的审稿稿（或 `review.json`）
3. 目标时长与规避内容

执行：

```bash
python build_blocks.py cues.json --review review.json -o blocks.json
```

`blocks.json` 里每个 cue 会多一个 `review` 字段；每个 block 会多 `must_keep` / `must_delete` 计数。

LLM 生成 `config.json` 的 presets 时遵守：

- `must_delete > 0` 的 block 默认排除；确需保留其中某句，必须在 note 里说明原因
- `must_keep > 0` 的 block 优先纳入至少一套方案
- 大纲决定"幕"的名称和顺序；标注只决定句子的去留优先级，不改变幕的顺序

然后生成工作台：

```bash
python build_html.py blocks.json -c config.json -o ./
```

---

## 阶段 5：工作台人工排序

用户在重组台里：

- 左侧卡片拖到右侧目标卡片上半部/下半部插入；拖到空白处不动作
- 点右侧卡片标题选中"插入点"，左侧「＋」插到它下方
- 右侧内部拖拽排序，勾句删除，试听，导出
- **试听默认精确**：点时间码只播这一句，句尾自动停；点 ▶ 只播整块，块尾自动停。工作台不加前后余量

草稿保存在浏览器 localStorage；可用「导出草稿 / 导入草稿」传给别人继续调整。

定稿后导出剪辑清单（TSV），它包含每段的参考入/出点和说话人。

---

## 阶段 6：本地多轨逐句对齐

每个人都有本地单轨，且可能因为暂停而分成多段。先对**每一段本地录音单独转写**：

```bash
# 用 AudioTranscribe 对每个 mp3 转写，转成 SRT：
python transcript_to_srt.py xiaowei_p1_transcript.md -o locals/xiaowei_p1.srt
python transcript_to_srt.py xiaowei_p2_transcript.md -o locals/xiaowei_p2.srt
```

准备 `local_recordings.json`：

```json
{
  "小薇": [
    {"file": "locals/xiaowei_p1.mp3", "srt": "locals/xiaowei_p1.srt", "part": 1},
    {"file": "locals/xiaowei_p2.mp3", "srt": "locals/xiaowei_p2.srt", "part": 2}
  ],
  "新元": [
    {"file": "locals/xinyuan_p1.mp3", "srt": "locals/xinyuan_p1.srt", "part": 1}
  ]
}
```

按文本逐句对齐：

```bash
python align_local_text.py --cues cues.json \
  --config local_recordings.json -o alignment.json
```

脚本拿本地转写里的句子去参考逐字稿里找相同句，按多句锚点求中位数得到每段的 `Δ`：

```text
reference_time = local_time + Δ
local_time = reference_time - Δ
```

`alignment.json` 里会有 `segments[]`，每段记录：

- `file`：本地音频
- `delta`：时间偏移
- `local_start` / `local_end` / `ref_start` / `ref_end`：该段有效覆盖范围
- `confidence`：匹配到的锚点比例

如果某段本地录音转写太短、没有足够锚点，脚本会报错；此时手动听一句，用 `--offset` 思路在 JSON 里把该段 `delta` 写成手填值，`method` 改为 `manual`。

---

## 阶段 7：带预留尾音与淡入淡出渲染

**注意：前后余量只用于最终渲染，不用于工作台试听。** 本地单轨只有自己的声音，前后多留一点不会串进别人。为避免接入/退出时的"呲呲"声：

- 入点前多留 **0.15s**
- 出点后多留 **0.15s**
- 首尾各做 **0.03s** 淡入/淡出

```bash
python render_local_audio.py 剪辑清单.json \
  --alignment alignment.json \
  --pre-roll 0.15 --post-roll 0.15 --fade 0.03 \
  -o 成片.mp3
```

渲染规则：

- 默认只用当前说话人的本地轨；先按说话人 + 时间范围选对应本地段，找不到时用同一人的其它段
- 只有当参考逐字稿里其他人在该片段时间窗内**真的有句子重叠**时，才把那些人的本地轨一起 `amix`，不要把所有轨无脑混进去（别人错位几秒会变噪音）
- 段间不额外加转场；预留的尾音和短淡入淡出足以消除爆音
- 如果相邻段加完余量后在**同一个本地文件**里重叠，直接取这部分的**一整段本地录音**，不在重叠处硬切、也不加内部淡入淡出
- 如需统一响度，可传 `--gains loudness_gains.json`

---

## 数据契约速查

| 文件 | 产出者 | 作用 |
|---|---|---|
| `meeting_full.m4a` | `merge_meeting_audio.py` | 合并后的参考音轨 |
| `meeting_full.manifest.json` | 同上 | 源分段顺序与起点 |
| `podcast.srt` / `cues.json` | 转写 / `parse_srt.py` | 参考逐句时间码 |
| `审稿稿.md` / `review.json` | 导出 / 回写脚本 | 嘉宾必留必删标注 |
| `blocks.json` | `build_blocks.py --review` | 带审稿标记的内容块 |
| `config.json` | LLM + 大纲 | 方案预设 |
| `alignment.json` | `align_local_text.py` | 本地多段与参考轨的偏移 |
| `成片.mp3` | `render_local_audio.py` | 最终音轨 |

## 质量检查清单

- [ ] 会议分段合并后，随机抽 2 个分段边界，听一下有没有漏段或重复
- [ ] 说话人对照表已写进审稿稿，且 SRT 里是真名
- [ ] 所有必删句都没有出现在任何 preset 里
- [ ] 所有必留句至少出现在一套 preset 里
- [ ] 工作台定稿已导出 TSV
- [ ] 每段本地录音都有文本锚点，低置信度段已人工核对
- [ ] 成片随机抽 5 个拼接点，确认没有"呲呲"爆音
