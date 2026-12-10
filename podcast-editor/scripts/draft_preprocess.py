#!/usr/bin/env python3
"""草稿预处理：把节目单相邻、且源时间/剪辑时间都极近的同轨单句合并成一条。

这是给所有"工作台草稿 → EDL/剪映工程"链路共用的步骤。
目的：避免工程里出现一堆 0.1~0.3 秒的小段，也避免小段之间的底噪/静音缝。

每条句子同时有：
- 源时间：in / out（原录音里的位置）
- 剪辑时间：edit_in / edit_out（按节目单顺序累加出的成片绝对位置）

合并条件（必须同时满足）：
1. 节目单相邻：在 state.free.order 展开后的勾选句中紧挨着
2. 音轨相同：speaker + part 相同（YY-1/YY-2/YY-3 视为不同轨）
3. 源时间间隔 |c.in - p.out| <= --gap（默认 0.1 秒）
4. 剪辑时间间隔 |c.edit_in - p.edit_out| <= --gap
5. 能包含成一段：后句源起点不早于前句源起点，且后句剪辑起点不早于前句剪辑起点

合并后像"加长这条音频片段"：in=min，out=max，中间直接取该轨真实音频；不切断、不留空白。
"""
import argparse
import json
from pathlib import Path


def collect_selected(state, blocks, gap=0.1):
    """展开勾选句并做同轨近邻合并。返回 (cues, stats)。"""
    bmap = {b['key']: b for b in blocks.get('blocks', [])} if isinstance(blocks, dict) else {b['key']: b for b in blocks}
    raw = []
    cursor = 0.0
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
            sin, sout = c['s'] + delta, c['e'] + delta
            sdur = max(0.0, sout - sin)
            raw.append({'key': k, 'idx': i, 'sp': b['theme'], 'part': b['part'],
                        'in': sin, 'out': sout,
                        'edit_in': cursor, 'edit_out': cursor + sdur,
                        'title': c['t'], 'block_title': b['title']})
            cursor += sdur

    cues = []
    merged_pairs = 0
    for c in raw:
        p = cues[-1] if cues else None
        if p:
            same_track = (p['sp'] == c['sp'] and p['part'] == c['part'])
            source_gap = abs(c['in'] - p['out'])
            edit_gap = abs(c['edit_in'] - p['edit_out'])
            source_forward = c['in'] >= p['in']
            edit_forward = c['edit_in'] >= p['edit_in']
            containable = source_forward and edit_forward
            if same_track and containable and source_gap <= gap and edit_gap <= gap:
                p['out'] = max(p['out'], c['out'])
                p['edit_out'] = max(p['edit_out'], c['edit_out'])
                p['title'] = p['title'] + c['title']
                p.setdefault('merged', []).append({'key': c['key'], 'idx': c['idx'],
                                                    'in': round(c['in'], 3), 'out': round(c['out'], 3),
                                                    'edit_in': round(c['edit_in'], 3),
                                                    'edit_out': round(c['edit_out'], 3),
                                                    'source_gap': round(source_gap, 3),
                                                    'edit_gap': round(edit_gap, 3),
                                                    'title': c['title']})
                merged_pairs += 1
                continue
        cues.append(dict(c))

    stats = {'selected_cues': len(raw), 'after_merge': len(cues),
             'merged_pairs': merged_pairs, 'gap_threshold': gap,
             'requires_program_adjacent': True,
             'requires_source_and_edit_both_close': True}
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
