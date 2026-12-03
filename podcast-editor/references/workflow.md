# 播客重组台工作流

## 阶段1：数据准备（用户操作 + 脚本）

0. **选择逐字稿来源**
   - 通义听悟导出的带说话人 SRT：直接用。
   - AudioTranscribe 的 `[起,止,说话人] 内容`：先运行
     `python transcript_to_srt.py 逐字稿.md -o podcast.srt --s0 小薇 --s1 新元`。
     多段录音拼接时用 `--offset 秒数` 给第二段加偏移，让 `parse_srt.py` 能识别段间隔。

1. **用户用通义听悟转写**（若已有逐字稿，跳过）
   - 上传音频到通义听悟，导出 SRT（带说话人）
   - 将 SRT + 音频放到工作目录；建议命名 `POD00001.m4a` / `POD00002.m4a`

2. **运行解析脚本**
   ```bash
   python parse_srt.py podcast.srt --output cues.json \
     --part1-file POD00001.m4a --part2-file POD00002.m4a
   ```
   产物：`cues.json`（时间戳、说话人、文本、`parts` 分段信息）。相邻 cue 间隔超过 5 分钟自动切成两段。

3. **LLM 辅助分块（省 TOKEN 策略）**
   - 读取 `cues.json` 的前 20–30 条作为样本
   - 让用户确认/修正说话人名称
   - LLM 根据样本生成分块规则和主题体系
   - 脚本应用规则自动生成 `blocks.json`（含 `parts` 与 `audio` 映射）

4. **本地声轨对齐（可选）**
   - **推荐（每人一条单轨、分两段）**：按说话人长句模板逐段对齐
     ```bash
     python align_speaker_tracks.py --cues cues.json \
       --reference 1=POD00001.m4a --reference 2=POD00002.m4a \
       --track 小薇:1=小薇P1.mp3 --track 小薇:2=小薇P2.mp3 \
       --track 新元:1=新元P1.mp3 --track 新元:2=新元P2.mp3 \
       -o alignment.json
     ```
     从逐字稿取该人 ≥12 秒长句，在混合轨取 18 秒模板，到其本地单轨里找位置，多句取中位数。对单人轨里的长静音不敏感。
   - **备选**：整轨互相关 `align_audio.py --reference 混合轨.m4a --track 姓名=本地轨.m4a -o alignment.json`。若说话人只占单人单轨，置信度可能很低，此时改用上面的模板法。
   - 已知偏移用 `--offset 小薇:1=3.0` 手填；没有任何本地录音时整个 Step 4 可跳过。
   - 规则：`reference_time = local_time + Δ`；本地入点 = 参考入点 − Δ。
   - 依赖 `numpy` + `imageio-ffmpeg`（或 PATH 中的 ffmpeg）；仅在自动对齐时需要。

## 阶段2：需求确认（LLM 对话，3–4 个问题）

1. **目标时长** — 例如 20–40 分钟、60–90 分钟？有没有硬上限？
2. **主题方向** — 想突出哪些话题？弱化哪些？
3. **受众画像** — 听众是谁？技术背景？普通用户？
4. **规避内容** — 有没有敏感话题、口误、需要剪掉的内容？

LLM 根据回答生成 `config.json`，包含：

- `podcast_name`
- `target_duration`（模板的时长表、导出的目标线都从这个字段读，不写死）
- `audience`
- `avoid_topics`
- `presets`（任意套方案的粗略定义；每套需要唯一 `id`，空数组时模板自动落到自由组合）

## 阶段3：生成工具（脚本注入）

```bash
python build_html.py blocks.json --config config.json --alignment alignment.json --output-dir ./
```

`--alignment` 可省略；省略时全部使用混合音轨。产物：

- `{名称}-重组台.html`
- `{名称}-录制分析.html`

省 TOKEN 关键：400KB+ 的 HTML 模板从 skill assets 读取，脚本只做字符串替换，绝不通过 LLM 生成代码。

## 阶段4：迭代优化（用户自助，零 Token）

用户在浏览器里：

- **重组台**：把左侧卡片拖到右侧目标卡片上半部/下半部插入（拖到空白处不动作）；点右侧卡片标题选中"插入点"，左侧「＋」插到它下方；右侧内部拖拽排序；试听、勾句删除、导出。草稿保存在 localStorage，不会因插入操作被清空。
- **录制分析**：查看 12 个可视化图表；填充词统计可按说话人堆叠并用下拉框筛选。

如需调整：

- 改需求 → 修改 `config.json` → 重新运行 `build_html.py`
- 改数据 → 修改 `blocks.json` → 重新运行 `build_html.py`
- 无需 LLM 介入，零 TOKEN 消耗。

## 文件结构

```
工作目录/
├── podcast.srt           # 通义听悟导出或 transcript_to_srt.py 产物
├── POD00001.m4a          # 第一段混合音轨
├── POD00002.m4a          # 第二段混合音轨（如有）
├── 小薇P1.mp3 等          # 可选：各人各段本地单轨
├── cues.json
├── blocks.json
├── config.json
├── alignment.json        # 可选
├── 播客-重组台.html
└── 播客-录制分析.html
```

内置预览面板通常只发 HTML、不发音频；试听请用系统浏览器打开本地文件，或在该目录起一个本地 HTTP 服务。

## 声轨与偏移数据契约

`alignment.json` 同时保留旧格式 `tracks[]`（全局 Δ）和新格式 `parts`（按段/说话人）：

```json
{
  "tracks": [
    {"speaker": "新元", "file": "新元P1.mp3", "delta": 2.284, "method": "auto-template", "confidence": 164.1}
  ],
  "parts": {
    "新元": {
      "1": {"file": "新元P1.mp3", "delta": 2.284, "method": "auto-template", "confidence": 164.1},
      "2": {"file": "新元P2.mp3", "delta": -13.634, "method": "auto-template", "confidence": 46.7}
    }
  }
}
```

- `parts` 优先于 `tracks`：试听和导出会按 cue 所属段选对应文件与 Δ。
- 没有本地录音的说话人不用写，自动回落混合音轨。
- `method`: `auto-template` / `auto` / `manual` / `mixed`。
- 重组台里的 Δ 可随时微调，结果保存在浏览器 localStorage；重新生成 HTML 时以 `alignment.json` 为初始值。
