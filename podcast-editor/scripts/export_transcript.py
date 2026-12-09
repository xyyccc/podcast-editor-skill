#!/usr/bin/env python3
"""导出带行号的逐句审稿稿，发给嘉宾标注「必留 / 必删」。

嘉宾在句首加标记即可，例如：
  ✅必留 [0001] [小薇] ...
  ❌必删 [0002] [新元] ...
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
    args = p.parse_args()
    data = json.loads(Path(args.cues).read_text(encoding='utf-8'))
    lines = [
        '# 播客逐句审稿稿',
        '',
        '请在需要**一定保留**的句子前加 `✅必留`，在需要**一定删除**的句子前加 `❌必删`。',
        '不要改句子内容和序号；可以直接在本文件上编辑后发回。',
        '',
    ]
    for i, c in enumerate(data['cues'], 1):
        sp = c['sp'].strip('[]')
        lines.append(f"[{i:04d}] [{sp}] {hms(c['s'])} {c['t']}")
    Path(args.output).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'wrote {args.output} ({len(data["cues"])} cues)')


if __name__ == '__main__':
    main()
