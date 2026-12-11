#!/usr/bin/env python3
"""草稿预处理：把同一人连续顺序中源位置/同轨剪辑位置都极近的单句合并成一条。

这是给所有"工作台草稿 → EDL/剪映工程"链路共用的步骤。
目的：避免工程里出现一堆 0.1~0.3 秒的小段，也避免小段之间的底噪/静音缝。

每条句子同时有：
- 源时间：in / out（原录音里的位置）
- 剪辑时间：edit_in / edit_out（按节目单顺序累加出的成片绝对位置）
- 同轨剪辑时间：track_edit_in / track_edit_out（只看同一音轨时的累加位置）

合并条件（必须同时满足）：
1. 同一音轨上相邻：只看该 speaker+part 的已选句序列，中间夹了别人不影响
2. 音轨相同：speaker + part 相同（YY-1/YY-2/YY-3 视为不同轨）
3. 源时间间隔 |c.in - p.out| <= --gap（默认 0.45 秒）
4. 同轨剪辑时间间隔 |c.track_edit_in - p.track_edit_out| <= --gap
5. 能包含成一段：后句源起点与同轨剪辑起点都不倒退

是否有别人的声音是**独立判断**，不影响上面的合并；别人的句子由后续 EDL 重叠聚类按源时间对齐混音。

合并后像"加长这条音频片段"：in=min，out=max，中间直接取该轨真实音频；不切断、不留空白。
"""
import argparse
import json
from pathlib import Path


def collect_selected(state, blocks, gap=0.45):
    """展开勾选句并做同轨近邻合并。返回 (cues, stats)。"""
    bmap = {b['key']: b for b in blocks.get('blocks', [])} if isinstance(blocks, dict) else {b['key']: b for b in blocks}
    raw = []
    cursor = 0.0
    track_cursor = {}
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
            tkey = (b['theme'], b['part'])
            tc = track_cursor.get(tkey, 0.0)
            raw.append({'key': k, 'idx': i, 'sp': b['theme'], 'part': b['part'],
                        'in': sin, 'out': sout,
                        'edit_in': cursor, 'edit_out': cursor + sdur,
                        'track_edit_in': tc, 'track_edit_out': tc + sdur,
                        'title': c['t'], 'block_title': b['title']})
            cursor += sdur
            track_cursor[tkey] = tc + sdur

    cues = []
    last_by_track = {}
    merged_pairs = 0
    for c in raw:
        tkey = (c['sp'], c['part'])
        p = last_by_track.get(tkey)
        if p:
            same_track = True
            source_gap = abs(c['in'] - p['out'])
            track_edit_gap = abs(c['track_edit_in'] - p['track_edit_out'])
            source_forward = c['in'] >= p['in']
            track_edit_forward = c['track_edit_in'] >= p['track_edit_in']
            containable = source_forward and track_edit_forward
            if same_track and containable and source_gap <= gap and track_edit_gap <= gap:
                p['out'] = max(p['out'], c['out'])
                p['edit_out'] = max(p['edit_out'], c['edit_out'])
                p['track_edit_out'] = max(p['track_edit_out'], c['track_edit_out'])
                p['title'] = p['title'] + c['title']
                p.setdefault('merged', []).append({'key': c['key'], 'idx': c['idx'],
                                                    'in': round(c['in'], 3), 'out': round(c['out'], 3),
                                                    'edit_in': round(c['edit_in'], 3),
                                                    'edit_out': round(c['edit_out'], 3),
                                                    'source_gap': round(source_gap, 3),
                                                    'track_edit_gap': round(track_edit_gap, 3),
                                                    'title': c['title']})
                merged_pairs += 1
                continue
        c = dict(c)
        cues.append(c)
        last_by_track[tkey] = c

    stats = {'selected_cues': len(raw), 'after_merge': len(cues),
             'merged_pairs': merged_pairs, 'gap_threshold': gap,
             'same_track_adjacent_only': True,
             'requires_source_and_track_edit_both_close': True,
             'other_speakers_aligned_separately': True}
    return cues, stats


def main():
    p = argparse.ArgumentParser()
    p.add_argument('state')
    p.add_argument('--blocks', required=True)
    p.add_argument('--gap', type=float, default=0.45)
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
