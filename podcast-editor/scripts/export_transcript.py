#!/usr/bin/env python3
"""导出带行号的逐句审稿稿，发给嘉宾标注「必留 / 必删」。

默认使用数字标记（推荐用于腾讯文档协同）：
  1 [0001] [晓晓] ...   # 一定要留的高光句
  0 [0002] [新元] ...   # 一定不要的避雷句

口水话/普通句子不要标，交给大纲和 AI 判断。
也可用 --mark-style emoji 生成旧的 ✅必留 / ❌必删 版本。
"""
import argparse
import json
from pathlib import Path


def hms(t):
    m, s = divmod(t, 60)
    h, m = divmod(m, 60)
    return f'{int(h):02d}:{int(m):02d}:{s:06.3f}'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('cues')
    p.add_argument('-o', '--output', default='审稿稿.md')
    p.add_argument('--mark-style', choices=['10', 'emoji'], default='10',
                   help='标注风格：10=句首加1/0（默认），emoji=✅必留/❌必删')
    args = p.parse_args()
    data = json.loads(Path(args.cues).read_text(encoding='utf-8'))

    if args.mark_style == '10':
        lines = [
            '# 播客逐句审稿稿',
            '',
            '**标注规则**：在 `[00xx]` 前加数字。',
            '',
            '- 加 `1` = 一定要留的**高光句**',
            '- 加 `0` = 一定不要的**避雷句**',
            '- 口水话和普通聊天句子**不用标**，交给大纲和 AI 判断',
            '- 不要改句子内容、说话人和序号；可以直接在文档里编辑',
            '',
        ]
    else:
        lines = [
            '# 播客逐句审稿稿',
            '',
            '请在需要**一定保留**的句子前加 `✅必留`，在需要**一定删除**的句子前加 `❌必删`。',
            '不要改句子内容和序号；可以直接在本文件上编辑后发回。',
            '',
        ]

    for i, c in enumerate(data['cues'], 1):
        sp = c['sp'].strip('[]')
        text = c['t'].replace('~', '-')  # 避免腾讯文档/MDX 把 ~ 当删除线语法
        lines.append(f"[{i:04d}] [{sp}] {hms(c['s'])} {text}")
    Path(args.output).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'wrote {args.output} ({len(data["cues"])} cues, style={args.mark_style})')


if __name__ == '__main__':
    main()
