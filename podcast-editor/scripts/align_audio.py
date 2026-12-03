#!/usr/bin/env python3
"""
对齐「本地个人录音」与「腾讯会议混合音轨」的时间码。

约定（非常重要）：
  reference_time = local_time + delta
  local_time     = reference_time - delta
若本地录音比线上混合音轨晚开始 3 秒，则 delta = +3.0，
剪辑清单里本地轨的入点 = 参考入点 - 3.0 秒。

未提供本地录音的说话人不需要对齐，自动回落到混合音轨（delta=0）。

Usage:
  python align_audio.py --reference meeting.m4a \
      --track 新元=新元.m4a --track 小薇=小薇.m4a \
      --offset 嘉宾=1.5 \
      -o alignment.json
"""
import argparse
import json
import shutil
import subprocess
import sys

import numpy as np


def find_ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which('ffmpeg')


def decode(path, start, seconds, rate, ffmpeg):
    cmd = [ffmpeg, '-v', 'error', '-ss', str(start), '-i', path,
           '-t', str(seconds), '-f', 'f32le', '-acodec', 'pcm_f32le',
           '-ac', '1', '-ar', str(rate), 'pipe:1']
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError(f'ffmpeg 解码失败 {path}: {r.stderr.decode("utf-8", "ignore")[:300]}')
    return np.frombuffer(r.stdout, dtype='<f4').astype(np.float32).copy()


def estimate_delta(ref, loc, rate, max_lag):
    span = int(max_lag * rate)
    if len(ref) < span + rate or len(loc) < rate:
        raise RuntimeError('音频太短，无法对齐；请减小 --window 或 --max-lag')
    a = ref[span:span + int(len(ref) - span)]
    b = loc
    if len(b) < len(a):
        raise RuntimeError('本地音轨比参考窗口短，无法对齐')
    n = 1 << (len(a) + len(b) - 1).bit_length()
    A = np.fft.rfft(a - a.mean(), n)
    B = np.fft.rfft(b - b.mean(), n)
    # conj(A)*B 使 corr[k] 表示 a[0] 对齐到 b[k]；若用 A*conj(B) 方向会反过来
    corr = np.fft.irfft(np.conj(A) * B, n)[:len(b) - len(a) + 1]
    k = int(np.argmax(corr))
    delta = max_lag - k / rate
    conf = float(corr[k] / (np.mean(np.abs(corr)) + 1e-9))
    return round(float(delta), 3), round(conf, 2)


def main():
    p = argparse.ArgumentParser(description='Align local tracks to the mixed reference track')
    p.add_argument('--reference', help='腾讯会议混合音轨（自动对齐必需）')
    p.add_argument('--track', action='append', default=[], metavar='名字=文件',
                   help='提供本地录音的说话人，可重复')
    p.add_argument('--speaker', action='append', default=[],
                   help='所有参与者名字；未提供本地录音者标记为 mixed，可重复')
    p.add_argument('--offset', action='append', default=[], metavar='名字=秒',
                   help='手动指定 delta（秒），覆盖自动检测，可重复')
    p.add_argument('-o', '--output', default='alignment.json')
    p.add_argument('--rate', type=int, default=8000, help='互相关采样率，默认 8000')
    p.add_argument('--window', type=float, default=240, help='对齐窗口秒数，默认 240')
    p.add_argument('--max-lag', type=float, default=180, help='最大偏移秒数，默认 180')
    p.add_argument('--ss', type=float, default=60, help='从参考音轨第几秒开始取样，默认 60')
    args = p.parse_args()

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        sys.exit('找不到 ffmpeg：请先 pip install imageio-ffmpeg 或把 ffmpeg 放进 PATH')

    tracks = {}
    for item in args.track:
        if '=' not in item:
            sys.exit(f'--track 格式应为 名字=文件，收到：{item}')
        name, path = item.split('=', 1)
        tracks[name.strip()] = path.strip()

    manual = {}
    for item in args.offset:
        if '=' not in item:
            sys.exit(f'--offset 格式应为 名字=秒，收到：{item}')
        name, val = item.split('=', 1)
        manual[name.strip()] = float(val)

    all_speakers = [s.strip() for s in args.speaker] or list(tracks)
    for n in list(tracks) + list(manual):
        if n not in all_speakers:
            all_speakers.append(n)

    span = args.window + 2 * args.max_lag
    ref = None
    if args.reference:
        ref = decode(args.reference, args.ss, span, args.rate, ffmpeg)

    out_tracks = []
    for name in all_speakers:
        path = tracks.get(name)
        if not path:
            out_tracks.append({'speaker': name, 'file': None, 'delta': 0.0,
                               'method': 'mixed', 'confidence': None})
            continue
        if name in manual:
            out_tracks.append({'speaker': name, 'file': path, 'delta': manual[name],
                               'method': 'manual', 'confidence': None})
            continue
        if ref is None:
            sys.exit(f'{name} 既没有手动 --offset，也没有 --reference，无法对齐')
        loc = decode(path, args.ss, span, args.rate, ffmpeg)
        delta, conf = estimate_delta(ref, loc, args.rate, args.max_lag)
        out_tracks.append({'speaker': name, 'file': path, 'delta': delta,
                           'method': 'auto', 'confidence': conf})

    result = {
        'reference': {'file': args.reference, 'timeline': 'reference'},
        'rule': 'reference_time = local_time + delta; local_time = reference_time - delta',
        'rate': args.rate,
        'window': {'start': args.ss, 'duration': args.window, 'max_lag': args.max_lag},
        'tracks': out_tracks,
    }
    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f'Wrote {args.output}')
    for t in out_tracks:
        print(f"  {t['speaker']}: delta={t['delta']:+.3f}s  method={t['method']}"
              f"  conf={t['confidence']}  file={t['file'] or '(混合音轨)'}")


if __name__ == '__main__':
    main()
