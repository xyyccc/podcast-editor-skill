#!/usr/bin/env python3
"""把三轨块工作台 state 转成渲染 EDL。

每个 block 内按 cue 的参考时间输出片段；只有开启的 lane 和未删除的 cue 进入 EDL。
speakers 字段明确指定该 cue 时间上要混哪些人，供 renderer 使用。
"""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('state')
    p.add_argument('--data', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--jy-report', required=True)
    args = p.parse_args()

    data = json.loads(Path(args.data).read_text(encoding='utf-8'))
    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    blocks = {b['id']: b for b in data['blocks']}
    cuts = state.get('free', {}).get('cut', {})
    lanes = state.get('lanes', {})

    segs, jy = [], []
    for k in state.get('free', {}).get('order', []):
        b = blocks.get(k)
        if not b:
            continue
        if state.get('jy', {}).get(k):
            jy.append({'block': k, 'title': b['title'], 'ref_start': b['ref_start'],
                       'ref_end': b['ref_end']})
        enabled = {sp for sp in lanes.get(k, {}) if lanes[k][sp]}
        elig = [c for c in b['cues'] if not cuts.get(c['id']) and c['sp'] in enabled]
        elig.sort(key=lambda c: c['s'])
        clusters = []
        for c in elig:
            if clusters and c['s'] <= clusters[-1]['end'] + 0.05:
                clusters[-1]['cues'].append(c)
                clusters[-1]['end'] = max(clusters[-1]['end'], c['e'])
            else:
                clusters.append({'cues': [c], 'end': c['e']})
        for cl in clusters:
            cues = cl['cues']
            s = b['ref_start'] + min(x['s'] for x in cues)
            e = b['ref_start'] + max(x['e'] for x in cues)
            active = sorted(({x['sp'] for x in cues} & enabled) or {cues[0]['sp']} & enabled)
            segs.append({'speaker': cues[0]['sp'], 'in': round(s, 3), 'out': round(e, 3),
                         'part': cues[0]['part'], 'key': k,
                         'cue': cues[0]['id'], 'title': ' / '.join(x['t'] for x in cues[:2]),
                         'speakers': active})
    Path(args.output).write_text(json.dumps({'segments': segs}, ensure_ascii=False, indent=2), encoding='utf-8')
    Path(args.jy_report).write_text(json.dumps(jy, ensure_ascii=False, indent=2), encoding='utf-8')
    span = sum(x['out'] - x['in'] for x in segs)
    print(f'segments={len(segs)} span={span:.3f}s ({span/60:.2f}min) jy={len(jy)}')


if __name__ == '__main__':
    main()
