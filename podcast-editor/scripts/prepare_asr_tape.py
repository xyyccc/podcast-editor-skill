#!/usr/bin/env python3
"""把长句按停顿切成音频小块，拼成一条待重新转写的 tape，并记录时间映射。"""
import argparse
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt


def silence_mids(ff, audio, noise=-38, gap=0.12):
    r = subprocess.run([ff, '-v', 'info', '-i', str(audio), '-vn', '-ac', '1', '-ar', '16000',
                        '-af', f'silencedetect=noise={noise}dB:d={gap}', '-f', 'null', '-'],
                       stderr=subprocess.PIPE, stdout=subprocess.DEVNULL)
    t = r.stderr.decode('utf-8', 'ignore')
    ss = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', t)]
    es = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', t)]
    return [(a + b) / 2 for a, b in zip(ss, es)]


def chunk_cue(cue, mids, max_dur=10.0, min_dur=0.8):
    s, e = cue['s'], cue['e']
    if e - s <= max_dur:
        return []
    bounds = [s] + [m for m in mids if s + min_dur <= m <= e - min_dur] + [e]
    out = []
    for a, b in zip(bounds, bounds[1:]):
        if b - a <= max_dur:
            if b - a >= min_dur:
                out.append((a, b))
        else:
            n = int((b - a) / max_dur) + 1
            step = (b - a) / n
            out.extend((a + i * step, a + (i + 1) * step) for i in range(n))
    return [(a, b) for a, b in out if b - a >= min_dur]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('audio')
    p.add_argument('srt')
    p.add_argument('--tape', required=True)
    p.add_argument('--manifest', required=True)
    p.add_argument('--max-dur', type=float, default=10.0)
    p.add_argument('--min-dur', type=float, default=0.8)
    p.add_argument('--pause', type=float, default=0.5)
    args = p.parse_args()

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    rate = 16000
    r = subprocess.run([ff, '-v', 'error', '-i', str(Path(args.audio).resolve()),
                        '-vn', '-ac', '1', '-ar', str(rate), '-f', 's16le', '-'],
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    pcm = np.frombuffer(r.stdout, dtype=np.int16)
    mids = silence_mids(ff, args.audio)
    cues = parse_srt(str(Path(args.srt)))

    pieces, manifest = [], []
    cursor = 0
    for ci, cue in enumerate(cues):
        for a, b in chunk_cue(cue, mids, args.max_dur, args.min_dur):
            i0, i1 = int(a * rate), int(b * rate)
            seg = pcm[i0:i1]
            pieces.append(seg)
            dur = len(seg) / rate
            manifest.append({'cue_index': ci, 'orig_start': round(a, 3), 'orig_end': round(b, 3),
                             'tape_start': round(cursor, 3), 'tape_end': round(cursor + dur, 3)})
            cursor += dur
            gap = np.zeros(int(args.pause * rate), dtype=np.int16)
            pieces.append(gap)
            cursor += args.pause
    if not pieces:
        raise SystemExit('没有长句需要重转写')

    tape = np.concatenate(pieces)
    with wave.open(args.tape, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(tape.tobytes())
    Path(args.manifest).write_text(json.dumps({'rate': rate, 'chunks': manifest}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'tape={cursor:.1f}s chunks={len(manifest)}')


if __name__ == '__main__':
    main()
