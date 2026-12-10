#!/usr/bin/env python3
"""从用户单卡片草稿生成"按勾选逐句 + 重叠即混音"的 EDL。

- 只读取 state.free.order 中的卡片
- 只读取未在 state.free.cut[k] 中删除的逐句
- 按草稿顺序处理；相邻句子若参考时间重叠，则合并成一个混音段
- 不重叠的句子保持单句
- 删除首尾句后，段时间由剩余句子的 min/max 自动收缩
"""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('state')
    p.add_argument('--blocks', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--report', required=True)
    args = p.parse_args()

    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    bmap = {b['key']: b for b in json.loads(Path(args.blocks).read_text(encoding='utf-8'))['blocks']}
    selected = []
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
            selected.append({'key': k, 'idx': i, 'sp': b['theme'], 'part': b['part'],
                             'in': c['s'] + delta, 'out': c['e'] + delta,
                             'title': c['t'], 'block_title': b['title']})

    segs, groups = [], []
    cur = None
    for c in selected:
        if cur and cur['start'] - 0.05 <= c['in'] <= cur['end'] + 0.05:
            cur['items'].append(c)
            cur['end'] = max(cur['end'], c['out'])
        else:
            if cur:
                groups.append(cur)
            cur = {'items': [c], 'start': c['in'], 'end': c['out']}
    if cur:
        groups.append(cur)

    for g in groups:
        items = g['items']
        speakers = sorted({x['sp'] for x in items})
        segs.append({'speaker': items[0]['sp'], 'in': round(min(x['in'] for x in items), 3),
                     'out': round(g['end'], 3), 'part': items[0]['part'],
                     'key': items[0]['key'], 'cue': f"{items[0]['key']}#{items[0]['idx']}",
                     'title': ' / '.join(x['title'] for x in items[:2]),
                     'speakers': speakers,
                     'blocks': sorted({x['key'] for x in items})})
    # 块内余量按间隔一半；块尾保留整段间隔，下一块开头不再吃这段间隔
    ordered = sorted(segs, key=lambda s: s['in'])
    for i, s in enumerate(ordered):
        gap_before = s['in'] - ordered[i - 1]['out'] if i > 0 else 0.24
        gap_after = ordered[i + 1]['in'] - s['out'] if i + 1 < len(ordered) else 0.24
        prev_block = set(s['blocks']) & set(ordered[i - 1]['blocks']) if i > 0 else False
        next_block = set(s['blocks']) & set(ordered[i + 1]['blocks']) if i + 1 < len(ordered) else False
        s['pre_roll'] = 0 if i > 0 and not prev_block else round(min(0.8, max(0.04, gap_before / 2)), 3)
        s['post_roll'] = round(min(2.0, max(0.12, gap_after)), 3) if i + 1 < len(ordered) and not next_block else round(min(0.8, max(0.12, gap_after / 2)), 3)

    Path(args.output).write_text(json.dumps({'segments': segs}, ensure_ascii=False, indent=2), encoding='utf-8')
    Path(args.report).write_text(json.dumps(
        {'selected_cues': len(selected), 'segments': len(segs),
         'mixed_segments': sum(1 for s in segs if len(s['speakers']) > 1),
         'span': sum(s['out'] - s['in'] for s in segs)},
        ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'selected={len(selected)} segments={len(segs)} mixed={sum(1 for s in segs if len(s["speakers"])>1)}')


if __name__ == '__main__':
    main()
