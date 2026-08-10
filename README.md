# 播客重组台 Skill（podcast-editor）

把播客逐字稿（SRT）一键变成**可拖拽剪辑的重组台**和**录制分析面板**——两个零依赖的独立 HTML 文件，双击即用。

这是一个面向 AI 编程助手（Claude Code / 兼容 SKILL.md 规范的 agent）的 skill：AI 负责对话引导和方案生成，确定性的数据处理全部交给脚本，**大体积模板永远不进 LLM 上下文**，Token 消耗被压到最低。

> 🎧 产出效果示例（真实节目素材生成）：<https://xinsi-podcast-remix.vercel.app>

---

## 它解决什么问题

录了两三个小时的播客，怎么剪成一期 60–90 分钟的节目？

传统做法是在剪辑软件里对着波形反复听。本 skill 的思路是**先在文本层面完成编排**：

1. 用[通义听悟](https://tingwu.aliyun.com)把录音转写成带时间戳、带说话人的 SRT；
2. 脚本把逐句字幕聚合成"内容块"（问答单元），自动区分有效内容、录制间隙闲聊、场外发言；
3. AI 与你对话确认目标时长、主题方向、受众、规避内容，生成几套完整的成片方案；
4. 生成两个 HTML 工具，你在浏览器里拖拽、试听、勾句、导出——**给剪辑师一份精确到毫秒的时间码清单，给审稿人一份重排后的逐字稿**。

## 两个产物

### ① 重组台（template-recom.html）

- **预设方案**：若干套只读的完整节目单，按"幕"组织，每块标了主题、星级、剪辑提示
- **自由组合**：可拖拽排序、增删内容块、勾掉单句；可从任一预设复制为底稿再微调
- **逐句试听**：点任意时间码，内置播放器跳到源音频对应位置（自动切换多段音频文件）
- **垫句删剪（skip）**：打乱原始顺序后，块开头悬空的承接句默认剪除并以删除线展示，时长统计与导出自动扣除
- **实时时长表**：目标区间（默认 60–90 分钟）内亮绿，超出/不足有明确提示
- **两种导出**：剪辑清单（TSV 时间码表，入点/出点精确到 0.1s，可直接粘进表格软件）、重排逐字稿（Markdown，每次说话人切换处带时间戳）
- **新手引导**：聚光灯式五步引导，逐一圈出界面功能
- 所有编辑自动保存在浏览器 localStorage，深色/浅色主题自适应

### ② 录制分析（template-analysis.html）

11 个纯前端 SVG 可视化图表，辅助剪辑决策：话轮分布时间轴、说话人时间占比、无效内容原因分布、填充词统计、节奏密度、话题集中度等。

## 快速开始

### 作为 skill 安装

```bash
git clone https://github.com/linkc-skills/podcast-editor-skill.git
# Claude Code 用户：
cp -R podcast-editor-skill/podcast-editor ~/.claude/skills/
# 其他兼容 SKILL.md 的 agent 按其 skills 目录放置即可
```

对 AI 说「帮我处理播客逐字稿」「播客剪辑」「重组台」等关键词即可触发（完整触发词见 [SKILL.md](podcast-editor/SKILL.md)）。

### 不用 AI，手动跑脚本

```bash
cd podcast-editor/scripts

# 1. SRT → 结构化句子数据
python3 parse_srt.py podcast.srt -o cues.json

# 2. 句子 → 内容块（可选 -t themes.json 做主题归类）
python3 build_blocks.py cues.json -o blocks.json

# 3. 注入模板，生成两个 HTML 工具
python3 build_html.py blocks.json -c config.json -o ./
```

把生成的 HTML 与音频文件（`POD00001.mp3`，如有第二段则 `POD00002.mp3`）放在同一目录，浏览器打开即可。

## 工作流全景

| 阶段 | 执行者 | 内容 |
|---|---|---|
| 1. 数据准备 | 用户 + 脚本 | 通义听悟转写 → `parse_srt.py` → 确认说话人 → `build_blocks.py` |
| 2. 需求确认 | AI 对话（3–4 个问题） | 目标时长 / 主题方向 / 受众画像 / 规避内容 → `config.json`（含成片方案） |
| 3. 生成工具 | 脚本（零 Token） | `build_html.py` 把数据注入模板 |
| 4. 迭代 | 用户自助（零 Token） | 浏览器里拖拽微调、导出；改数据或需求后重跑脚本即可 |

各阶段详细说明见 [references/workflow.md](podcast-editor/references/workflow.md)；通义听悟导出步骤见 [references/tongyi-guide.md](podcast-editor/references/tongyi-guide.md)。

## 数据契约（三个 JSON）

| 文件 | 产出者 | 内容 |
|---|---|---|
| `cues.json` | `parse_srt.py` | 逐句：起止秒、说话人、文本、音频分段 |
| `blocks.json` | `build_blocks.py` | 内容块：`key / part / start / end / kind(ok·excluded·invalid) / title / theme / star(0–3) / note / skip[] / cues[]` |
| `config.json` | AI 需求对话 | 播客名、目标时长、受众、规避清单、`presets[]`（每套方案 = 幕名 + 块序列） |

模板通过 `const D = __DATA__;` 占位符接收数据——**仓库中的模板不含任何节目内容**。

## 省 Token 的设计原则

| 操作 | 谁执行 | 原因 |
|---|---|---|
| SRT 解析、分块、HTML 注入 | Python 脚本 | 确定性文本处理，不需要 LLM |
| 400KB+ HTML 模板 | 只被脚本读取 | **永远不进 LLM 上下文** |
| 数据可视化 | 浏览器端 JS | 零 Token |
| 对话引导、需求分析、方案编排 | LLM | 只保留判断类工作，控制在 3–4 轮 |
| 分块规则生成 | LLM 只看前 20–50 条样本 | 不加载全量数据 |

## 编排方法论（生成方案时的隐性知识）

预设方案会打乱录制顺序，而口语对话里每段开头常有承接上文的"垫句"（"刚才你说的……""对，就是这个"），重排后会悬空。本 skill 的做法：

- 每一幕尽量取原始对话的**连续区间**整段搬运，只在换幕处跳接；
- 每个跳接点逐句核对"入句"能否独立成立，不能就加入 `skip`（默认剪除、界面删除线可见、导出自动跳过）；
- 事实口误句同样走 `skip`，**不依赖补录**。

## 目录结构

```
podcast-editor/
├── SKILL.md                       # skill 入口：触发条件 + 工作流指令
├── references/
│   ├── workflow.md                # 四阶段工作流详解
│   └── tongyi-guide.md            # 通义听悟导出指南
├── scripts/
│   ├── parse_srt.py               # SRT → cues.json
│   ├── build_blocks.py            # cues.json → blocks.json
│   └── build_html.py              # 数据 + 模板 → 两个 HTML
└── assets/
    ├── template-recom.html        # 重组台模板（__DATA__ 占位）
    └── template-analysis.html     # 录制分析模板（__DATA__ 占位）
```

## 已知限制

- 模板的页面标题与导出文件头目前硬编码为「新思播客」（本 skill 源自该节目的实战工具），`build_html.py` 尚未把 `config.json` 里的 `podcast_name` 替换进模板标题——换节目使用时请顺手替换模板中的这几处字符串；
- 说话人配色在模板 JS 中按名字硬编码（主持人紫 / 嘉宾绿 / 场外黄），更换说话人需同步修改 `spInfo()` 与分析模板的 `colors` 映射；
- 音频文件按 `POD00001.mp3` / `POD00002.mp3` 约定命名（可用 `parse_srt.py --part1-file` 覆盖）；
- SRT 需带说话人标注，支持 `[名字]`、`名字：`、`名字:` 等格式。

## 背景

这套工具最初为果壳时间 × 新思科技的一期播客（约 2.5 小时素材剪 60–90 分钟）而开发，后泛化为通用 skill。线上示例即该期节目的实际工作台。
