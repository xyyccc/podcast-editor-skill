#!/usr/bin/env python3
"""把嘉宾标注过的审稿稿回写成 review.json。

默认支持在 `[00xx]` 前加 `1`（必留高光）/ `0`（必删避雷）；也兼容 ✅必留 / ❌必删 / MUST_KEEP / MUST_DELETE / 保留 / 删除。
"""
import argparse
import json
import re
from pathlib import Path

KEEP = ('✅必留', 'MUST_KEEP', '必留', '保留')
DELETE = ('❌必删', 'MUST_DELETE', '必删', '删除')
KEEP_DIGIT = re.compile(r'(^|\s)1(\s|$)')
DELETE_DIGIT = re.compile(r'(^|\s)0(\s|$)')
LINE_RE = re.compile(r'^\s*(.*?)\s*\[(\d{4})\]\s*\[?([^\]\s]+)\]?')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('review_md')
    p.add_argument('cues')
    p.add_argument('-o', '--output', default='review.json')
    args = p.parse_args()

    cues = json.loads(Path(args.cues).read_text(encoding='utf-8'))['cues']
    by_cue, keep, delete = {}, [], []
    for line in Path(args.review_md).read_text(encoding='utf-8').splitlines():
        m = LINE_RE.match(line)
        if not m:
            continue
        prefix, idx_s, sp = m.groups()
        idx = int(idx_s)
        if idx < 1 or idx > len(cues):
            continue
        if cues[idx - 1]['sp'].strip('[]') != sp.strip('[]'):
            continue
        mark = None
        if KEEP_DIGIT.search(prefix):
            mark = 'keep'
        elif DELETE_DIGIT.search(prefix):
            mark = 'delete'
        if mark is None:
            for k in KEEP:
                if k in prefix:
                    mark = 'keep'
                    break
        if mark is None:
            for k in DELETE:
                if k in prefix:
                    mark = 'delete'
                    break
        if mark:
            by_cue[str(idx)] = mark
            (keep if mark == 'keep' else delete).append(idx)

    out = {
        'total_cues': len(cues),
        'keep': sorted(set(keep)),
        'delete': sorted(set(delete)),
        'by_cue': by_cue,
    }
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'wrote {args.output}: keep={len(keep)} delete={len(delete)}')


if __name__ == '__main__':
    main()
