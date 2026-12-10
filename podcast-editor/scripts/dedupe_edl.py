#!/usr/bin/env python3
"""去除 EDL 中同一源时间被重复渲染的片段。

- 用 cues.json 判断前面保留段实际混了哪些说话人
- 后面的段若与前面段源时间重叠，且说话人已在前面混音里：
  - 重叠 >=60%：删掉后面整段
  - 部分重叠：裁掉后面段的重叠部分
- 输出去重 EDL 和处理报告
"""
import argparse
import json
from pathlib import Path


def norm_sp(sp):
    return str(sp).strip('[]')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('edl')
    p.add_argument('--cues', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--report', required=True)
    p.add_argument('--drop-ratio', type=float, default=0.6)
    p.add_argument('--min-overlap', type=float, default=0.2)
    args = p.parse_args()

    segs = json.loads(Path(args.edl).read_text(encoding='utf-8'))['segments']
    cues = json.loads(Path(args.cues).read_text(encoding='utf-8'))['cues']
    active = [{norm_sp(c['sp']) for c in cues
               if c['s'] < s['out'] and c['e'] > s['in']} for s in segs]

    kept, kept_active, changes = [], [], []
    for i, original in enumerate(segs):
        s = dict(original)
        sp = s['speaker']
        best = None
        for j, k in enumerate(kept):
            lap = min(s['out'], k['out']) - max(s['in'], k['in'])
            if lap < args.min_overlap:
                continue
            k_active = kept_active[j]
            if sp not in k_active:
                continue
            ratio = lap / max(0.01, s['out'] - s['in'])
            if best is None or ratio > best[0]:
                best = (ratio, lap, j, k)
        if best:
            ratio, lap, j, k = best
            if ratio >= args.drop_ratio:
                changes.append({'edl_index': i + 1, 'action': 'drop', 'speaker': sp,
                                'overlap': round(lap, 2), 'title': s.get('title', '')})
                continue
            if s['in'] >= k['in']:
                s['in'] = round(k['out'] + 0.02, 3)
                side = 'head'
            else:
                s['out'] = round(k['in'] - 0.02, 3)
                side = 'tail'
            if s['out'] - s['in'] < 0.1:
                changes.append({'edl_index': i + 1, 'action': 'drop-short', 'speaker': sp,
                                'overlap': round(lap, 2), 'title': s.get('title', '')})
                continue
            changes.append({'edl_index': i + 1, 'action': 'trim-' + side, 'speaker': sp,
                            'overlap': round(lap, 2), 'title': s.get('title', '')})
        kept.append(s)
        kept_active.append(active[i])

    Path(args.output).write_text(json.dumps({'segments': kept}, ensure_ascii=False, indent=2), encoding='utf-8')
    Path(args.report).write_text(json.dumps(changes, ensure_ascii=False, indent=2), encoding='utf-8')
    span = sum(x['out'] - x['in'] for x in kept)
    print(f'input={len(segs)} kept={len(kept)} changes={len(changes)} span={span:.3f}s ({span/60:.2f}min)')


if __name__ == '__main__':
    main()
