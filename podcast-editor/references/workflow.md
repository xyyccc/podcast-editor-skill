# 播客重组台工作流

## 阶段1：数据准备（用户操作 + 脚本）

1. **用户用通义听悟转写**
   - 上传音频到通义听悟
   - 导出 SRT（带说话人）
   - 将 SRT + 音频放到工作目录

2. **运行解析脚本**
   ```bash
   python parse_srt.py podcast.srt --output cues.json
   ```
   产物：`cues.json`（时间戳、说话人、文本）

3. **LLM 辅助分块（省 TOKEN 策略）**
   - 读取 `cues.json` 的前 20-30 条作为样本
   - 让用户确认/修正说话人名称（通义听悟可能识别不准）
   - LLM 根据样本生成分块规则和主题体系
   - 脚本应用规则自动生成 `blocks.json`

   省 TOKEN 关键：LLM 只看样本，不处理全部数据。

## 阶段2：需求确认（LLM 对话，3-4 个问题）

向用户询问：
1. **目标时长** — 例如 60-90 分钟？还是其他？
2. **主题方向** — 想突出哪些话题？弱化哪些？
3. **受众画像** — 听众是谁？技术背景？普通用户？
4. **规避内容** — 有没有敏感话题、口误、需要剪掉的内容？

LLM 根据回答生成 `config.json`，包含：
- podcast_name
- target_duration
- audience
- avoid_topics
- presets（A/B/C/D 四套方案的粗略定义）

## 阶段3：生成工具（脚本注入）

```bash
python build_html.py blocks.json --config config.json --output-dir ./
```

产物：
- `{名称}-重组台.html`
- `{名称}-录制分析.html`

省 TOKEN 关键：400KB+ 的 HTML 模板从 skill assets 读取，脚本只做字符串替换，绝不通过 LLM 生成代码。

## 阶段4：迭代优化（可选）

用户可以在重组台中自由组合、试听、导出。
如需调整：
- 改需求 → 修改 `config.json` → 重新运行 `build_html.py`
- 改数据 → 修改 `blocks.json` → 重新运行 `build_html.py`
- 无需 LLM 介入，零 TOKEN 消耗。

## 文件结构

```
工作目录/
├── podcast.srt          # 通义听悟导出
├── POD00001.mp3         # 第一段音频
├── POD00002.mp3         # 第二段音频（如有）
├── cues.json            # 解析产物
├── blocks.json          # 分块产物
├── config.json          # 需求配置
├── 播客-重组台.html      # 最终工具
└── 播客-录制分析.html    # 最终分析
```
