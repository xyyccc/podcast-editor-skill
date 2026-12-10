#!/usr/bin/env python3
"""按「本地录音 × 腾讯会议分段」逐对对齐。

会议混音由 4 段拼成，每段都要单独求 delta；主持人各 1 段本地录音 => 4 次对齐；
YY 有 3 段本地录音 => 3×4 次配对（没有交集的自动跳过）。

输出 alignment.json 的 segments[]，可直接给 render_timeline_audio.py 使用。
"""
import argparse
import difflib
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt
from align_local_text import norm, FILLERS


def cluster_deltas(deltas, gap=3.0):
    if not deltas:
        return None, 0
    ds = sorted(deltas)
    clusters, cur = [], [ds[0]]
    for d in ds[1:]:
        if d - cur[-1] <= gap:
            cur.append(d)
        else:
            clusters.append(cur)
            cur = [d]
    clusters.append(cur)
    best = max(clusters, key=len)
    return round(statistics.median(best), 3), len(best)


def fuzzy_anchors(ref_cues, loc_cues):
    """返回 (local_t, ref_t, delta, text) 锚点。"""
    ref_tokens = [norm(c['t']) for c in ref_cues]
    loc_tokens = [norm(c['t']) for c in loc_cues]
    ref_idx = [(j, t) for j, t in enumerate(ref_tokens) if len(t) >= 8 and t not in FILLERS]
    anchors = []
    for lj, t in enumerate(loc_tokens):
        if len(t) < 8 or t in FILLERS:
            continue
        scores = sorted(((difflib.SequenceMatcher(None, t, rt).ratio(), rj)
                         for rj, rt in ref_idx), reverse=True)[:2]
        if not scores or scores[0][0] < 0.72:
            continue
        if len(scores) > 1 and scores[0][0] - scores[1][0] < 0.06:
            continue
        rj = scores[0][1]
        anchors.append((loc_cues[lj]['s'], ref_cues[rj]['s'],
                        round(ref_cues[rj]['s'] - loc_cues[lj]['s'], 3), t))
    return anchors


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--cues', required=True)
    p.add_argument('--config', required=True)
    p.add_argument('-o', '--output', default='alignment.json')
    p.add_argument('--boundaries', default=None,
                   help='会议4段的参考时间边界，逗号分隔；默认从 cues 推断4等分边界')
    p.add_argument('--min-anchors', type=int, default=3)
    args = p.parse_args()

    data = json.loads(Path(args.cues).read_text(encoding='utf-8'))
    cues = data['cues']
    cfg = json.loads(Path(args.config).read_text(encoding='utf-8'))
    base = Path(args.config).resolve().parent

    if args.boundaries:
        bounds = [float(x) for x in args.boundaries.split(',')]
    else:
        # 默认使用已知4段边界；可用 --boundaries 覆盖
        bounds = [0.0, 2057.47, 4438.30, 4985.76, max(c['e'] for c in cues) + 0.01]
    if len(bounds) < 2:
        raise SystemExit('boundaries 至少需要起点和终点')

    ref_by_sp = defaultdict(list)
    for c in cues:
        ref_by_sp[c['sp'].strip('[]')].append(c)

    segments = []
    for sp, entries in cfg.items():
        ref_cues = ref_by_sp.get(sp, [])
        for si, entry in enumerate(entries, 1):
            loc = parse_srt(str(base / entry['srt']))
            anchors = fuzzy_anchors(ref_cues, loc)
            for pi in range(len(bounds) - 1):
                a, b = bounds[pi], bounds[pi + 1]
                inside = [x for x in anchors if a <= x[1] < b]
                if len(inside) < args.min_anchors:
                    continue
                delta, matched = cluster_deltas([x[2] for x in inside], gap=3.0)
                if delta is None or matched < args.min_anchors:
                    continue
                # 本地文件起点/终点可能落在会议段之外，裁到真实存在的区间
                file_end = max(c['e'] for c in loc) + 5.0
                ls = max(0.0, a - delta)
                le = min(file_end, b - delta)
                if le <= ls:
                    continue
                ra, rb = ls + delta, le + delta
                segment = {
                    'speaker': sp,
                    'segment': si,
                    'region': pi + 1,
                    'file': str((base / entry['file']).resolve()),
                    'delta': delta,
                    'method': 'meeting-part',
                    'confidence': round(matched / len(inside), 3),
                    'matched': matched,
                    'local_start': round(ls, 3),
                    'local_end': round(le, 3),
                    'ref_start': round(ra, 3),
                    'ref_end': round(rb, 3),
                }
                segments.append(segment)
                print(f'{sp} file{si} part{pi+1}: Δ={delta:+.3f}s matched={matched}/{len(inside)} '
                      f'ref={a:.1f}-{b:.1f} conf={segment["confidence"]}')

    out = {
        'tracks': [
            {'speaker': sp,
             'file': next(s['file'] for s in segments if s['speaker'] == sp),
             'delta': statistics.median([s['delta'] for s in segments if s['speaker'] == sp]),
             'method': 'meeting-part'}
            for sp in cfg
        ],
        'parts': {},
        'segments': segments,
    }
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'wrote {args.output}: {len(segments)} pairs')


if __name__ == '__main__':
    main()
