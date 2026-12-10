#!/usr/bin/env python3
"""从草稿 state 生成卡片级 EDL：只按卡片顺序，不过滤任何逐句。

用途：迁移旧草稿的卡片排序/幕结构到干净重跑的本地卡片工作台。
"""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('state')
    p.add_argument('--blocks', required=True)
    p.add_argument('--output', required=True)
    args = p.parse_args()

    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    bmap = {b['key']: b for b in json.loads(Path(args.blocks).read_text(encoding='utf-8'))['blocks']}
    segs = []
    for k in state.get('free', {}).get('order', []):
        b = bmap.get(k)
        if not b:
            continue
        delta = b.get('ref_start', b['start']) - b['start']
        if delta > 1e8:
            delta = 0
        for c in b['cues']:
            segs.append({'speaker': b['theme'], 'in': round(c['s'] + delta, 3),
                         'out': round(c['e'] + delta, 3), 'title': c['t'],
                         'key': k})
    Path(args.output).write_text(json.dumps({'segments': segs}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'cards={len(set(s["key"] for s in segs))} cues={len(segs)}')


if __name__ == '__main__':
    main()
