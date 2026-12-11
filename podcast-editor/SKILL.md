---
name: podcast-editor
description: |
  播客重组台 Skill。用于把多人播客/会议录音整理成可交互的剪辑工作台、录制分析面板，并支持协作审稿和本地多人多轨成片。
  覆盖：腾讯会议多段录音合并 → 转写与说话人确认 → 逐句审稿（必留/必删）→ 按大纲生成方案 → 工作台人工排序 → 本地单轨逐句对齐 → 带尾音预留和淡入淡出渲染。
  核心设计：HTML 模板和确定性数据处理全部交给脚本，LLM 只负责说话人确认、标注冲突处理、方案编排等判断类工作。
agent_created: true
---

# 播客重组台

## 触发条件

- 播客剪辑、播客重组、播客编辑、播客后期
- 会议录音、腾讯会议录音合并、逐字稿重组
- 剪辑清单、剪辑方案、成片方案、审稿稿、必留必删
- 通义听悟、语音识别、SRT 转写、AudioTranscribe
- 重组台、录制分析、剪辑工作台
- 本地录音、多人多轨、声轨对齐、时间校准、文本逐句对齐、淡入淡出

## 核心目标

把多人混音和各自的本地单轨，变成：

1. **逐句审稿稿** — 发给嘉宾标必留/必删
2. **重组台** — 拖拽排序、试听、勾句、导出剪辑清单
3. **录制分析** — 12 个可视化图表，填充词可按说话人筛选
4. **最终成片** — 用各人本地单轨拼成，带尾音预留和淡入淡出

完整 SOP 见 [references/sop.md](references/sop.md)。

## 七阶段工作流

### 阶段 1：合并腾讯会议分段

会议录音因免费版时长限制切成多段时，先合并：

```bash
python merge_meeting_audio.py meeting_parts/*.m4a -o meeting_full.m4a --gap 0
```

产物 `meeting_full.m4a` + `meeting_full.manifest.json`。后续所有时间码以合并轨为准。

### 阶段 2：转写并确认说话人

- 用通义听悟导出带说话人 SRT，或用 AudioTranscribe 逐字稿：
  ```bash
  python transcript_to_srt.py 逐字稿.md -o podcast.srt --s0 小薇 --s1 新元
  ```
- **必须询问用户**：`说话人 1 / 2 / 3` 分别是谁？
- 把真实姓名写回 SRT，并在审稿稿开头写说话人对照表。
- 解析：
  ```bash
  python parse_srt.py podcast.srt -o cues.json --part1-file meeting_full.m4a
  ```

### 阶段 3：导出审稿稿并回写标注

```bash
python export_transcript.py cues.json -o 审稿稿.md
python apply_review_marks.py 审稿稿.md cues.json -o review.json
```

默认让嘉宾在 `[00xx]` 前加数字：`1` = 必留高光句，`0` = 必删避雷句；口水话不标。`export_transcript.py --mark-style emoji` 可切回 ✅/❌ 风格。必删优先；冲突列给用户确认。

### 阶段 4：生成工作台方案

```bash
python build_blocks.py cues.json --review review.json -o blocks.json
python build_html.py blocks.json -c config.json -o ./
```

LLM 按用户给的大纲生成 `config.json` 的 presets：

- 含 `must_delete` 的 block 默认不进任何方案
- 含 `must_keep` 的 block 至少进一套方案
- 大纲决定幕名与幕顺序
- `acts[]` 每幕写 `{"name":"幕名","keys":["块key",...]}`；模板按 `keys.length` 计幕长，写成 `n` 会导致工作台报错。每套预设需唯一 `id`；`presets: []` 会落到自由组合

### 阶段 5：工作台人工排序

左侧卡片拖到右侧目标卡片上半部/下半部插入；拖到空白处不动作。点标题选中插入点，左侧「＋」插到下方。草稿在 localStorage，可导出/导入 JSON。

**试听规则**：点句子时间码只播这一句 `[s,e]`，到句尾自动停；点卡片 ▶ 只播这个块 `[start,end]`，到块尾自动停。工作台不加前后余量，避免听单句时带进前后句子。

**审稿标签**：素材库卡片在「已用」旁显示「高光 / 避雷」tag（来自 `blocks.json` 的 `must_keep / must_delete`），筛选栏可按「全部标注 / 仅高光 / 仅避雷 / 未标注」过滤。

**双向定位**：每张卡片有「◎ 定位位置」。左侧点击滚动到右侧对应卡片（未加入节目单时提示）；右侧点击清空左侧筛选后滚动到素材库原卡片，并高亮 1.5 秒。

**本地逐句工作台**：若需要左侧卡片完全来自个人本地音轨（而不是会议混音转写），按用途分两套：

1. **粗排/审稿**：直接用原始本地 SRT 生成块级卡片，保留原 ASR 句边界，快且稳。
2. **精剪/最终成片**：必须在建工作台之前，按**波形真实静音**切句并重新转写。不要把 `split_local_srt.py` 事后硬切 SRT 当作精剪依据：它会把文字按比例塞进新时间窗，容易出现文字/时间错位、切不干净和尾音。

精剪标准流程（每个本地音频都跑一遍）：

```bash
# 1. 按波形静音段把长句切成音频小块，拼成带间隔的 tape，并记录映射
python prepare_asr_tape.py locals/新元-全段.mp3 locals/新元-全段.srt \
  --tape locals/新元-全段-asr-tape.m4a \
  --manifest locals/新元-全段-asr-tape.manifest.json \
  --max-dur 10 --min-dur 0.8 --pause 0.5

# 2. 用 AudioTranscribe 转写 tape，得到 m:s 或 h:m:s 逐字稿

# 3. 按 manifest 把 tape 时间映射回本地音频时间，生成精修 SRT
python merge_asr_tape.py locals/新元-全段.srt \
  locals/新元-全段-asr-tape.manifest.json \
  tape_transcript.md -o locals/新元-全段-asr.srt

# 4. local_recordings_asr.json 指向 *-asr.srt，再建本地卡片工作台
python build_local_cards.py --locals-config local_recordings_asr.json \
  --edl edl.json --alignment alignment_parts.json --state draft.json \
  --review review_local.json --gap 1.2 --ignore-ref-before 0 \
  --output-dir . --podcast-name "野话本地逐句"
python build_html.py blocks_local_cards.json -c config_local_cards.json \
  -a alignment_local_cards.json --state draft_local_cards.json -o ./
```

切句原则：

- 句子边界优先取波形里的真实静音中点；没有真实静音就不要硬切。
- `--max-dur` 只作为兜底上限，不是目标句长；不要为了"细"牺牲音频完整。
- `--min-dur` 防止切出过短碎片；短句直接保留原始 ASR 边界。
- 同一原始 ASR cue 被切成多个 tape 块时，`merge_asr_tape.py` 会写 `*_asr_meta.json` 记录 `src`；`build_local_cards.py` 会把相邻同 `src` 片段合并回完整句，避免把一句切碎导致尾音/断句。
- 精修 SRT 里的每句必须来自重新 ASR 的真实时间码；不要用静音检测时间直接替换文字时间。

卡片时间就是对应本地文件内时间，delta=0；不要再用会议参考时间加工。本地 SRT 中每个人说的每一句都要生成一张卡片，时间重叠也照常出现在左侧；不要按说话人标签去重或过滤。

草稿映射不要使用会议 ASR 的 `speaker` 字段：它会把插话/开头闲聊归错人，导致映射到错误的本地轨并出现空卡。`build_local_cards.py` 按参考时间在所有本地文件中找候选块，再用文本相似度选择真正说这句话的本地块；`--ignore-ref-before 120` 跳过会议开头的测试/闲聊转写。

下一次审稿必须基于**本地卡片转成的审稿稿**标注 1/0，再作为 `--review` 传回，高光/避雷 tag 才会准确挂到本地卡片上。会议混音转写上的旧标注不能直接当本地卡片标注用。

定稿后导出 TSV 剪辑清单。

### 阶段 6：本地多轨逐句对齐

每个人每段本地录音单独转写成 SRT，准备 `local_recordings.json`：

```json
{
  "小薇": [
    {"file": "locals/xiaowei_p1.mp3", "srt": "locals/xiaowei_p1.srt", "part": 1},
    {"file": "locals/xiaowei_p2.mp3", "srt": "locals/xiaowei_p2.srt", "part": 2}
  ]
}
```

按文本对齐：

```bash
python align_local_text.py --cues cues.json --config local_recordings.json -o alignment.json
```

若会议混音由 4 段拼接，推荐按「本地录音 × 会议 4 段」逐对对齐：

```bash
python align_meeting_parts.py --cues cues.json --config local_recordings.json \
  --boundaries 0,2057.47,4438.30,4985.76,6539.84 -o alignment_parts.json
```

主持人各 4 次对齐；YY 的 3 个本地文件分别与 4 段配对，没有交集的自动跳过。

`alignment.json` 的 `segments[]` 记录每段的 `file / delta / ref_start / ref_end / confidence`。低置信度段需人工核对。

旧的 `align_speaker_tracks.py`（音频长句模板）和 `align_audio.py`（整轨互相关）保留为备选。

### 阶段 7：渲染成片

本地单轨只有自己的声音，所以**只在最终渲染**前后多留一点，并做短淡入淡出防爆音；工作台试听不加余量。推荐用 `render_timeline_audio.py`：先按 EDL 的成片顺序为每位说话人拼一条连续轨（同一人相邻语音不切、不加内部淡入淡出），间隙填静音，最后把多条人轨整体 amix。这样不会出现按句切片导致的尾音重复、0.x 秒空白和重新起头的断裂感。

```bash
python render_local_audio.py 剪辑清单.json \
  --alignment alignment.json \
  --pre-roll 0.15 --post-roll 0.15 --fade 0.03 \
  -o 成片.mp3
```

可选 `--gains loudness_gains.json` 统一各段音量。

**拿到工作台草稿后的混音预处理（必做，顺序不能反）**：

1. **先处理每个人的单轨，确保个人说话自然连续。**  
   只看该 speaker+file 的已选句序列（YY-1/YY-2/YY-3 视为不同轨），中间夹了别人不影响。若后一句与原录音中上一句的源间隔、以及这个人自己累计的剪辑间隔都 ≤ `--gap`（默认 **0.45 秒**，覆盖常见 0.4 秒自然停顿），并且两个句子在节目单中属于**同一 block 或相邻 block**，就合并成一条，像"加长这条音频片段"：in/out 取 min→max，中间直接取该人本地真实音频，不切断、不留空白、不换轨。源位置和这个人自己的累计剪辑位置都不能倒退。

   block 保护按**合并链的最后一个 block**判断，不是只看第一块：所以 `G1 + G2` 后，`G2` 还能继续和 `G3` 合并，多个连续相邻 block 可以合成一条；但不能跳过 block 去和非相邻 block 合并。

2. **再处理多人混音，按 block 对齐。**  
   个人自然连续处理完之后，才看草稿中同一个 block 里有没有其他人的声音。按 block 的相对位置和源时间把各人的片段放到同一成片时间；同一时刻有多个说话人时，各轨同时有声音，重叠处自然混音。不能为了对齐别人而把某个人的自然句重新切碎，也不能只在主轨"挖空"后塞别人声音。

**不要做的事**：

- 不要先切所有人、再试图靠事后对齐补救。
- 不要把说话人的自然停顿切成短片段；没有波形真实静音时不要硬切。
- 不要用成片绝对位置判断同人相邻：夹了别人的句子会误判为不相邻。
- 不要把"是否有别人声音"当成同人合并条件；这两件事独立判断。
- 不要覆盖用户人工微调过的工程；新方案必须另起工程目录。

**重组台排好大 block 顺序后的标准交付链路**（优先于旧 state_to_mix_edl）：

```bash
# 1. block 时间线 EDL：直接使用每句 cue 的 file/local_s/local_e，先同人合并，再多人按 block 对齐
python block_timeline_edl.py 重组台草稿.json \
  --data blocks_grouped_clean_compat.json \
  --output edl_blocks.json --report alignment_report.json \
  --gap 0.45 --overlap-tol 0.05

# 2. 剪映五轨草稿：优先读取 EDL 的 clips，按 target_in/out 放置，按 local_in/out 取本地音频
python build_jianying_multitrack.py --edl edl_blocks.json \
  --alignment alignment_parts.json --gains gains_loudnorm.json \
  --draft-library "JianyingPro Drafts" --name "剪映第二期" \
  --media-base "野话/第二期" --merge-gap 0.45
```

`alignment_report.json` 的 `max_alignment_error` 必须接近 0；如果多人同段的 ref 偏移和 target 偏移不一致，说明 block 对齐有问题，不能直接导出工程。

```bash
python draft_preprocess.py 草稿.json --blocks blocks.json --gap 0.45 \
  --output cues_preprocessed.json --report preprocess_report.json
python state_to_mix_edl.py 草稿.json --blocks blocks.json \
  --output edl.json --report edl_report.json --merge-gap 0.45
python build_jianying_multitrack.py --edl edl.json \
  --alignment alignment_parts.json --gains gains.json \
  --draft-library "JianyingPro Drafts" --name "剪映第二期" --merge-gap 0.45
```

`state_to_edl.py` / `state_to_mix_edl.py` 已内置这一步；`build_jianying_multitrack.py` 在 EDL 层再做一次兜底合并。

## 文件结构

```
~/.workbuddy/skills/podcast-editor/
├── SKILL.md
├── references/
│   ├── sop.md                     # 协作审稿 + 多轨成片完整 SOP
│   ├── workflow.md                # 技术工作流与数据契约
│   └── tongyi-guide.md
├── scripts/
│   ├── merge_meeting_audio.py     # 会议分段合并 + manifest
│   ├── transcript_to_srt.py       # AudioTranscribe 逐字稿 → SRT
│   ├── parse_srt.py               # SRT → cues.json
│   ├── export_transcript.py       # cues.json → 逐句审稿稿
│   ├── apply_review_marks.py      # 审稿稿 → review.json
│   ├── build_blocks.py            # cues.json + review.json → blocks.json
│   ├── build_html.py              # 数据 + 模板 → 两个 HTML
│   ├── align_local_text.py        # 本地多段文本逐句对齐 → alignment.json
│   ├── align_speaker_tracks.py    # 音频长句模板对齐（备选）
│   ├── align_audio.py             # 整轨互相关对齐（备选）
│   ├── prepare_asr_tape.py        # 波形静音切块 → ASR tape + 映射
│   ├── merge_asr_tape.py          # tape 转写映射回本地时间
│   ├── split_local_srt.py         # 仅用于粗看，不用于精剪
│   ├── draft_preprocess.py        # 同轨近邻句合并预处理
│   ├── block_timeline_edl.py      # 重组 block 时间线 → 多轨对齐 EDL
│   ├── state_to_edl.py            # 草稿 → EDL（内置同轨近邻合并）
│   ├── state_to_mix_edl.py        # 草稿 → 重叠混音EDL（内置同轨近邻合并）
│   ├── build_jianying_multitrack.py # EDL → 剪映五轨草稿（EDL层兜底合并）
│   └── render_local_audio.py      # 本地多轨渲染 + 尾音预留 + 淡入淡出
└── assets/
    ├── template-recom.html
    └── template-analysis.html
```

## 数据契约

| 文件 | 产出者 | 内容 |
|---|---|---|
| `meeting_full.manifest.json` | merge 脚本 | 源分段顺序与起点 |
| `cues.json` | parse_srt.py | 逐句：起止秒、说话人、文本、`idx` |
| `review.json` | apply_review_marks.py | `keep` / `delete` / `by_cue` |
| `blocks.json` | build_blocks.py | 内容块 + `must_keep` / `must_delete` |
| `config.json` | LLM + 大纲 | `presets[]`，每套唯一 `id` |
| `alignment.json` | align_local_text.py | `segments[]`（每人多段）、`parts[]`、`tracks[]` |
| 剪辑清单 TSV | 重组台导出 | 每段参考入/出点、本地入/出点、声轨 |

## 省 Token 原则

- 400KB+ HTML 模板只由脚本读取，永不进 LLM 上下文
- LLM 只做说话人确认、标注冲突、方案编排
- 分块、对齐、渲染全部脚本化

## 环境依赖

- 基础流水线：Python 标准库
- 合并/对齐/渲染：`imageio-ffmpeg`，`numpy`（文本对齐只用标准库）
- 音频时长探测：`pymediainfo`（render 脚本用到时）
- 安装：`pip install imageio-ffmpeg numpy pymediainfo`

## 常见错误处理

- **说话人标签不对**：先问用户对照关系，不要猜；改 SRT 后重新 parse
- **审稿标注冲突**：必删优先，同时把冲突句列给用户确认
- **本地段文本锚点不足**：该段 `confidence` 很低时，用一句明确的话人工听写 Δ，并改 `method=manual`
- **拼接处有爆音**：增大 `--fade`（如 0.05s）或 `--pre-roll/--post-roll`
- **片段切得太细、有尾音/断句**：不要事后硬切 SRT；回到音频层，用 `prepare_asr_tape.py` 按波形真实静音切块，重新 ASR 后映射回本地时间，再建工作台。没有真实静音的位置不要强行切成两句。
- **工作台没声音**：内置预览面板通常只发 HTML；用系统浏览器打开本地文件或起 HTTP 服务
