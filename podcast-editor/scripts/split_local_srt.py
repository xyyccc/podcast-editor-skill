#!/usr/bin/env python3
"""把本地录音 SRT 的长句按真实停顿/标点细分成更短的卡片。

- 先用 ffmpeg silencedetect 找出整段录音里的静音区间
- 长句在句内静音中点处切开，保证每段至少 min_dur 秒
- 仍然过长的段按标点/字数比例再切
- 短句原样保留

Usage:
  python split_local_srt.py audio.mp3 input.srt -o output.srt \
      --max-dur 8 --min-dur 0.8 --noise -38 --gap 0.12
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt


def srt_time(t):
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f'{h:02d}:{m:02d}:{s:06.3f}'.replace('.', ',')


def silence_ranges(ff, audio, noise, gap):
    cmd = [ff, '-v', 'info', '-i', str(audio), '-vn', '-ac', '1', '-ar', '16000',
           '-af', f'silencedetect=noise={noise}dB:d={gap}', '-f', 'null', '-']
    r = subprocess.run(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL)
    text = r.stderr.decode('utf-8', 'ignore')
    starts = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', text)]
    ends = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', text)]
    return list(zip(starts, ends))


def split_text_proportional(text, s, e, max_dur, min_dur):
    parts = [p.strip() for p in re.split(r'(?<=[。！？!?；;，,])', text) if p.strip()]
    if len(parts) < 2:
        # 没标点就按逗号/空格都没有时，按长度硬切成两段
        n = max(1, int((e - s) / max_dur) + 1)
        step = len(text) / n
        parts = [text[int(i * step):int((i + 1) * step)] for i in range(n)]
    weights = [max(1, len(p)) for p in parts]
    total = sum(weights)
    out, cur = [], s
    for p, w in zip(parts, weights):
        nxt = s + (e - s) * w / total
        if out and nxt - cur < min_dur:
            out[-1][1] = nxt
            out[-1][2] += p
        else:
            out.append([cur, nxt, p])
        cur = nxt
    return out


def split_cue(cue, silences, max_dur, min_dur):
    s, e, text = cue['s'], cue['e'], cue['t']
    dur = e - s
    if dur <= max_dur:
        return [(s, e, text, cue.get('sp', 0))]
    cuts = []
    for a, b in silences:
        mid = (a + b) / 2
        if s + min_dur <= mid <= e - min_dur:
            cuts.append(mid)
    # 静音切完仍太长的段，再用标点/字数比例补切
    bounds = [s] + cuts + [e]
    out = []
    for a, b in zip(bounds, bounds[1:]):
        if b - a <= max_dur:
            if b - a >= min_dur:
                # 文本按时间比例粗分给这段
                ratio = (a - s) / dur
                ratio2 = (b - s) / dur
                seg_text = text[int(len(text) * ratio):int(len(text) * ratio2)].strip() or text
                out.append((a, b, seg_text, cue.get('sp', 0)))
        else:
            ratio = (a - s) / dur
            ratio2 = (b - s) / dur
            seg_text = text[int(len(text) * ratio):int(len(text) * ratio2)].strip() or text
            for x, y, t in split_text_proportional(seg_text, a, b, max_dur, min_dur):
                if y - x >= min_dur:
                    out.append((x, y, t, cue.get('sp', 0)))
    # 合并过短尾段
    merged = []
    for seg in out:
        if merged and seg[1] - seg[0] < min_dur:
            merged[-1] = (merged[-1][0], seg[1], merged[-1][2] + seg[2], merged[-1][3])
        else:
            merged.append(seg)
    return merged


def main():
    p = argparse.ArgumentParser()
    p.add_argument('audio')
    p.add_argument('srt')
    p.add_argument('-o', '--output', required=True)
    p.add_argument('--max-dur', type=float, default=8.0)
    p.add_argument('--min-dur', type=float, default=0.8)
    p.add_argument('--noise', type=float, default=-38)
    p.add_argument('--gap', type=float, default=0.12)
    args = p.parse_args()

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    sil = silence_ranges(ff, args.audio, args.noise, args.gap)
    cues = parse_srt(str(Path(args.srt)))
    out = []
    for c in cues:
        out.extend(split_cue(c, sil, args.max_dur, args.min_dur))
    lines = []
    for i, (s, e, t, sp) in enumerate(out, 1):
        sp = int(sp) if str(sp).isdigit() else 0
        lines += [str(i), f'{srt_time(s)} --> {srt_time(e)}', f'[{int(s//60)}:{s%60:.3f},{int(e//60)}:{e%60:.3f},{sp}]  {t}', '']
    Path(args.output).write_text('\n'.join(lines), encoding='utf-8')
    print(f'{args.srt}: {len(cues)} -> {len(out)} cues, {len(sil)} silences')


if __name__ == '__main__':
    main()
