# 播客重组台 Skill（podcast-editor）

把播客逐字稿（带说话人的 SRT，或 AudioTranscribe 的 `[起,止,说话人]` 逐字稿）变成**可拖拽剪辑的重组台**和**录制分析面板**——两个零依赖的独立 HTML 文件。

这是一个面向 AI 编程助手（Claude Code / 兼容 SKILL.md 规范的 agent）的 skill：AI 负责对话引导和需求判断，确定性数据处理全部交给脚本，**大体积模板永远不进 LLM 上下文**。

---

## 它解决什么问题

录了两三个小时的播客，怎么剪成一期 20–40 分钟的节目？

1. 用通义听悟或 AudioTranscribe 得到带时间戳、带说话人的逐字稿；
2. 脚本逐句解析、按间隔和说话人变化聚合成"内容块"，区分有效内容、录制间隙闲聊、场外发言；
3. AI 与用户确认目标时长、主题方向、受众、规避内容，生成若干套成片方案；
4. 生成两个 HTML 工具，用户在浏览器里拖拽、试听、勾句、导出——给剪辑师精确到 0.1 秒的时间码清单，给审稿人重排后的逐字稿。

## 两个产物

### ① 重组台（template-recom.html）

- **预设方案**：任意套只读节目单，按"幕"组织；无预设时自动落到自由组合，不白屏
- **自由组合**：左侧卡片可直接拖到右侧目标卡片**上半部/下半部**插入；拖到空白处不动作；右侧内部可拖拽排序
- **选中插入点**：点右侧卡片标题选中（显示"插入点"），左侧「＋」插到它下方；草稿不会被清空
- **逐句试听**：点任意时间码，播放器跳到对应音频位置；多段录音自动切换文件与段内时间码
- **本地声轨优先**：谁提供本地录音就优先用谁的，没提供的人回落混合音轨；试听和导出自动减去 Δ 偏移
- **垫句删剪（skip）**：打乱原始顺序后悬空的承接句默认剪除并以删除线展示，时长与导出自动扣除
- **实时时长表**：目标区间从 `config.json` 的 `target_duration` 读取，不再写死 60–90 分钟
- **两种导出**：剪辑清单（TSV，参考入/出点 + 校准后的本地入/出点 + 所用声轨）、重排逐字稿（Markdown）

所有编辑自动保存在浏览器 localStorage；深色/浅色主题自适应。

### ② 录制分析（template-analysis.html）

12 个纯前端 SVG 可视化图表：话轮分布、时间占比、无效内容原因、填充词统计、节奏密度、话题集中度等。

节目名、说话人、主题数、方案数、目标时长均从真实数据读取；**填充词统计按说话人堆叠**，可用下拉框只看某一个人；多段录音的时间轴按真实段起点绘制。

## 快速开始

```bash
git clone https://github.com/linkc-skills/podcast-editor-skill.git
cp -R podcast-editor-skill/podcast-editor ~/.claude/skills/
```

对 AI 说「播客剪辑」「重组台」「逐字稿重组」「本地录音对齐」等关键词即可触发（完整触发词见 [SKILL.md](podcast-editor/SKILL.md)）。

### 手动跑脚本

```bash
cd podcast-editor/scripts

# 1a. 已有 SRT → cues.json（多段录音用 --partN-file 指定文件）
python3 parse_srt.py podcast.srt -o cues.json \
  --part1-file POD00001.m4a --part2-file POD00002.m4a

# 1b. 或：AudioTranscribe 逐字稿 → SRT → cues.json
python3 transcript_to_srt.py 逐字稿.md -o podcast.srt --s0 小薇 --s1 新元 \
  --offset 5074.95   # 第二段拼接偏移，仅多段时需要
python3 parse_srt.py podcast.srt -o cues.json --part1-file POD00001.m4a --part2-file POD00002.m4a

# 2. 句子 → 内容块
python3 build_blocks.py cues.json -o blocks.json

# 3.（可选）本地单轨对齐：按说话人长句模板逐段求 Δ
python3 align_speaker_tracks.py --cues cues.json \
  --reference 1=POD00001.m4a --reference 2=POD00002.m4a \
  --track 小薇:1=小薇P1.mp3 --track 小薇:2=小薇P2.mp3 \
  --track 新元:1=新元P1.mp3 --track 新元:2=新元P2.mp3 \
  -o alignment.json

# 4. 注入模板，生成两个 HTML
python3 build_html.py blocks.json -c config.json -a alignment.json -o ./
```

`-a` 可省略；省略时全部用混合音轨。生成的 HTML 和音频文件放同一目录，用系统浏览器打开即可。内置预览面板通常只发 HTML、不发音频，试听请用本地文件或起一个 HTTP 服务。

## 工作流全景

| 阶段 | 执行者 | 内容 |
|---|---|---|
| 1. 数据准备 | 用户 + 脚本 | 逐字稿 → SRT → `parse_srt.py` → `build_blocks.py` |
| 2. 需求确认 | AI 对话（3–4 个问题） | 目标时长 / 主题方向 / 受众 / 规避内容 → `config.json` |
| 3. 声轨对齐 | 脚本（可选） | `align_speaker_tracks.py` 或 `align_audio.py` → `alignment.json` |
| 4. 生成工具 | 脚本（零 Token） | `build_html.py` 把数据注入模板 |
| 5. 迭代 | 用户自助（零 Token） | 浏览器里拖拽微调、导出；改数据或需求后重跑脚本 |

各阶段详见 [references/workflow.md](podcast-editor/references/workflow.md)；通义听悟导出见 [references/tongyi-guide.md](podcast-editor/references/tongyi-guide.md)。

## 数据契约

| 文件 | 产出者 | 内容 |
|---|---|---|
| `cues.json` | `parse_srt.py` | 逐句：起止秒、说话人、文本、`parts` 分段信息 |
| `blocks.json` | `build_blocks.py` | 内容块：`key / part / start / end / kind / title / theme / star / note / skip[] / cues[] / parts / audio` |
| `config.json` | AI 需求对话 | 播客名、目标时长、受众、规避清单、`presets[]`（每套 = 幕名 + 块序列） |
| `alignment.json` | 对齐脚本（可选） | `tracks[]`（全局 Δ）+ `parts`（按段/说话人的 file / delta / method / confidence） |

模板通过 `const D = __DATA__;` 接收数据——**仓库中的模板不含任何节目内容**。

## 省 Token 的设计原则

| 操作 | 谁执行 | 原因 |
|---|---|---|
| SRT 解析、分块、对齐、HTML 注入 | Python 脚本 | 确定性文本/音频处理，不需要 LLM |
| 400KB+ HTML 模板 | 只被脚本读取 | **永远不进 LLM 上下文** |
| 数据可视化 | 浏览器端 JS | 零 Token |
| 对话引导、需求分析、方案编排 | LLM | 只保留判断类工作，控制在 3–4 轮 |

## 目录结构

```
podcast-editor/
├── SKILL.md
├── references/
│   ├── workflow.md
│   └── tongyi-guide.md
├── scripts/
│   ├── transcript_to_srt.py      # AudioTranscribe 逐字稿 → SRT（支持 --offset 拼接）
│   ├── parse_srt.py              # SRT → cues.json（多段识别）
│   ├── build_blocks.py           # cues.json → blocks.json（含 parts/audio）
│   ├── align_audio.py            # 整轨互相关对齐 → alignment.json
│   ├── align_speaker_tracks.py   # 按说话人长句模板逐段对齐 → alignment.json
│   └── build_html.py             # 数据 + 模板 → 两个 HTML
└── assets/
    ├── template-recom.html
    └── template-analysis.html
```

## 已知限制

- 本地单轨需是单人录音；多人混在一起的录音请用整轨互相关或先做声源分离。
- 音频文件名默认 `POD00001.*` / `POD00002.*`，可用 `--part1-file` / `--part2-file` 覆盖。
- 模板的试听依赖同目录音频；内置预览服务若只转发 HTML，请用系统浏览器或本地 HTTP 服务打开。
- 默认分块规则按"时间间隔 3 秒 + 说话人变化 + 最大 300 秒"，碎片化时可调 `--gap` / `--max-dur`。

## 依赖

- 基础流水线只用 Python 标准库。
- 自动对齐需要 `numpy` 与 `imageio-ffmpeg`（或 PATH 中的 `ffmpeg`）：`pip install numpy imageio-ffmpeg`。
- 没有本地录音时跳过对齐步骤，也能生成完整工作台。
