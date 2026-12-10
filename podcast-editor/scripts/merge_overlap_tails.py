#!/usr/bin/env python3
"""把重复的单轨段并入前面的混音段：延长该说话人的轨道包住尾音，再删掉重复段。"""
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
    p.add_argument('--min-overlap', type=float, default=0.2)
    args = p.parse_args()

    segs = json.loads(Path(args.edl).read_text(encoding='utf-8'))['segments']
    cues = json.loads(Path(args.cues).read_text(encoding='utf-8'))['cues']
    active = [{norm_sp(c['sp']) for c in cues
               if c['s'] < s['out'] and c['e'] > s['in']} for s in segs]

    kept, changes = [], []
    for i, original in enumerate(segs, 1):
        s = dict(original)
        sp = s['speaker']
        merged = False
        for k in kept:
            lap = min(s['out'], k['out']) - max(s['in'], k['in'])
            if lap < args.min_overlap:
                continue
            if sp not in k.get('speakers', []):
                continue
            tail = max(0.0, s['out'] - k['out'])
            head = max(0.0, k['in'] - s['in'])
            if tail > 0:
                ext = k.setdefault('extend_tail', {})
                ext[sp] = round(max(ext.get(sp, 0), tail + 0.05), 3)
            if head > 0:
                ext = k.setdefault('extend_head', {})
                ext[sp] = round(max(ext.get(sp, 0), head + 0.05), 3)
            speakers = set(k.get('speakers', [])) | active[i - 1] | {sp}
            k['speakers'] = sorted(speakers)
            changes.append({'edl_index': i, 'action': 'merged-into', 'speaker': sp,
                            'overlap': round(lap, 2), 'tail_extend': round(tail, 2),
                            'title': s.get('title', '')})
            merged = True
            break
        if merged:
            continue
        s['speakers'] = sorted(active[i - 1] or {sp})
        kept.append(s)

    Path(args.output).write_text(json.dumps({'segments': kept}, ensure_ascii=False, indent=2), encoding='utf-8')
    Path(args.report).write_text(json.dumps(changes, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'input={len(segs)} kept={len(kept)} merged={len(changes)}')


if __name__ == '__main__':
    main()
