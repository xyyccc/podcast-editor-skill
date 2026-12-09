#!/usr/bin/env python3
"""按文本逐句对齐多人多段本地录音。

Local recordings may start at different times and a speaker may pause/restart,
so each speaker can have several segments. This script transcribes each local
segment separately (externally, into SRT), matches cue text against the reference
transcript, and outputs one delta per local segment.

Input local_recordings.json:
{
  "小薇": [
    {"file": "xiaowei_p1.mp3", "srt": "xiaowei_p1.srt", "part": 1},
    {"file": "xiaowei_p2.mp3", "srt": "xiaowei_p2.srt", "part": 2}
  ]
}
"""
import argparse
import difflib
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt

FILLERS = {'嗯', '啊', '呃', '哦', '对', '是的', '好的', 'ok', '明白', '可以', '嗯嗯', '对对'}


def norm(t):
    t = t.lower()
    t = re.sub(r'[\s,，。！？!?、；;：:…\-—"“”\'‘’()（）]', '', t)
    return t


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--cues', required=True, help='合并后会议音频的 cues.json')
    p.add_argument('--config', required=True, help='local_recordings.json')
    p.add_argument('-o', '--output', default='alignment.json')
    args = p.parse_args()

    ref = json.loads(Path(args.cues).read_text(encoding='utf-8'))['cues']
    cfg = json.loads(Path(args.config).read_text(encoding='utf-8'))

    ref_by_sp = {}
    for i, c in enumerate(ref):
        ref_by_sp.setdefault(c['sp'].strip('[]'), []).append((i, c))

    segments, parts, global_deltas = [], {}, []
    for sp, entries in cfg.items():
        ref_list = ref_by_sp.get(sp, [])
        ref_tokens = [norm(c['t']) for _, c in ref_list]
        for si, entry in enumerate(entries, 1):
            srt = Path(entry['srt'])
            if not srt.exists():
                raise SystemExit(f'找不到本地转写 {srt}')
            loc = parse_srt(str(srt))
            loc_tokens = [norm(c['t']) for c in loc]

            # 过滤掉太短/纯语气词，只拿有信息量的句子做锚点
            ref_keep = [(j, t) for j, t in enumerate(ref_tokens) if len(t) >= 4 and t not in FILLERS]
            loc_keep = [(j, t) for j, t in enumerate(loc_tokens) if len(t) >= 4 and t not in FILLERS]
            sm = difflib.SequenceMatcher(None, [t for _, t in ref_keep],
                                         [t for _, t in loc_keep], autojunk=False)
            deltas = []
            for block in sm.get_matching_blocks():
                if block.size == 0:
                    continue
                if block.size < 2 and len(ref_keep[block.a][1]) < 12:
                    continue
                for k in range(block.size):
                    rj = ref_keep[block.a + k][0]
                    lj = loc_keep[block.b + k][0]
                    deltas.append(round(ref_list[rj][1]['s'] - loc[lj]['s'], 3))
            if not deltas:
                raise SystemExit(f'{sp} 段{si} 没有足够文本锚点，请用 --offset 手填')
            delta = round(statistics.median(deltas), 3)
            conf = round(len(deltas) / max(1, len(loc_keep)), 3)
            global_deltas.append(delta)
            local_start = max(0.0, min(c['s'] for c in loc) - 2.0)
            local_end = max(c['e'] for c in loc) + 2.0
            info = {
                'file': str(Path(entry['file']).resolve()),
                'delta': delta, 'method': 'text', 'confidence': conf,
                'matched': len(deltas), 'local_cues': len(loc),
                'local_start': round(local_start, 3),
                'local_end': round(local_end, 3),
                'ref_start': round(local_start + delta, 3),
                'ref_end': round(local_end + delta, 3)
            }
            if entry.get('part'):
                info['part'] = str(entry['part'])
            segments.append({'speaker': sp, 'segment': si, **info})
            parts.setdefault(sp, {})[str(entry.get('part') or si)] = info
            print(f'{sp} seg{si}: Δ={delta:+.3f}s matched={len(deltas)}/{len(loc_keep)} conf={conf}')

    out = {
        'tracks': [
            {'speaker': sp, 'file': parts[sp][next(iter(parts[sp]))]['file'],
             'delta': round(statistics.median([
                 s['delta'] for s in segments if s['speaker'] == sp]), 3),
             'method': 'text'}
            for sp in parts
        ],
        'parts': parts,
        'segments': segments,
    }
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'wrote {args.output}')


if __name__ == '__main__':
    main()
