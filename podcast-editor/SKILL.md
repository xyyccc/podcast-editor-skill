---
name: podcast-editor
description: |
  播客重组台 Skill。用于将播客逐字稿（带说话人的 SRT，或 AudioTranscribe 的 [起,止,说话人] 逐字稿）一键转换为可交互的播客剪辑工作台（重组台 + 录制分析面板）。
  支持可选的本地个人声轨：以会议混合音轨为参考，自动或手动对齐各人本地录音的时间偏移；剪辑时优先用本地声轨，没提供的人回落到混合音轨。
  全流程覆盖：逐字稿 → SRT → 结构化数据 → 4 个剪辑需求问题 → 声轨对齐 → 生成带拖拽重组、试听、时间校准、方案预设的独立 HTML 工具。
  核心设计目标是节省 Token：HTML 模板和确定性数据处理全部用脚本完成，LLM 只负责对话引导、需求分析和规则生成。
agent_created: true
---

# 播客重组台

## 触发条件

当用户提到以下任一关键词时触发本 Skill：
- 播客剪辑、播客重组、播客编辑、播客导播、播客后期
- 逐字稿重组、素材重组、音频重组
- 剪辑清单、剪辑方案、成片方案
- 通义听悟、语音识别、SRT 转写
- 重组台、录制分析、剪辑工作台
- 播客制作流程、播客工具
- 本地录音、声轨对齐、时间校准、时间码对齐、多轨剪辑

## 核心目标

将用户通过通义听悟转写得到的播客逐字稿（SRT + 音频），通过**脚本流水线**转换为两个独立的 HTML 工具：

1. **重组台** — 可拖拽排序的素材卡片、试听跳转、任意套预设方案、自由组合、导出剪辑清单和逐字稿
2. **录制分析** — 11 个 SVG 可视化图表（话轮分布、时间占比、无效内容原因、填充词统计、节奏密度、话题集中度等）。所有节目名、说话人、主题数、方案数、目标时长均从真实数据读取；填充词统计按说话人堆叠，并可用下拉框只看某一个人。

## 设计原则（节省 Token）

| 操作 | 谁执行 | 为什么 |
|------|--------|--------|
| SRT 解析 | `parse_srt.py` 脚本 | 纯文本处理，不需要 LLM |
| Cue 聚合成 Blocks | `build_blocks.py` 脚本 | 基于规则 + 可选 LLM 生成的主题映射 |
| HTML 生成 | `build_html.py` 脚本 | 模板注入，400KB+ 模板不经过 LLM 上下文 |
| 数据可视化 | 浏览器端 JS | 零 Token |
| 对话引导、需求分析、规则生成 | LLM | 这是 LLM 的核心价值，控制在 3-4 轮 |

## 四阶段工作流

### 阶段1：数据准备（引导 + 脚本）

**Step 0. 选择逐字稿来源**

- 已有通义听悟导出的带说话人 SRT：直接用。
- 已有 AudioTranscribe 的 `[起,止,说话人] 内容` 格式逐字稿：先转 SRT：
  ```bash
  python ~/.workbuddy/skills/podcast-editor/scripts/transcript_to_srt.py 逐字稿.md \
    -o podcast.srt --s0 小薇 --s1 新元
  ```
  `--s0/--s1` 把说话人编号映射成真实姓名；其他编号用 `--map "2=场外"` 追加。多段录音拼接时给第二段加 `--offset 秒数`，让 `parse_srt.py` 识别出两段的间隔。

**Step 1. 引导用户用通义听悟**（如果用已有逐字稿，跳过）

告知用户：
1. 打开 https://tingwu.aliyun.com 或通义听悟 App
2. 上传音频/视频文件（MP3、WAV、MP4、MOV 均可）
3. 等待转写完成
4. 导出为 **SRT 字幕**（务必勾选「包含说话人」）
5. 将导出的 SRT 文件和音频文件放到同一工作目录
   - 建议命名：`podcast.srt` + `POD00001.mp3`（两段音频则加 `POD00002.mp3`）

**Step 2. 运行解析脚本**

```bash
python ~/.workbuddy/skills/podcast-editor/scripts/parse_srt.py podcast.srt -o cues.json \
  --part1-file POD00001.m4a --part2-file POD00002.m4a
```

`--partN-file` 指定每段对应的音频文件名；相邻 cue 间隔超过 5 分钟时自动切成两段，时间码在导出和试听时按各段内相对时间处理。

产物：`cues.json`（时间戳、说话人、逐句文本、自动检测的音频分段）

**Step 3. 确认说话人名称**

读取 `cues.json` 的前 20 条 cue，展示给用户确认：
- 说话人识别是否准确？（通义听悟可能输出「说话人 1」「说话人 2」或错误识别）
- 需要统一为真实姓名/昵称吗？

这一步只读取样本，**不加载全部数据**，节省 Token。

**Step 4. 生成分块规则（可选，LLM 介入）**

如果用户要求主题归类或智能分块：
1. 读取 `cues.json` 的前 30-50 条作为样本
2. 询问用户播客的主要话题方向
3. LLM 生成 `themes.json` 主题映射配置：
   ```json
   {
     "keywords": {
       "tech": ["AI", "技术", "模型", "算法"],
       "life": ["生活", "日常", "习惯", "改变"],
       "work": ["工作", "职业", "职场", "创业"],
       "meta": ["准备", "开始", "测试", "闲聊"]
     },
     "default": "general"
   }
   ```
4. 脚本应用规则完成全部分块：
   ```bash
   python ~/.workbuddy/skills/podcast-editor/scripts/build_blocks.py cues.json -t themes.json -o blocks.json
   ```

如果用户不需要主题归类，跳过 LLM 介入，脚本自动按时间间隔 + 说话人变化分块：
```bash
python ~/.workbuddy/skills/podcast-editor/scripts/build_blocks.py cues.json -o blocks.json
```

产物：`blocks.json`（分块数据，含 kind/star/theme/title/cues）

**Step 5. 本地声轨对齐（可选）**

本地录音是**可选**的：谁提供了就优先用谁的，没提供的人自动回落到会议混合音轨。

**推荐：每人一条单轨、且分两段录音时**用 `align_speaker_tracks.py`。它从逐字稿取该说话人的长句作模板，在其本地单轨里找位置，多句取中位数；对单人轨里的大段静音不敏感：

```bash
python ~/.workbuddy/skills/podcast-editor/scripts/align_speaker_tracks.py \
  --cues cues.json \
  --reference 1=POD00001.m4a --reference 2=POD00002.m4a \
  --track 小薇:1=小薇P1.mp3 --track 小薇:2=小薇P2.mp3 \
  --track 新元:1=新元P1.mp3 --track 新元:2=新元P2.mp3 \
  -o alignment.json
```

**备选：整轨互相关**用 `align_audio.py --reference 混合轨.m4a --track 姓名=本地轨.m4a -o alignment.json`。若说话人只占单人单轨，互相关置信度可能很低，此时改用上面的模板法。

- 已知偏移可手填：`--offset 小薇:1=3.0`；**没有任何本地录音时本步整段跳过**。
- 时间规则：`reference_time = local_time + Δ`，`local_time = reference_time - Δ`。本地录音晚开始 3 秒 → `Δ=+3.0`，剪辑清单里本地入点 = 参考入点 − 3 秒。
- 产物 `alignment.json` 同时含 `tracks`（旧格式，全局 Δ）和 `parts`（按段/说话人的 `file / delta / method / confidence`）。工作台的试听、导出会自动使用对应段的本地轨和 Δ。

### 阶段2：需求确认（LLM 对话，4 个问题）

向用户依次询问：

1. **目标时长**
   - 成片想控制在多少分钟？（默认 60-90 分钟）
   - 是否有硬性上限（如平台要求）？

2. **主题方向**
   - 想突出哪些话题？（从 blocks.json 中的主题列表中选）
   - 哪些话题可以弱化或删除？

3. **受众画像**
   - 听众是谁？（技术从业者 / 普通大众 / 特定行业）
   - 这影响口误容忍度和专业术语保留策略

4. **规避内容**
   - 有没有敏感话题、个人信息、品牌名需要规避？
   - 哪些口误或重复明确要剪掉？

根据回答，生成 `config.json`：

```json
{
  "podcast_name": "播客名称",
  "target_duration": "60-90分钟",
  "audience": "技术从业者",
  "avoid_topics": ["敏感品牌名", "个人隐私"],
  "presets": [
    {"name": "方案A｜技术主线", "order": [...], "acts": [...]},
    {"name": "方案B｜生活侧写", "order": [...], "acts": [...]},
    {"name": "方案C｜混合叙事", "order": [...], "acts": [...]},
    {"name": "方案D｜最短精华", "order": [...], "acts": [...]}
  ]
}
```

**省 Token 策略**：presets 只生成粗略的 order 和 acts，具体星级和 skip 让用户在重组台中手动微调。避免 LLM 一次性生成过于复杂的完整方案。

### 阶段3：生成工具（脚本注入，零 LLM Token）

```bash
python ~/.workbuddy/skills/podcast-editor/scripts/build_html.py blocks.json \
  -c config.json -a alignment.json -o ./
```

`-a` 可省略；省略时全部使用混合音轨。产物：
- `{播客名称}-重组台.html`
- `{播客名称}-录制分析.html`

重组台顶部提供**声轨选择**（自动/仅混合/指定本地轨全程）与**Δ 偏移微调**；点时间码试听时自动切到该句对应的最优声轨、对应段落的本地文件和 Δ；导出的剪辑清单同时给出「参考入/出点」和校准后的「本地入/出点」，并标明每条片段用的声轨。自由组合下可把左侧卡片直接拖到右侧目标卡片的上半部/下半部插入；拖到空白处不动作。点右侧卡片标题可选中作为「＋」插入点（草稿不会被清空）。

脚本读取 skill assets 中的 HTML 模板（`template-recom.html` + `template-analysis.html`），将 `__DATA__` 占位符替换为实际的 JSON 数据。

**400KB+ 的 HTML 模板不经过 LLM 上下文**，这是节省 Token 的最关键设计。

### 阶段4：迭代优化（用户自助，零 Token）

用户直接在浏览器中打开两个 HTML 文件：
- 重组台：左侧拖入指定位置、右侧拖拽排序、点标题选中插入点、试听、勾句删除、导出
- 录制分析：查看 12 个可视化图表；填充词统计可按说话人堆叠并用下拉框筛选

如需调整：
- 改数据 → 修改 `blocks.json` → 重新运行 `build_html.py`
- 改需求 → 修改 `config.json` → 重新运行 `build_html.py`
- 完全不需要 LLM 介入

## 文件结构

```
~/.workbuddy/skills/podcast-editor/
├── SKILL.md                          # 本文件
├── references/
│   ├── workflow.md                   # 完整工作流详细说明
│   └── tongyi-guide.md             # 通义听悟导出步骤
├── scripts/
│   ├── transcript_to_srt.py        # AudioTranscribe 逐字稿 → SRT（带说话人）
│   ├── parse_srt.py                # SRT → cues.json
│   ├── build_blocks.py             # cues.json → blocks.json（分块 + 主题 + 星级）
│   ├── align_audio.py              # 整轨互相关对齐 → alignment.json（整轨级 Δ）
│   ├── align_speaker_tracks.py     # 按说话人长句模板逐段对齐 → alignment.json（分人分段 Δ）
│   └── build_html.py               # blocks.json + config.json + alignment.json → HTML
└── assets/
    ├── template-recom.html           # 重组台 HTML 模板（含 __DATA__ 占位符）
    └── template-analysis.html        # 录制分析 HTML 模板（含 __DATA__ 占位符）
```

## 环境依赖

- 基础流水线只用 Python 标准库。
- 自动声轨对齐额外需要 `numpy` 和 `imageio-ffmpeg`（或 PATH 中的 `ffmpeg`）。安装到隔离环境即可：
  `pip install numpy imageio-ffmpeg`。
- 若本地录音尚未提供，跳过对齐步骤、不安装这两个包也能生成工作台（全部用混合音轨）。

## 使用 bundled resources

- **scripts/**：需要执行时直接调用，不需要读入上下文。脚本路径通过 `~/.workbuddy/skills/podcast-editor/scripts/` 访问。
- **references/**：当用户操作遇到具体步骤疑问时加载，例如「通义听悟怎么导出」或「工作流下一步是什么」。
- **assets/**：仅作为 `build_html.py` 的读取源，永远不加载到 LLM 上下文。

## 常见错误处理

- **SRT 格式不识别**：检查说话人格式，脚本支持 `[新元]`、`小薇：`、`小薇:` 等。如果通义听悟导出格式不同，提示用户手动修改前几条作为示例。
- **音频文件找不到**：确认 `POD00001.mp3` / `POD00001.m4a` 和 SRT 在同一目录；如果文件名不同，用 `--part1-file` / `--part2-file` 指定。内置预览面板通常只发 HTML、不发音频，试听请用系统浏览器打开本地文件，或在本目录起一个本地 HTTP 服务。
- **没有预设也白屏**：模板已支持 `presets: []`，会自动落到「自由组合」视图；生成预设时记得给每个预设唯一 `id`，旧 localStorage 的视图 ID 不存在时会自动回落到第一个预设。
- **分块过细或过粗**：调整 `--gap`（默认 3 秒）和 `--max-dur`（默认 300 秒）参数。
- **主题归类不准**：让用户提供关键词列表，更新 `themes.json` 后重新运行 `build_blocks.py`。
