# 播客重组台 Skill（podcast-editor）

把多人播客/会议录音变成**逐句审稿稿 + 可拖拽剪辑工作台 + 录制分析面板 + 本地多轨成片**。HTML 工具零依赖、双击可用；确定性数据处理全部交给脚本，大体积模板永远不进 LLM 上下文。

> 完整协作流程见 [podcast-editor/references/sop.md](podcast-editor/references/sop.md)。

## 解决什么问题

腾讯会议免费版录音被切成多段；参与者各自也有本地单轨，起点不同、有人中途暂停。传统做法是对着波形反复听。这套 SOP 把工作安排成：

**合并会议分段 → 转写确认说话人 → 嘉宾逐句标必留/必删 → AI 按大纲生成方案 → 工作台人工排序 → 本地多轨逐句对齐 → 带尾音和淡入淡出渲染成片。**

## 七个阶段

| 阶段 | 产物 |
|---|---|
| 1 合并腾讯会议分段 | `meeting_full.m4a` + manifest |
| 2 转写 + 说话人确认 | `podcast.srt` / `cues.json`，审稿稿开头有说话人对照表 |
| 3 嘉宾审稿 | `审稿稿.md` → `review.json`（必留/必删） |
| 4 方案生成 | `blocks.json`（带 `must_keep`/`must_delete`）+ `config.json` |
| 5 工作台排序 | 重组台 / 分析面板 / 剪辑清单 TSV |
| 6 本地多轨对齐 | `alignment.json`（每人每段一个 Δ） |
| 7 成片渲染 | 用本地单轨拼成，前后多留 0.15s + 0.03s 淡入淡出 |

## 重组台功能

- 左侧卡片拖到右侧目标卡片上半部/下半部插入；拖到空白处不动作
- 点右侧卡片标题选中"插入点"，「＋」插到下方；草稿不丢
- 右侧拖拽排序、勾句删除、试听、导出 TSV / Markdown
- 卡片显示「高光 / 避雷」审稿标签，筛选栏可按「全部标注 / 仅高光 / 仅避雷 / 未标注」筛选
- 双向定位：左侧 ◎ 跳到右侧对应卡片，右侧 ◎ 清空筛选后跳回素材库原卡片，并高亮提示
- 试听精确：点时间码只播该句、点 ▶ 只播该块，到尾自动停，不带前后余量
- 声轨选择：自动 / 仅混合 / 指定本地轨全程；Δ 可微调
- 无预设时自动落到自由组合，不白屏
- 可导出/导入草稿 JSON，便于发给别人继续调整

分析面板有 12 个 SVG 图表；填充词统计按说话人堆叠，可下拉筛选。

## 快速开始

```bash
git clone https://github.com/linkc-skills/podcast-editor-skill.git
cp -R podcast-editor-skill/podcast-editor ~/.claude/skills/
```

手动跑关键脚本：

```bash
cd podcast-editor/scripts

# 1. 合并会议分段
python3 merge_meeting_audio.py meeting_parts/*.m4a -o meeting_full.m4a --gap 0

# 2. 转写后解析（确认说话人姓名后再跑）
python3 parse_srt.py podcast.srt -o cues.json --part1-file meeting_full.m4a

# 3. 导出审稿稿，嘉宾标完再回写
python3 export_transcript.py cues.json -o 审稿稿.md
python3 apply_review_marks.py 审稿稿.md cues.json -o review.json

# 4. 生成带审稿标记的内容块
python3 build_blocks.py cues.json --review review.json -o blocks.json

# 5. 本地每段单轨转写后，按文本逐句对齐
python3 align_local_text.py --cues cues.json --config local_recordings.json -o alignment.json

# 6. 渲染成片（尾音预留 + 淡入淡出）
python3 render_local_audio.py 剪辑清单.json --alignment alignment.json \
  --pre-roll 0.15 --post-roll 0.15 --fade 0.03 -o 成片.mp3

# 7. 生成工作台
python3 build_html.py blocks.json -c config.json -a alignment.json -o ./
```

`-a` / `--review` 都可省略；省略时分别回落到混合音轨 / 无审稿标记。生成的 HTML 和音频放同一目录，用系统浏览器打开即可。

## 数据契约

| 文件 | 产出者 | 内容 |
|---|---|---|
| `meeting_full.manifest.json` | merge 脚本 | 源分段顺序与起点 |
| `cues.json` | parse_srt.py | 逐句：`idx / s / e / sp / t` |
| `review.json` | apply_review_marks.py | `keep / delete / by_cue` |
| `blocks.json` | build_blocks.py | 内容块 + `must_keep / must_delete` |
| `config.json` | LLM + 大纲 | `presets[]` |
| `alignment.json` | align_local_text.py | `segments[]`（每人多段）+ `parts[]` + `tracks[]` |
| 剪辑清单 TSV | 重组台导出 | 参考入/出点、本地入/出点、声轨 |

## 目录结构

```
podcast-editor/
├── SKILL.md
├── references/
│   ├── sop.md                     # 协作审稿 + 多轨成片完整 SOP
│   ├── workflow.md                # 技术工作流与数据契约
│   └── tongyi-guide.md
├── scripts/
│   ├── merge_meeting_audio.py
│   ├── transcript_to_srt.py
│   ├── parse_srt.py
│   ├── export_transcript.py
│   ├── apply_review_marks.py
│   ├── build_blocks.py
│   ├── build_html.py
│   ├── align_local_text.py
│   ├── align_speaker_tracks.py    # 备选：音频长句模板
│   ├── align_audio.py             # 备选：整轨互相关
│   └── render_local_audio.py
└── assets/
    ├── template-recom.html
    └── template-analysis.html
```

## 省 Token 原则

- 400KB+ HTML 模板只由脚本读取，永不进 LLM 上下文
- LLM 只做说话人确认、标注冲突、方案编排
- 分块、对齐、渲染全部脚本化

## 依赖

- 基础流水线：Python 标准库
- `imageio-ffmpeg`：会议音频合并、渲染
- `numpy`：备选音频模板对齐
- `pymediainfo`：素材时长探测
- 安装：`pip install imageio-ffmpeg numpy pymediainfo`

## 已知限制

- 文本对齐依赖本地录音转写质量；太短或转写错的段落需人工填 Δ
- 内置预览面板通常只发 HTML、不发音频；试听请用系统浏览器或本地 HTTP 服务
- 默认分块规则：间隔 3 秒 + 说话人变化 + 最大 300 秒，可调 `--gap` / `--max-dur`
