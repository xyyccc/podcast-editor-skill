#!/usr/bin/env python3
"""把工作台导出的 state JSON 转成渲染用 EDL（参考时间）。

- 读取 blocks.json 中卡片逐句与 ref_start
- 按 state.free.order 重排
- 应用 state.free.cut[k] 删句
- 相邻句间隔 <1.2s 合并为一个剪辑段
- 本地时间 + (ref_start - start) 得到参考时间，供三轨对齐渲染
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
    blocks = {b['key']: b for b in json.loads(Path(args.blocks).read_text(encoding='utf-8'))['blocks']}
    order = state.get('free', {}).get('order', [])
    cuts = state.get('free', {}).get('cut', {})

    out, n = [], 0
    for k in order:
        b = blocks.get(k)
        if not b:
            continue
        delta = b.get('ref_start', b['start']) - b['start']
        if delta > 1e8:
            delta = 0
        off = set(cuts.get(k, []))
        cur = None
        for i, c in enumerate(b['cues']):
            if i in off:
                cur = None
                continue
            s, e = c['s'] + delta, c['e'] + delta
            if cur and abs(s - cur['out']) < 1.2:
                cur['out'] = e
            else:
                cur = {'speaker': b['theme'], 'in': round(s, 3), 'out': round(e, 3),
                       'part': b['part'], 'key': k, 'title': b['title']}
                out.append(cur)
    Path(args.output).write_text(json.dumps({'segments': out}, ensure_ascii=False, indent=2), encoding='utf-8')
    total = sum(s['out'] - s['in'] for s in out)
    print(f'segments={len(out)} span={total:.3f}s ({total/60:.2f}min)')


if __name__ == '__main__':
    main()
