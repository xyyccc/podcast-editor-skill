#!/usr/bin/env python3
"""时间线连续混音渲染：先为每位说话人拼连续轨，再整体混合。

解决按句切片造成的尾音重复、0.x 秒空白、重新起头的断裂感：
- 同一人相邻的 EDL 段若在本地时间上连续，合并成一个连续 run
- 只在 run 的首尾加预留和淡入淡出，句子中间不切、不淡入淡出
- 每位说话人生成一条与成片等长的连续轨（间隙填静音）
- 最后把所有说话人轨 amix

Usage:
  python render_timeline_audio.py edl.json --alignment alignment.json \
      --pre-roll 0.15 --post-roll 0.15 --fade 0.03 -o 成片.mp3
"""
import argparse
import json
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import imageio_ffmpeg


def find_region(sp, ref_t, alignment):
    cands = [s for s in alignment.get('segments', []) if s['speaker'] == sp]
    if not cands:
        return None
    covered = [s for s in cands if s.get('ref_start', -1e12) <= ref_t <= s.get('ref_end', 1e12)]
    if covered:
        return max(covered, key=lambda x: x.get('confidence', 0))
    def dist(s):
        return min(abs(ref_t - s['ref_start']), abs(ref_t - s['ref_end']))
    return min(cands, key=dist)


def find_region_for_file(file, ref_t, alignment):
    cands = [s for s in alignment.get('segments', []) if s['file'] == file]
    if not cands:
        return None
    covered = [s for s in cands if s.get('ref_start', -1e12) <= ref_t <= s.get('ref_end', 1e12)]
    if covered:
        return max(covered, key=lambda x: x.get('confidence', 0))
    # 全轨模式不能用最近段硬套：早期/晚期不属于该文件时直接跳过
    return None


def build_runs_all(segs, alignment, mix_file, join_gap):
    """不依赖 ASR 说话人：每个片段都从所有本地文件取对应时间，拼成多条连续轨。"""
    by_file = defaultdict(list)
    files = []
    for s in alignment.get('segments', []):
        if s['file'] not in files:
            files.append(s['file'])
    if not files:
        files = [mix_file]

    render_t = 0.0
    for seg in segs:
        dur = seg['out'] - seg['in']
        ref_t = (seg['in'] + seg['out']) / 2
        for file in files:
            region = find_region_for_file(file, ref_t, alignment)
            if not region:
                continue
            delta = region.get('delta', 0)
            run = {'src': file, 'render_in': render_t, 'render_out': render_t + dur,
                   'local_in': seg['in'] - delta, 'local_out': seg['out'] - delta}
            runs = by_file[file]
            if runs:
                prev = runs[-1]
                contiguous = (run['render_in'] - prev['render_out'] <= join_gap and
                              run['local_in'] >= prev['local_in'] - 0.05 and
                              run['local_in'] <= prev['local_out'] + join_gap)
                if contiguous:
                    prev['render_out'] = run['render_out']
                    prev['local_out'] = max(prev['local_out'], run['local_out'])
                    continue
            runs.append(run)
        render_t += dur
    return by_file, render_t


def build_runs(segs, alignment, mix_file, join_gap):
    """按成片时间顺序，为每位说话人建立连续 run。"""
    by_sp = defaultdict(list)
    render_t = 0.0
    for seg in segs:
        dur = seg['out'] - seg['in']
        ref_t = (seg['in'] + seg['out']) / 2
        sp = seg['speaker']
        region = find_region(sp, ref_t, alignment)
        if region:
            src = region['file']
            delta = region.get('delta', 0)
        else:
            src, delta = mix_file, 0.0
        local_in = seg['in'] - delta
        local_out = seg['out'] - delta
        run = {'src': src, 'render_in': render_t, 'render_out': render_t + dur,
               'local_in': local_in, 'local_out': local_out}
        runs = by_sp[sp]
        if runs:
            prev = runs[-1]
            contiguous = (run['render_in'] - prev['render_out'] <= join_gap and
                          run['local_in'] >= prev['local_in'] - 0.05 and
                          run['local_in'] <= prev['local_out'] + join_gap and
                          prev['src'] == run['src'])
            if contiguous:
                prev['render_out'] = run['render_out']
                prev['local_out'] = max(prev['local_out'], run['local_out'])
                render_t = run['render_out']
                continue
        runs.append(run)
        render_t = run['render_out']
    return by_sp, render_t


def make_silence(ff, dur, dst, rate=44100):
    subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    f'anullsrc=r={rate}:cl=stereo', '-t', f'{max(0.001, dur):.3f}',
                    '-ac', '2', '-ar', str(rate), '-b:a', '128k', str(dst)], check=True)


def render_speaker_track(ff, runs, total, tmp, name, pre, post, fade, volume):
    pieces = []
    cur = 0.0
    for i, run in enumerate(runs):
        start = max(0.0, run['render_in'] - pre)
        if start > cur:
            s = tmp / f'{name}_sil_{i:04d}.mp3'
            make_silence(ff, start - cur, s)
            pieces.append(s)
        li = max(0.0, run['local_in'] - (start - run['render_in'] + pre))
        # 简化：直接按 run 本地范围前后预留取音，并在成片 timeline 上对齐
        li = max(0.0, run['local_in'] - pre)
        lo = run['local_out'] + post
        dur = lo - li
        s = tmp / f'{name}_run_{i:04d}.mp3'
        af = f'volume={volume:.4f}'
        if fade > 0:
            fd = min(fade, dur / 3)
            af += f",afade=t=in:st=0:d={fd:.3f},afade=t=out:st={dur-fd:.3f}:d={fd:.3f}"
        subprocess.run([ff, '-v', 'error', '-y', '-ss', f'{li:.3f}', '-i', run['src'],
                        '-t', f'{dur:.3f}', '-af', af, '-vn', '-ac', '2',
                        '-ar', '44100', '-b:a', '128k', str(s)], check=True)
        pieces.append(s)
        cur = start + dur
    if cur < total:
        s = tmp / f'{name}_sil_end.mp3'
        make_silence(ff, total - cur, s)
        pieces.append(s)
    if not pieces:
        s = tmp / f'{name}_sil_all.mp3'
        make_silence(ff, total, s)
        pieces.append(s)
    lf = tmp / f'{name}_concat.txt'
    lf.write_text('\n'.join(f"file '{p}'" for p in pieces) + '\n', encoding='utf-8')
    out = tmp / f'{name}_track.mp3'
    subprocess.run([ff, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(lf),
                    '-c', 'copy', str(out)], check=True)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('edl')
    p.add_argument('--alignment', required=True)
    p.add_argument('-o', '--output', required=True)
    p.add_argument('--mix-file', default=None)
    p.add_argument('--pre-roll', type=float, default=0.15)
    p.add_argument('--post-roll', type=float, default=0.15)
    p.add_argument('--fade', type=float, default=0.03)
    p.add_argument('--gains', default=None)
    p.add_argument('--all-tracks', action='store_true',
                   help='不依赖 ASR 说话人：每段都取所有本地文件对应时间并整体混音')
    args = p.parse_args()

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    edl_path = Path(args.edl).resolve()
    mix_file = str(Path(args.mix_file).resolve()) if args.mix_file else str(edl_path.parent / 'meeting_full.m4a')
    segs = json.loads(edl_path.read_text(encoding='utf-8'))
    if isinstance(segs, dict):
        segs = segs.get('segments', [])
    alignment = json.loads(Path(args.alignment).read_text(encoding='utf-8'))
    gains = {}
    if args.gains and Path(args.gains).exists():
        gains = json.loads(Path(args.gains).read_text(encoding='utf-8')).get('groups', {})

    join_gap = args.pre_roll + args.post_roll + 0.05
    if args.all_tracks:
        by_sp, total = build_runs_all(segs, alignment, mix_file, join_gap)
    else:
        by_sp, total = build_runs(segs, alignment, mix_file, join_gap)
    total += args.post_roll

    tmp = Path(tempfile.mkdtemp(prefix='podcast-timeline-'))
    tracks = []
    for si, (sp, runs) in enumerate(by_sp.items()):
        if not runs:
            continue
        vol = 1.0
        g = gains.get(f"1|{sp}")
        if g:
            vol = 10 ** (g.get('gain_db', 0) / 20)
        tracks.append(render_speaker_track(ff, runs, total, tmp, f'track{si}_{si}',
                                           args.pre_roll, args.post_roll, args.fade, vol))

    out = Path(args.output)
    if len(tracks) == 1:
        out.write_bytes(tracks[0].read_bytes())
    else:
        cmd = [ff, '-v', 'error', '-y']
        for t in tracks:
            cmd += ['-i', str(t)]
        cmd += ['-filter_complex',
                f"{''.join(f'[{i}:a]' for i in range(len(tracks)))}"
                f"amix=inputs={len(tracks)}:duration=longest:dropout_transition=0:normalize=0,"
                f"alimiter=limit=0.95[out]",
                '-map', '[out]', '-ac', '2', '-ar', '44100', '-b:a', '128k', str(out)]
        subprocess.run(cmd, check=True)
    print(f'wrote {out}: {len(segs)} segs, {len(tracks)} speaker tracks, '
          f'runs={ {sp: len(r) for sp, r in by_sp.items()} }, total={total:.1f}s, temp={tmp}')


if __name__ == '__main__':
    main()
