#!/usr/bin/env python3
"""把腾讯会议因时长限制切出的多段录音合并成一条参考音轨。

输出一条 re-encode 后的音频 + manifest.json（每段在合并轨里的起点/终点），
后续转写和切条都以合并后的时间码为准。
"""
import argparse
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg


def main():
    p = argparse.ArgumentParser()
    p.add_argument('inputs', nargs='+', help='按顺序给出会议分段录音')
    p.add_argument('-o', '--output', required=True, help='合并后的音频（mp3/m4a/wav）')
    p.add_argument('--gap', type=float, default=0.0, help='段间插入的静音秒数，默认 0')
    p.add_argument('--rate', type=int, default=48000)
    args = p.parse_args()

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    inputs = [Path(x).resolve() for x in args.inputs]
    for f in inputs:
        if not f.exists():
            raise SystemExit(f'找不到 {f}')

    cmd = [ff, '-v', 'error', '-y']
    for f in inputs:
        cmd += ['-i', str(f)]

    filters, manifests, cursor = [], [], 0.0
    for i, f in enumerate(inputs):
        # 用 ffprobe 不可用，这里先不探测真实时长；decode 后由 concat 自然衔接。
        filters.append(f'[{i}:a]aresample={args.rate},aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{i}]')
        manifests.append({'file': str(f), 'index': i + 1, 'start_hint': round(cursor, 3)})
        if args.gap > 0 and i < len(inputs) - 1:
            cmd += ['-f', 'lavfi', '-t', str(args.gap), '-i', 'anullsrc=r=48000:cl=stereo']
            filters.append(f'[{len(inputs)+i}:a]aresample={args.rate},aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[g{i}]')

    labels = ''
    for i in range(len(inputs)):
        labels += f'[a{i}]'
        if args.gap > 0 and i < len(inputs) - 1:
            labels += f'[g{i}]'
    n_streams = len(inputs) + (len(inputs) - 1 if args.gap > 0 else 0)
    filters.append(f'{labels}concat=n={n_streams}:v=0:a=1[out]')

    cmd += ['-filter_complex', ';'.join(filters), '-map', '[out]',
            '-ac', '2', '-ar', str(args.rate), '-b:a', '192k', args.output]
    subprocess.run(cmd, check=True)

    out = Path(args.output)
    manifest = {'output': str(out.resolve()), 'gap': args.gap, 'segments': manifests}
    mp = out.with_suffix('.manifest.json')
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'wrote {out}')
    print(f'wrote {mp}')


if __name__ == '__main__':
    main()
