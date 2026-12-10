#!/usr/bin/env python3
"""把混音块数据转成原 template-recom 可以直接读取的格式。"""
import argparse
import json
from pathlib import Path


def audio_label(file, sp):
    name = Path(file).stem if file else sp
    name = name.replace('-全段', '')
    return name or sp


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', required=True)
    p.add_argument('--state', required=True)
    p.add_argument('--config', required=True)
    p.add_argument('--output-data', required=True)
    p.add_argument('--output-state', required=True)
    p.add_argument('--output-config', required=True)
    args = p.parse_args()

    data = json.loads(Path(args.data).read_text(encoding='utf-8'))
    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    cfg = json.loads(Path(args.config).read_text(encoding='utf-8'))

    blocks = []
    for b in data['blocks']:
        cues = []
        for c in b['cues']:
            cues.append({'s': c['s'], 'e': c['e'], 'sp': f"[{c['sp']}]", 't': c['t'],
                         'file': c['file'], 'local_s': c['local_s'], 'local_e': c['local_e'],
                         'delta': c['delta'], 'part': c['part']})
        sps = sorted({c['sp'] for c in b['cues']})
        audio_sources = sorted({audio_label(c['file'], c['sp']) for c in b['cues']})
        blocks.append({'key': b['id'], 'ref_start': b['ref_start'], 'part': 1,
                       'theme': sps[0] if sps else '混音', 'star': 3,
                       'start': 0.0, 'end': b['dur'], 'dur': b['dur'],
                       'title': b['title'], 'note': '', 'skip': False,
                       'group': True, 'cues': cues, 'speakers': sps,
                       'people': sps, 'audio_sources': audio_sources})

    cut = {}
    for b in data['blocks']:
        idxs = [i for i, c in enumerate(b['cues']) if state.get('free', {}).get('cut', {}).get(c['id'])]
        if idxs:
            cut[b['id']] = idxs
    out_state = {'view': 'free',
                 'free': {'order': state.get('free', {}).get('order', []),
                          'cut': cut,
                          'acts': state.get('free', {}).get('acts', [])},
                 'track': '__auto__', 'sel': None,
                 'deltas': {sp: 0 for sp in cfg.get('tracks', {})},
                 'jy': state.get('jy', {}), 'off': {}}
    cfg['podcast_name'] = '野话-混音块工作台'
    Path(args.output_data).write_text(json.dumps({'meta': cfg.get('meta', data.get('meta', {})),
                                                  'blocks': blocks,
                                                  'tracks': cfg.get('tracks', {}),
                                                  'audio': cfg.get('audio', {}),
                                                  'parts': cfg.get('parts', {})},
                                                 ensure_ascii=False, indent=2), encoding='utf-8')
    Path(args.output_state).write_text(json.dumps(out_state, ensure_ascii=False, indent=2), encoding='utf-8')
    Path(args.output_config).write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'blocks={len(blocks)} order={len(out_state["free"]["order"])} cuts={sum(len(v) for v in cut.values())} jy={len(out_state["jy"])}')


if __name__ == '__main__':
    main()
