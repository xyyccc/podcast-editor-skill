#!/usr/bin/env python3
"""从"重组后的 block 顺序"生成多轨时间线 EDL。

输入是混音块工作台的数据和 state：
- data: blocks_grouped*_compat.json，cue 带 file / local_s / local_e / sp / s / e
- state: 对应 state，free.order 是排好的 block 顺序

处理顺序：
1) 按 state 顺序展开每个 block 的勾选句，计算它在成片时间线上的 target_in/out，
   同时保留它在原录音里的 local_in/out 和会议参考 ref_in/out。
2) 同人单轨合并：只看同一 speaker+file 的已选句序列；若源位置和同轨剪辑位置都极近，
   就拉长成一条，取 min→max，中间用该轨真实音频带出来。
3) 多人同步：按成片时间线重叠聚类；同一段里的不同说话人按 block 内相对位置对齐。
4) 输出 clips（最终每条轨的片段）和 alignment_report（同时多轨的时间误差校验）。

与旧 state_to_mix_edl.py 的区别：这里不靠 alignment Δ 反推本地入点，
而是直接使用 cue 已经带好的 local_s/local_e。
"""
import argparse
import json
from pathlib import Path


def norm_sp(sp):
    return str(sp).strip().strip('[]')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('state')
    p.add_argument('--data', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--report', required=True)
    p.add_argument('--gap', type=float, default=0.45,
                   help='同人同轨源位置/同轨累计剪辑位置接近阈值，默认0.45秒')
    p.add_argument('--overlap-tol', type=float, default=0.05,
                   help='多人同时声段聚类/对齐容差，默认0.05秒')
    args = p.parse_args()

    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    data = json.loads(Path(args.data).read_text(encoding='utf-8'))
    bmap = {b['key']: b for b in data['blocks']}
    cuts = state.get('free', {}).get('cut', {})

    # 1. 展开勾选句并建立成片时间线
    raw = []
    cursor = 0.0
    track_cursor = {}
    for k in state.get('free', {}).get('order', []):
        b = bmap.get(k)
        if not b:
            continue
        off = set(cuts.get(k, []))
        cues = sorted([c for i, c in enumerate(b['cues']) if i not in off], key=lambda c: c['s'])
        if not cues:
            continue
        first, last = cues[0]['s'], max(c['e'] for c in cues)
        for c in cues:
            sp = norm_sp(c['sp'])
            file = c.get('file', '')
            part = c.get('part', 1)
            local_in = float(c.get('local_s', c['s']))
            local_out = float(c.get('local_e', c['e']))
            tkey = (sp, file, part)
            tc = track_cursor.get(tkey, 0.0)
            raw.append({
                'block': k, 'sp': sp, 'file': file, 'part': part,
                'local_in': local_in, 'local_out': local_out,
                'ref_in': round(b['ref_start'] + c['s'], 3),
                'ref_out': round(b['ref_start'] + c['e'], 3),
                'rel_in': round(c['s'], 3), 'rel_out': round(c['e'], 3),
                'target_in': round(cursor + c['s'] - first, 3),
                'target_out': round(cursor + c['e'] - first, 3),
                'track_edit_in': round(tc, 3), 'track_edit_out': round(tc + max(0.0, local_out - local_in), 3),
                'title': c['t'], 'merged': []
            })
            track_cursor[tkey] = tc + max(0.0, local_out - local_in)
        cursor += last - first

    # 2. 同人同轨合并：源位置和同轨剪辑位置都近，且都不倒退。
    # block 保护按"合并链的最后一个 block"判断，所以 G1+G2+G3 这种链式合并可以成立。
    order_index = {k: i for i, k in enumerate(state.get('free', {}).get('order', []))}
    clips = []
    last_by_track = {}
    merged_pairs = 0
    for c in raw:
        tkey = (c['sp'], c['file'], c['part'])
        p = last_by_track.get(tkey)
        source_gap = abs(c['local_in'] - p['local_out']) if p else None
        # 同人合并按这个人自己的连续顺序判断；中间夹了别人不影响。
        # 用同轨累计剪辑位置，不用成片绝对位置，避免被其他人的片段时长打断。
        edit_gap = abs(c['track_edit_in'] - p['track_edit_out']) if p else None
        forward = p and c['local_in'] >= p['local_in'] and c['track_edit_in'] >= p['track_edit_in']
        last_block = p['merged'][-1]['block'] if p and p.get('merged') else (p['block'] if p else None)
        pi = order_index.get(last_block)
        ci = order_index.get(c['block'])
        block_adjacent = (pi is not None and ci is not None and ci - pi in (0, 1))
        if (p and forward and block_adjacent and source_gap <= args.gap and edit_gap <= args.gap):
            p['local_out'] = max(p['local_out'], c['local_out'])
            p['ref_out'] = max(p['ref_out'], c['ref_out'])
            p['rel_out'] = max(p['rel_out'], c['rel_out'])
            p['target_out'] = max(p['target_out'], c['target_out'])
            p['track_edit_out'] = max(p['track_edit_out'], c['track_edit_out'])
            p['title'] += c['title']
            p['merged'].append({'block': c['block'], 'title': c['title'],
                                'source_gap': round(source_gap, 3), 'track_edit_gap': round(edit_gap, 3)})
            merged_pairs += 1
            continue
        c = dict(c)
        clips.append(c)
        last_by_track[tkey] = c

    # 3. 按 block + 成片时间线重叠聚类；不同 block 不能混成同一段
    clusters = []
    for c in sorted(clips, key=lambda x: x['target_in']):
        block = c['block']
        if clusters:
            cl = clusters[-1]
            same_block = block in cl['blocks']
            overlap = c['target_in'] <= cl['target_out'] + args.overlap_tol
            if same_block and overlap:
                cl['clips'].append(c)
                cl['blocks'].add(block)
                cl['target_out'] = max(cl['target_out'], c['target_out'])
                continue
        clusters.append({'clips': [c], 'blocks': {block},
                         'target_in': c['target_in'], 'target_out': c['target_out']})

    segments, alignment_errors = [], []
    for ci, cl in enumerate(clusters):
        items = cl['clips']
        speakers = sorted({x['sp'] for x in items})
        seg = {
            'index': ci + 1,
            'in': round(min(x['ref_in'] for x in items), 3),
            'out': round(max(x['ref_out'] for x in items), 3),
            'target_in': cl['target_in'], 'target_out': cl['target_out'],
            'speaker': items[0]['sp'], 'speakers': speakers,
            'blocks': sorted({x['block'] for x in items}),
            'title': ' / '.join(x['title'] for x in items[:2]),
            'clips': items,
        }
        segments.append(seg)
        if len(speakers) > 1:
            # 同一 block 内用相对 block 起点的时间比较，避免不同 block 的 ref_start 干扰
            base_rel = min(x['rel_in'] for x in items)
            base_target = cl['target_in']
            for x in items:
                source_off = x['rel_in'] - base_rel
                target_off = x['target_in'] - base_target
                err = abs(source_off - target_off)
                if err > args.overlap_tol:
                    alignment_errors.append({'segment': ci + 1, 'sp': x['sp'],
                                             'error': round(err, 3), 'title': x['title']})

    # 4. 写 EDL：clips 是最终每轨片段，segments 只用于报告/兼容
    edl = {'segments': segments, 'clips': clips, 'timeline_duration': round(cursor, 3)}
    Path(args.output).write_text(json.dumps(edl, ensure_ascii=False, indent=2), encoding='utf-8')
    report = {
        'selected_cues': len(raw), 'final_clips': len(clips),
        'merged_pairs': merged_pairs, 'merge_gap': args.gap,
        'segments': len(segments),
        'mixed_segments': sum(1 for s in segments if len(s['speakers']) > 1),
        'alignment_errors': alignment_errors,
        'max_alignment_error': round(max([e['error'] for e in alignment_errors], default=0.0), 3),
        'timeline_duration': round(cursor, 3),
    }
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'clips={len(clips)} merged={merged_pairs} segments={len(segments)} mixed={report["mixed_segments"]} max_err={report["max_alignment_error"]}')


if __name__ == '__main__':
    main()
