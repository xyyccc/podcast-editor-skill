#!/usr/bin/env python3
"""把重新转写 tape 的时间映射回本地 SRT，生成音频/文字一致的细化 SRT。"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt


def srt_time(t):
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f'{h:02d}:{m:02d}:{s:06.3f}'.replace('.', ',')


def load_text(path):
    raw = Path(path).read_text(encoding='utf-8')
    try:
        d = json.loads(raw)
        if isinstance(d, dict) and 'text' in d:
            return d['text']
        if isinstance(d, dict) and 'content' in d:
            c = d['content']
            if isinstance(c, str) and c.startswith('{'):
                return json.loads(c).get('text', c)
    except Exception:
        pass
    return raw


def parse_transcript(text):
    pat2 = re.compile(r'\[(\d+):([\d.]+),\s*(\d+):([\d.]+),\s*\d+\]\s*(.*)')
    pat3 = re.compile(r'\[(\d+):(\d+):([\d.]+),\s*(\d+):(\d+):([\d.]+),\s*\d+\]\s*(.*)')
    out = []
    for line in text.splitlines():
        line = line.strip()
        m = pat3.match(line)
        if m:
            s = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            e = int(m.group(4)) * 3600 + int(m.group(5)) * 60 + float(m.group(6))
            t = m.group(7).strip()
        else:
            m = pat2.match(line)
            if not m:
                continue
            s = int(m.group(1)) * 60 + float(m.group(2))
            e = int(m.group(3)) * 60 + float(m.group(4))
            t = m.group(5).strip()
        if t:
            out.append((s, e, t))
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('srt')
    p.add_argument('manifest')
    p.add_argument('transcript')
    p.add_argument('-o', '--output', required=True)
    args = p.parse_args()

    man = json.loads(Path(args.manifest).read_text(encoding='utf-8'))
    cues = parse_srt(str(Path(args.srt)))
    tcs = parse_transcript(load_text(args.transcript))
    candidates = defaultdict(list)
    for ch in man['chunks']:
        a, b = ch['tape_start'], ch['tape_end']
        for ts, te, txt in tcs:
            ov = min(te, b) - max(ts, a)
            if ov > 0.15:
                candidates[ch['cue_index']].append((ov, ch, ts, te, txt))
    by_chunk = defaultdict(list)
    for ci, lst in candidates.items():
        used = set()
        for ov, ch, ts, te, txt in sorted(lst, key=lambda x: x[0], reverse=True):
            sig = (ts, te, txt)
            if sig in used:
                continue
            used.add(sig)
            s = max(ch['orig_start'], ch['orig_start'] + ts - ch['tape_start'])
            e = min(ch['orig_end'], ch['orig_start'] + te - ch['tape_start'])
            if e > s:
                by_chunk[ci].append((round(s, 3), round(e, 3), txt))

    out, sources = [], []
    for i, c in enumerate(cues):
        if i in by_chunk:
            for s, e, t in sorted(by_chunk[i]):
                out.append((s, e, c.get('sp', 0), t))
                sources.append(i)
        else:
            out.append((c['s'], c['e'], c.get('sp', 0), c['t']))
            sources.append(i)

    lines = []
    for i, (s, e, sp, t) in enumerate(out, 1):
        sp = int(sp) if str(sp).isdigit() else 0
        lines += [str(i), f'{srt_time(s)} --> {srt_time(e)}', f'[{int(s//60)}:{s%60:.3f},{int(e//60)}:{e%60:.3f},{sp}]  {t}', '']
    Path(args.output).write_text('\n'.join(lines), encoding='utf-8')
    Path(str(Path(args.output).with_suffix('')) + '_meta.json').write_text(
        json.dumps({'sources': sources}, ensure_ascii=False), encoding='utf-8')
    print(f'{args.srt}: {len(cues)} -> {len(out)} cues')


if __name__ == '__main__':
    main()
