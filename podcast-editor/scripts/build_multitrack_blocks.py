#!/usr/bin/env python3
"""把三人的本地逐句按共同参考时间聚合成多轨 block，并把旧草稿状态迁移过来。"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt


def norm_text(t):
    return re.sub(r'[\s,，。！？!?、；;：:…\-—~～"“”\'‘’()（）\[\]]', '', str(t))


def load_asr_files(cfg, base):
    out = []
    for sp, items in cfg.items():
        for i, item in enumerate(items, 1):
            srt = Path(base) / item['srt']
            out.append((sp, i, item['file'], srt))
    return out


def ref_time(sp, local_t, align):
    cands = [s for s in align['segments'] if s['speaker'] == sp]
    for s in cands:
        ls, le = s['ref_start'] - s['delta'], s['ref_end'] - s['delta']
        if ls - 0.02 <= local_t <= le + 0.02:
            return local_t + s['delta'], s['delta']
    if not cands:
        return local_t, 0.0
    s = min(cands, key=lambda x: min(abs(local_t - (x['ref_start'] - x['delta'])),
                                     abs(local_t - (x['ref_end'] - x['delta']))))
    return local_t + s['delta'], s['delta']


def cluster_cues(cues, gap=1.2, max_dur=40.0):
    cues = sorted(cues, key=lambda c: (c['ref_s'], c['ref_e']))
    out, cur, cur_end = [], [], None
    for c in cues:
        if cur and (c['ref_s'] > cur_end + gap or c['ref_s'] - cur[0]['ref_s'] > max_dur):
            out.append(cur)
            cur, cur_end = [], None
        cur.append(c)
        cur_end = max(cur_end or 0, c['ref_e'])
    if cur:
        out.append(cur)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--locals-config', required=True)
    p.add_argument('--alignment', required=True)
    p.add_argument('--old-blocks', required=True)
    p.add_argument('--old-state', required=True)
    p.add_argument('--output-dir', required=True)
    p.add_argument('--gap', type=float, default=1.2)
    p.add_argument('--max-dur', type=float, default=1e9,
                   help='block 最大时长；默认不按时长切，只在三轨都静音时切')
    args = p.parse_args()

    base = Path(args.locals_config).resolve().parent
    out_dir = Path(args.output_dir)
    cfg = json.loads(Path(args.locals_config).read_text(encoding='utf-8'))
    align = json.loads(Path(args.alignment).read_text(encoding='utf-8'))
    old_blocks = json.loads(Path(args.old_blocks).read_text(encoding='utf-8'))['blocks']
    old_state = json.loads(Path(args.old_state).read_text(encoding='utf-8'))

    # 旧卡片逐句索引，用于迁移删句
    old_index = {}
    for b in old_blocks:
        for i, c in enumerate(b['cues']):
            old_index[(b['theme'], round(c['s'], 2), norm_text(c['t']))] = (b['key'], i)

    cues = []
    for sp, part, audio, srt in load_asr_files(cfg, base):
        for c in parse_srt(str(srt)):
            ref_s, delta = ref_time(sp, c['s'], align)
            ref_e, _ = ref_time(sp, c['e'], align)
            src = old_index.get((sp, round(c['s'], 2), norm_text(c['t'])))
            cues.append({'sp': sp, 'part': part, 'file': audio, 'delta': delta,
                         'local_s': round(c['s'], 3), 'local_e': round(c['e'], 3),
                         'ref_s': round(ref_s, 3), 'ref_e': round(ref_e, 3),
                         't': c['t'], 'source_key': src[0] if src else None,
                         'source_index': src[1] if src else None})

    blocks = []
    key_to_block = {}
    for ci, group in enumerate(cluster_cues(cues, args.gap, args.max_dur), 1):
        bid = f'B{ci:03d}'
        ref_start = min(c['ref_s'] for c in group)
        ref_end = max(c['ref_e'] for c in group)
        block_cues = []
        seen = {}
        for c in group:
            cid = f'{bid}-{len(block_cues) + 1:02d}'
            nc = {'id': cid, 'sp': c['sp'], 'part': c['part'], 'file': c['file'],
                  'delta': c['delta'], 's': round(c['ref_s'] - ref_start, 3),
                  'e': round(c['ref_e'] - ref_start, 3),
                  'local_s': c['local_s'], 'local_e': c['local_e'],
                  't': c['t'], 'source_key': c['source_key'],
                  'source_index': c['source_index']}
            block_cues.append(nc)
            if c['source_key']:
                key_to_block.setdefault(c['source_key'], bid)
        title = ' / '.join(c['t'] for c in group[:2])
        blocks.append({'id': bid, 'ref_start': round(ref_start, 3),
                       'ref_end': round(ref_end, 3), 'dur': round(ref_end - ref_start, 3),
                       'title': title, 'cues': block_cues})

    # 迁移旧草稿状态
    old_order = old_state.get('free', {}).get('order', [])
    order, act_index = [], {}
    acts_in = old_state.get('free', {}).get('acts', [])
    for k in old_order:
        bid = key_to_block.get(k)
        if bid and bid not in order:
            order.append(bid)
            act_index[bid] = 0
    by_id = {b['id']: b for b in blocks}
    old_by_key = {b['key']: b for b in old_blocks}
    old_cuts = old_state.get('free', {}).get('cut', {})
    allowed = set()
    for old_key in old_order:
        ob = old_by_key.get(old_key)
        if not ob:
            continue
        removed = set(old_cuts.get(old_key, []))
        for i in range(len(ob['cues'])):
            if i not in removed:
                allowed.add((old_key, i))
    cuts = {}
    for b in blocks:
        for c in b['cues']:
            src = (c['source_key'], c['source_index'])
            if src not in allowed:
                cuts[c['id']] = True
    jy = {}
    for old_key in old_state.get('jy', {}):
        bid = key_to_block.get(old_key)
        if bid:
            jy[bid] = True
    lanes = {b['id']: {sp: True for sp in sorted({c['sp'] for c in b['cues']})} for b in blocks}

    counts = [0] * max(1, len(acts_in))
    # 旧 act 计数仅在名称上保留，block 级无法逐句完全对应，按新 order 均分到已有幕
    if order and acts_in:
        per = max(1, len(order) // len(acts_in))
        for i in range(len(order)):
            counts[min(len(acts_in) - 1, i // per)] += 1
    acts = [{'name': a['name'], 'n': counts[i]} for i, a in enumerate(acts_in)] or [
        {'name': '多轨草稿', 'n': len(order)}]

    state = {'view': 'free', 'free': {'order': order, 'cut': cuts, 'acts': acts},
             'lanes': lanes, 'jy': jy, 'sel': None}
    file_deltas = {}
    for c in cues:
        file_deltas.setdefault(c['file'], c['delta'])
    data = {'meta': {'podcast_name': '野话·三轨块工作台'},
            'blocks': blocks,
            'file_deltas': file_deltas,
            'tracks': {sp: {'file': next(a for s, _, a, _ in load_asr_files(cfg, base) if s == sp)}
                       for sp in sorted({c['sp'] for c in cues})}}

    (out_dir / 'blocks_blockmix.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    (out_dir / 'state_blockmix_initial.json').write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'blocks={len(blocks)} cues={sum(len(b["cues"]) for b in blocks)} order={len(order)} cuts={len(cuts)} jy={len(jy)}')


if __name__ == '__main__':
    main()
