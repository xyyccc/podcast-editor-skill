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

from draft_preprocess import collect_selected


def main():
    p = argparse.ArgumentParser()
    p.add_argument('state')
    p.add_argument('--blocks', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--merge-gap', type=float, default=0.45,
                   help='同音轨相邻句间隔≤该秒数时合并，默认0.45；设为负数可关闭')
    args = p.parse_args()

    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    blocks = json.loads(Path(args.blocks).read_text(encoding='utf-8'))
    selected, merge_stats = collect_selected(state, blocks, gap=args.merge_gap)
    out = [{'speaker': c['sp'], 'in': round(c['in'], 3), 'out': round(c['out'], 3),
            'part': c['part'], 'key': c['key'], 'title': c['title']} for c in selected]
    Path(args.output).write_text(json.dumps({'segments': out}, ensure_ascii=False, indent=2), encoding='utf-8')
    total = sum(s['out'] - s['in'] for s in out)
    print(f'segments={len(out)} span={total:.3f}s ({total/60:.2f}min)')


if __name__ == '__main__':
    main()
