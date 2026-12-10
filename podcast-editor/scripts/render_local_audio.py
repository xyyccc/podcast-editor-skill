#!/usr/bin/env python3
"""用本地单轨渲染成片：逐段按对齐结果取源音频，前后多留一点并加淡入淡出。

若前后两段的预留区间在同一个本地文件里发生重叠，则合并成一整段取音，
不再在重叠处做硬切/二次淡入淡出。

EDL JSON 每段至少包含 speaker / in / out（参考时间，秒）；可选 part / title。
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg


def pick_source(seg, alignment):
    sp = seg['speaker']
    candidates = [s for s in alignment.get('segments', []) if s['speaker'] == sp]
    if not candidates:
        # 兼容旧 alignment.json：parts[sp][part]
        p = str(seg.get('part', 1))
        info = (alignment.get('parts', {}).get(sp) or {}).get(p)
        if info and info.get('file'):
            return info['file'], info.get('delta', 0)
        return seg.get('src'), 0.0
    t = seg['in']
    covered = [s for s in candidates if s.get('ref_start', -1e12) <= t <= s.get('ref_end', 1e12)]
    if covered:
        s = covered[0]
    elif seg.get('part'):
        s = next((x for x in candidates if str(x.get('part')) == str(seg['part'])), candidates[0])
    else:
        s = candidates[0]
    return s['file'], s.get('delta', 0)


def gain_volume(gains, seg):
    g = gains.get(f"{seg.get('part', 1)}|{seg['speaker']}")
    return 10 ** (g.get('gain_db', 0) / 20) if g else 1.0


def main():
    p = argparse.ArgumentParser()
    p.add_argument('edl')
    p.add_argument('--alignment', required=True)
    p.add_argument('-o', '--output', required=True)
    p.add_argument('--pre-roll', type=float, default=0.15, help='入点前多留秒数')
    p.add_argument('--post-roll', type=float, default=0.15, help='出点后多留秒数')
    p.add_argument('--fade', type=float, default=0.03, help='首尾淡入淡出秒数')
    p.add_argument('--gains', default=None, help='可选：分组增益 JSON（loudness_gains.json）')
    args = p.parse_args()

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    segs = json.loads(Path(args.edl).read_text(encoding='utf-8'))
    if isinstance(segs, dict):
        segs = segs.get('segments', [])
    alignment = json.loads(Path(args.alignment).read_text(encoding='utf-8'))
    gains = {}
    if args.gains and Path(args.gains).exists():
        gains = json.loads(Path(args.gains).read_text(encoding='utf-8')).get('groups', {})

    # 先算出每段的源区间；同一文件里预留区间重叠的，合并成整段
    items = []
    for i, seg in enumerate(segs, 1):
        src, delta = pick_source(seg, alignment)
        if not src:
            raise SystemExit(f'第 {i} 段找不到声轨')
        tin = max(0.0, seg['in'] - delta - args.pre_roll)
        tout = seg['out'] - delta + args.post_roll
        items.append({
            'src': src, 'tin': tin, 'tout': tout,
            'volume': gain_volume(gains, seg), 'count': 1,
            'speaker': seg['speaker']
        })

    clips = []
    for it in items:
        if clips and clips[-1]['src'] == it['src'] and it['tin'] <= clips[-1]['tout'] + 0.001:
            # 重叠：直接用这一整段本地录音，内部不再切
            prev = clips[-1]
            prev['tout'] = max(prev['tout'], it['tout'])
            prev['count'] += 1
        else:
            clips.append(dict(it))

    tmp = Path(tempfile.mkdtemp(prefix='podcast-render-'))
    lines = []
    for i, clip in enumerate(clips, 1):
        dur = max(0.05, clip['tout'] - clip['tin'])
        af = f"volume={clip['volume']:.4f}"
        if args.fade > 0:
            fd = min(args.fade, dur / 3)
            af += f",afade=t=in:st=0:d={fd:.3f},afade=t=out:st={dur-fd:.3f}:d={fd:.3f}"
        dst = tmp / f'clip_{i:04d}.mp3'
        subprocess.run([ff, '-v', 'error', '-y', '-ss', f"{clip['tin']:.3f}", '-i', clip['src'],
                        '-t', f'{dur:.3f}', '-af', af, '-vn', '-ac', '2',
                        '-ar', '44100', '-b:a', '128k', str(dst)], check=True)
        lines.append(f"file '{dst}'")

    lf = tmp / 'concat.txt'
    lf.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    subprocess.run([ff, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(lf),
                    '-c', 'copy', args.output], check=True)
    merged = sum(c['count'] - 1 for c in clips)
    print(f'wrote {args.output} ({len(segs)} segs -> {len(clips)} clips, merged={merged}, temp={tmp})')


if __name__ == '__main__':
    main()
