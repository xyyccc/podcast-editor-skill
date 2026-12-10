#!/usr/bin/env python3
"""弱迁移旧草稿到混音 block：只迁移能映射上的 block 顺序和 JY。

不为了迁就旧草稿拆开/重排 block；不做逐句删除迁移。
"""
import argparse
import collections
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('draft')
    p.add_argument('--grouped-data', required=True)
    p.add_argument('--grouped-state', required=True)
    p.add_argument('--output-state', required=True)
    p.add_argument('--report', required=True)
    args = p.parse_args()

    old = json.loads(Path(args.draft).read_text(encoding='utf-8'))
    data = json.loads(Path(args.grouped_data).read_text(encoding='utf-8'))
    base = json.loads(Path(args.grouped_state).read_text(encoding='utf-8'))
    blocks = data['blocks']

    src_to_group = {}
    for b in blocks:
        for c in b['cues']:
            key = c.get('source_key')
            if key:
                src_to_group.setdefault(key, b['id'])

    old_order = old.get('free', {}).get('order', [])
    order, matched, unmatched = [], [], []
    for k in old_order:
        gid = src_to_group.get(k)
        if gid and gid not in order:
            order.append(gid)
            matched.append(k)
        elif not gid:
            unmatched.append(k)

    jy = {}
    jy_unmatched = []
    for k in old.get('jy', {}):
        gid = src_to_group.get(k)
        if gid:
            jy[gid] = True
        else:
            jy_unmatched.append(k)

    acts_old = old.get('free', {}).get('acts', [])
    if acts_old:
        bounds = []
        acc = 0
        for a in acts_old:
            acc += a.get('n', 0)
            bounds.append(acc)
        idx = 0
        counts = [0] * len(acts_old)
        for i, k in enumerate(old_order):
            gid = src_to_group.get(k)
            if not gid or gid not in order:
                continue
            while idx < len(bounds) and i >= bounds[idx]:
                idx += 1
            if idx < len(counts):
                counts[idx] += 1
        acts = [{'name': a['name'], 'n': counts[i]} for i, a in enumerate(acts_old)]
    else:
        acts = [{'name': '混音块草稿', 'n': len(order)}]

    cut_cards = old.get('free', {}).get('cut', {})
    out = dict(base)
    out['free'] = {'order': order, 'cut': {}, 'acts': acts}
    out['jy'] = jy
    out['track'] = '__auto__'
    Path(args.output_state).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')

    report = {
        'grouped_blocks_total': len(blocks),
        'old_cards': len(old_order),
        'old_cards_mapped': len(matched),
        'old_cards_unmapped': len(unmatched),
        'program_blocks_after_migration': len(order),
        'old_jy_total': len(old.get('jy', {})),
        'old_jy_mapped': len(jy),
        'old_jy_unmapped': len(jy_unmatched),
        'partial_cue_cuts_not_migrated': len(cut_cards),
        'unmatched_cards': unmatched,
        'unmatched_jy': jy_unmatched,
    }
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'old={len(old_order)} mapped={len(matched)} unmapped={len(unmatched)} order={len(order)} jy={len(jy)}')


if __name__ == '__main__':
    main()
