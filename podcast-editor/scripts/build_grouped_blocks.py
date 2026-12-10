#!/usr/bin/env python3
"""把用户单卡片草稿里的勾选句子按源时间重叠聚合成混音块。

- 只取最终草稿中未删除的逐句
- 按草稿顺序处理；源时间重叠的相邻句子进入同一个大 block
- block 内句子按参考时间排序，仍保留说话人
- 未勾选句子写入 state.cut，工作台里不显示/不参与试听
- block 边界：相邻句子源时间不重叠
"""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('state')
    p.add_argument('--blocks', required=True)
    p.add_argument('--locals-config', required=True)
    p.add_argument('--alignment', required=True)
    p.add_argument('--output-data', required=True)
    p.add_argument('--output-state', required=True)
    args = p.parse_args()

    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    bmap = {b['key']: b for b in json.loads(Path(args.blocks).read_text(encoding='utf-8'))['blocks']}
    cfg = json.loads(Path(args.locals_config).read_text(encoding='utf-8'))
    align = json.loads(Path(args.alignment).read_text(encoding='utf-8'))
    base = Path(args.locals_config).resolve().parent

    file_deltas = {}
    for seg in align.get('segments', []):
        f = Path(seg['file']).resolve()
        rel = f.relative_to(base).as_posix() if base in f.parents else f.name
        file_deltas.setdefault(rel, seg.get('delta', 0))

    # build_local_cards 的 part 是跨说话人的全局序号：晓晓1 / 新元2 / YY1=3 / YY2=4 / YY3=5
    part_file = {}
    part_no = 1
    for sp, items in cfg.items():
        for item in items:
            part_file[part_no] = item['file']
            part_no += 1

    selected, all_items = [], []
    for k in state.get('free', {}).get('order', []):
        b = bmap.get(k)
        if not b:
            continue
        delta = b.get('ref_start', b['start']) - b['start']
        if delta > 1e8:
            delta = 0
        off = set(state.get('free', {}).get('cut', {}).get(k, []))
        for i, c in enumerate(b['cues']):
            item = {'key': k, 'idx': i, 'sp': b['theme'], 'part': b['part'],
                    'in': c['s'] + delta, 'out': c['e'] + delta,
                    'local_s': c['s'], 'local_e': c['e'], 't': c['t'],
                    'file': part_file.get(b['part'], cfg.get(b['theme'], [{}])[0].get('file', '')),
                    'delta': delta, 'selected': i not in off}
            all_items.append(item)
            if item['selected']:
                selected.append(item)

    groups = []
    cur = None
    for c in sorted(all_items, key=lambda x: x['in']):
        if cur and c['in'] <= cur['end'] + 0.05:
            cur['items'].append(c)
            cur['end'] = max(cur['end'], c['out'])
        else:
            if cur:
                groups.append(cur)
            cur = {'items': [c], 'start': c['in'], 'end': c['out']}
    if cur:
        groups.append(cur)

    blocks = []
    key_to_group = {}
    for gi, g in enumerate(groups, 1):
        gid = f'G{gi:03d}'
        items = sorted(g['items'], key=lambda x: x['in'])
        start, end = g['start'], g['end']
        cues = []
        for c in items:
            cid = f'{gid}-{len(cues) + 1:02d}'
            cues.append({'id': cid, 'sp': c['sp'], 'part': c['part'], 'file': c['file'],
                         'delta': c['delta'], 's': round(c['in'] - start, 3),
                         'e': round(c['out'] - start, 3), 'local_s': c['local_s'],
                         'local_e': c['local_e'], 't': c['t'],
                         'source_key': c['key'], 'source_index': c['idx']})
            key_to_group.setdefault(c['key'], gid)
        blocks.append({'id': gid, 'ref_start': round(start, 3),
                       'ref_end': round(g['end'], 3),
                       'dur': round(g['end'] - start, 3),
                       'title': ' / '.join(x['t'] for x in items[:2]),
                       'cues': cues})

    cuts = {}
    for it in all_items:
        if not it['selected']:
            gid = key_to_group.get(it['key'])
            if not gid:
                continue
            b = next((x for x in blocks if x['id'] == gid), None)
            if not b:
                continue
            for c in b['cues']:
                if c['source_key'] == it['key'] and c['source_index'] == it['idx']:
                    cuts[c['id']] = True

    jy = {}
    for old_key in state.get('jy', {}):
        gid = key_to_group.get(old_key)
        if gid:
            jy[gid] = True
    selected_groups = {gid for gid, keys in ((b['id'], {c['source_key'] for c in b['cues']
                        if (c['source_key'], c['source_index']) in {(x['key'], x['idx']) for x in selected}})
                       for b in blocks) if keys}
    order = [b['id'] for b in sorted(blocks, key=lambda x: x['ref_start'])
             if b['id'] in selected_groups]

    acts_in = state.get('free', {}).get('acts', [])
    counts = [0] * max(1, len(acts_in))
    if order and acts_in:
        per = max(1, len(order) // len(acts_in))
        for i in range(len(order)):
            counts[min(len(acts_in) - 1, i // per)] += 1
    acts = [{'name': a['name'], 'n': counts[i]} for i, a in enumerate(acts_in)] or [
        {'name': '混音块草稿', 'n': len(order)}]

    data = {'meta': {'podcast_name': '野话·混音块工作台'},
            'blocks': blocks, 'file_deltas': file_deltas,
            'tracks': {sp: {'file': cfg[sp][0]['file']} for sp in cfg}}
    out_state = {'view': 'free', 'free': {'order': order, 'cut': cuts, 'acts': acts},
                 'jy': jy, 'sel': None, 'open': {}}
    Path(args.output_data).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    Path(args.output_state).write_text(json.dumps(out_state, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'blocks={len(blocks)} cues={sum(len(b["cues"]) for b in blocks)} order={len(order)} cuts={len(cuts)} jy={len(jy)}')


if __name__ == '__main__':
    main()
