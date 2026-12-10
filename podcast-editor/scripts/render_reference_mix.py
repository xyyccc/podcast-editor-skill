#!/usr/bin/env python3
"""生成按会议参考时间轴对齐的本地多轨混音，供工作台直接试听。

输入 alignment.json 里每个 segment 是「本地文件 × 会议段」的一对：
把 local_start-local_end 的声音放到 ref_start-ref_end 的时间点，整体 amix。
输出时长等于会议混音时长，工作台不用再按说话人标签取轨。
"""
import argparse
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--alignment', required=True)
    p.add_argument('-o', '--output', required=True)
    p.add_argument('--duration', type=float, default=None)
    p.add_argument('--gains', default=None)
    p.add_argument('--fade', type=float, default=0.0)
    args = p.parse_args()

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    al = json.loads(Path(args.alignment).read_text(encoding='utf-8'))
    segs = al.get('segments', [])
    if not segs:
        raise SystemExit('alignment 里没有 segments')
    duration = args.duration or max(s['ref_end'] for s in segs)

    gains = {}
    if args.gains and Path(args.gains).exists():
        gains = json.loads(Path(args.gains).read_text(encoding='utf-8')).get('groups', {})

    cmd = [ff, '-v', 'error', '-y']
    for s in segs:
        src = s['file']
        li = max(0.0, s['local_start'])
        le = s['local_end']
        if le <= li:
            continue
        cmd += ['-ss', f'{li:.3f}', '-t', f'{le-li:.3f}', '-i', src]

    filters, labels = [], []
    idx = 0
    for s in segs:
        li = max(0.0, s['local_start'])
        le = s['local_end']
        if le <= li:
            continue
        g = gains.get(f"1|{s['file']}")
        vol = 10 ** (g.get('gain_db', 0) / 20) if g else 1.0
        delay_ms = int(round(s['ref_start'] * 1000))
        dur = le - li
        af = f'volume={vol:.4f}'
        if args.fade > 0:
            fd = min(args.fade, dur / 3)
            af += f",afade=t=in:st=0:d={fd:.3f},afade=t=out:st={dur-fd:.3f}:d={fd:.3f}"
        filters.append(f'[{idx}:a]{af},adelay={delay_ms}|{delay_ms}[a{idx}]')
        labels.append(f'[a{idx}]')
        idx += 1
    if not labels:
        raise SystemExit('没有可用的对齐片段')
    filters.append(''.join(labels) +
                   f'amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0,'
                   f'alimiter=limit=0.95[out]')
    cmd += ['-filter_complex', ';'.join(filters), '-map', '[out]',
            '-t', f'{duration:.3f}', '-ac', '2', '-ar', '44100', '-b:a', '128k', args.output]
    subprocess.run(cmd, check=True)
    print(f'wrote {args.output}: {len(labels)} aligned segments, {duration:.1f}s')


if __name__ == '__main__':
    main()
