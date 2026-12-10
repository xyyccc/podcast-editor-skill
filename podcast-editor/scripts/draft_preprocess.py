#!/usr/bin/env python3
"""草稿预处理：把同一音轨上间隔极近的相邻单句合并成一条。

这是给所有"工作台草稿 → EDL/剪映工程"链路共用的步骤。
目的：避免工程里出现一堆 0.1~0.3 秒的小段，也避免小段之间的底噪/静音缝。

合并条件（必须同时满足）：
1. 音轨相同：speaker + part 相同（YY-1/YY-2/YY-3 视为不同轨）
2. 与同一音轨上一条已选句的源时间间隔 <= --gap（默认 0.1 秒；负值是重叠，也会合并）
3. 后一句的源起点不早于前一句（避免时间线倒序）

注意：不要求节目单相邻。中间夹了其他人的句子也要合并；合并后的片段保留在第一次出现的位置，
并以 min(in) → max(out) 连续取这一轨的真实音频，把中间那段带出来，而不是留静音空白。

合并后：
- in = 最早一句 in
- out = 最晚一句 out
- text = 所有句子按节目单顺序拼接
- 保留来源 key/idx，便于追溯
"""
import argparse
import json
from pathlib import Path


def collect_selected(state, blocks, gap=0.1):
    """展开勾选句并做同轨近邻合并。返回 (cues, stats)。"""
    bmap = {b['key']: b for b in blocks.get('blocks', [])} if isinstance(blocks, dict) else {b['key']: b for b in blocks}
    raw = []
    for k in state.get('free', {}).get('order', []):
        b = bmap.get(k)
        if not b:
            continue
        delta = b.get('ref_start', b['start']) - b['start']
        if delta > 1e8:
            delta = 0
        off = set(state.get('free', {}).get('cut', {}).get(k, []))
        for i, c in enumerate(b['cues']):
            if i in off:
                continue
            raw.append({'key': k, 'idx': i, 'sp': b['theme'], 'part': b['part'],
                        'in': c['s'] + delta, 'out': c['e'] + delta,
                        'title': c['t'], 'block_title': b['title']})

    cues = []
    last_by_track = {}
    merged_pairs = 0
    for c in raw:
        track = (c['sp'], c['part'])
        p = last_by_track.get(track)
        if p:
            same_track = True
            forward = c['in'] >= p['in']
            near = (c['in'] - p['out']) <= gap
            if same_track and forward and near:
                p['out'] = max(p['out'], c['out'])
                p['title'] = p['title'] + c['title']
                p.setdefault('merged', []).append({'key': c['key'], 'idx': c['idx'],
                                                    'in': round(c['in'], 3), 'out': round(c['out'], 3),
                                                    'title': c['title']})
                merged_pairs += 1
                continue
        c = dict(c)
        cues.append(c)
        last_by_track[track] = c

    stats = {'selected_cues': len(raw), 'after_merge': len(cues),
             'merged_pairs': merged_pairs, 'gap_threshold': gap}
    return cues, stats


def main():
    p = argparse.ArgumentParser()
    p.add_argument('state')
    p.add_argument('--blocks', required=True)
    p.add_argument('--gap', type=float, default=0.1)
    p.add_argument('--output', required=True)
    p.add_argument('--report')
    args = p.parse_args()

    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    blocks = json.loads(Path(args.blocks).read_text(encoding='utf-8'))
    cues, stats = collect_selected(state, blocks, gap=args.gap)
    Path(args.output).write_text(json.dumps({'cues': cues}, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.report:
        Path(args.report).write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'cues={len(cues)} selected={stats["selected_cues"]} merged_pairs={stats["merged_pairs"]}')


if __name__ == '__main__':
    main()
