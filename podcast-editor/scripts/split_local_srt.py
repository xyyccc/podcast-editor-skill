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


def text_chunks(text, dur, max_dur):
    """先按标点切文本；估计过长的块再按字数补切。"""
    parts = [p.strip() for p in re.split(r'(?<=[。！？!?；;，,])', text) if p.strip()]
    if len(parts) < 2:
        parts = [text]
    total = max(1, sum(max(1, len(p)) for p in parts))
    refined = []
    for p in parts:
        est = dur * max(1, len(p)) / total
        n = max(1, int(est / max_dur) + 1)
        if n == 1:
            refined.append(p)
        else:
            step = len(p) / n
            refined += [p[int(i * step):int((i + 1) * step)] for i in range(n)]
    return refined


def split_cue(cue, silences, max_dur, min_dur, snap=0.8):
    """先切文本再把边界吸附到最近静音，保证文字顺序和音频顺序一致。"""
    s, e, text = cue['s'], cue['e'], cue['t']
    dur = e - s
    if dur <= max_dur:
        return [(s, e, text, cue.get('sp', 0))]

    parts = text_chunks(text, dur, max_dur)
    weights = [max(1, len(p)) for p in parts]
    total = sum(weights)
    mids = [(a + b) / 2 for a, b in silences if s + min_dur <= (a + b) / 2 <= e - min_dur]

    bounds, acc = [s], 0
    for w in weights[:-1]:
        acc += w
        target = s + dur * acc / total
        if mids:
            near = min(mids, key=lambda m: abs(m - target))
            if abs(near - target) <= snap and near > bounds[-1] + min_dur:
                target = near
        if target <= bounds[-1] + min_dur:
            target = min(e, bounds[-1] + min_dur)
        bounds.append(target)
    bounds.append(e)

    out = []
    for (a, b, p) in zip(bounds, bounds[1:], parts):
        if b - a >= min_dur:
            out.append((a, b, p, cue.get('sp', 0)))
        elif out:
            out[-1] = (out[-1][0], b, out[-1][2] + p, out[-1][3])
    return out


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
