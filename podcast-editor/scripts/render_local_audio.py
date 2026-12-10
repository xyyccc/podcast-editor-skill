#!/usr/bin/env python3
"""用本地单轨渲染成片：每个片段混合当时所有可用声轨，预留尾音并淡入淡出。

规则：
- 每个 EDL 片段，按参考时间从所有说话人的本地轨里各取一段（覆盖该时间的区段）
- 这些本地轨同时 amix，保留三个人同时说话/呼吸/环境声的合音效果
- 每条轨前后多留 0.15s、首尾 0.03s 淡入淡出
- 没有任何本地轨覆盖时，才回落到会议混合音轨
- 片段按 EDL 顺序拼接，不因为源时间重叠而压缩时间线

EDL JSON: {"segments":[{"speaker":"新元","in":1.0,"out":3.0}, ...]}
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg


def tracks_at(ref_t, alignment, mix_file, edl_speaker=None, overlap_speakers=None, force_speakers=None):
    """返回该参考时间上需要混合的本地轨 [(speaker, file, delta)]。

    force_speakers 优先：由去重 EDL 明确指定该子段要混哪些人。
    否则默认只取当前说话人；overlap_speakers 为真重叠说话人。
    """
    chosen = []
    if force_speakers:
        for sp in force_speakers:
            cand = [s for s in alignment.get('segments', [])
                    if s['speaker'] == sp and
                    s.get('ref_start', -1e12) <= ref_t <= s.get('ref_end', 1e12)]
            if not cand:
                cand = [s for s in alignment.get('segments', []) if s['speaker'] == sp]
            if cand:
                best = min(cand, key=lambda s: min(abs(ref_t - s['ref_start']), abs(ref_t - s['ref_end'])))
                key = (best['speaker'], best['file'])
                if key not in [(x[0], x[1]) for x in chosen]:
                    chosen.append((best['speaker'], best['file'], best.get('delta', 0)))
        return chosen or [('混合音轨', mix_file, 0.0)]

    overlap_speakers = overlap_speakers or set()
    for seg in alignment.get('segments', []):
        if seg['speaker'] != edl_speaker and seg['speaker'] not in overlap_speakers:
            continue
        if not (seg.get('ref_start', -1e12) <= ref_t <= seg.get('ref_end', 1e12)):
            continue
        key = (seg['speaker'], seg['file'])
        if key in [(x[0], x[1]) for x in chosen]:
            continue
        chosen.append((seg['speaker'], seg['file'], seg.get('delta', 0)))

    # 当前说话人必须有轨；若没覆盖则取最近的该人区段
    if edl_speaker:
        have = {x[0] for x in chosen}
        if edl_speaker not in have:
            cand = [s for s in alignment.get('segments', []) if s['speaker'] == edl_speaker]
            if cand:
                def dist(s):
                    return min(abs(ref_t - s['ref_start']), abs(ref_t - s['ref_end']))
                s = min(cand, key=dist)
                chosen.append((edl_speaker, s['file'], s.get('delta', 0)))

    if not chosen:
        chosen = [('混合音轨', mix_file, 0.0)]
    return chosen


def gain_volume(gains, speaker, part=1):
    g = gains.get(f"{part}|{speaker}")
    return 10 ** (g.get('gain_db', 0) / 20) if g else 1.0


def render_clip(ff, src, tin, tout, volume, fade, dst):
    dur = max(0.05, tout - tin)
    af = f"volume={volume:.4f}"
    if fade > 0:
        fd = min(fade, dur / 3)
        af += f",afade=t=in:st=0:d={fd:.3f},afade=t=out:st={dur-fd:.3f}:d={fd:.3f}"
    subprocess.run([ff, '-v', 'error', '-y', '-ss', f'{tin:.3f}', '-i', src,
                    '-t', f'{dur:.3f}', '-af', af, '-vn', '-ac', '2',
                    '-ar', '44100', '-b:a', '128k', str(dst)], check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('edl')
    p.add_argument('--alignment', required=True)
    p.add_argument('-o', '--output', required=True)
    p.add_argument('--mix-file', default=None, help='会议混合音轨；默认取 EDL 同目录 meeting_full.m4a')
    p.add_argument('--pre-roll', type=float, default=0.15)
    p.add_argument('--post-roll', type=float, default=0.15)
    p.add_argument('--fade', type=float, default=0.03)
    p.add_argument('--gains', default=None)
    p.add_argument('--cues', default=None, help='参考逐句 cues.json；用于判断真实重叠说话人')
    args = p.parse_args()

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    edl_path = Path(args.edl).resolve()
    mix_file = str(Path(args.mix_file).resolve()) if args.mix_file else str(edl_path.parent / 'meeting_full.m4a')

    segs = json.loads(edl_path.read_text(encoding='utf-8'))
    if isinstance(segs, dict):
        segs = segs.get('segments', [])
    alignment = json.loads(Path(args.alignment).read_text(encoding='utf-8'))
    cues_path = Path(args.cues) if args.cues else edl_path.parent / 'cues.json'
    ref_cues = json.loads(cues_path.read_text(encoding='utf-8'))['cues'] if cues_path.exists() else []
    gains = {}
    if args.gains and Path(args.gains).exists():
        gains = json.loads(Path(args.gains).read_text(encoding='utf-8')).get('groups', {})

    tmp = Path(tempfile.mkdtemp(prefix='podcast-render-'))
    clip_files = []
    mixed_segments = 0
    track_counter = {}

    for i, seg in enumerate(segs, 1):
        ref_t = (seg['in'] + seg['out']) / 2
        overlap = {c['sp'].strip('[]') for c in ref_cues
                   if c['sp'].strip('[]') != seg['speaker'] and
                   c['s'] < seg['out'] + args.post_roll and
                   c['e'] > seg['in'] - args.pre_roll}
        tracks = tracks_at(ref_t, alignment, mix_file, seg['speaker'], overlap,
                           seg.get('speakers'))
        track_counter[len(tracks)] = track_counter.get(len(tracks), 0) + 1
        if len(tracks) > 1:
            mixed_segments += 1

        subs = []
        for j, (sp, src, delta) in enumerate(tracks):
            head_ext = seg.get('extend_head', {}).get(sp, 0.0)
            tail_ext = seg.get('extend_tail', {}).get(sp, 0.0)
            pre = seg.get('pre_roll', args.pre_roll)
            post = seg.get('post_roll', args.post_roll)
            tin = max(0.0, seg['in'] - delta - pre - head_ext)
            tout = seg['out'] - delta + post + tail_ext
            s = tmp / f'seg_{i:04d}_tr{j:02d}.mp3'
            render_clip(ff, src, tin, tout, gain_volume(gains, sp, seg.get('part', 1)), args.fade, s)
            subs.append(s)

        dst = tmp / f'clip_{i:04d}.mp3'
        if len(subs) == 1:
            dst.write_bytes(subs[0].read_bytes())
        else:
            ins = ''.join(f'[{j}:a]' for j in range(len(subs)))
            cmd = [ff, '-v', 'error', '-y']
            for s in subs:
                cmd += ['-i', str(s)]
            cmd += ['-filter_complex',
                    f'{ins}amix=inputs={len(subs)}:duration=longest:dropout_transition=0:normalize=0[out]',
                    '-map', '[out]', '-ac', '2', '-ar', '44100', '-b:a', '128k', str(dst)]
            subprocess.run(cmd, check=True)
        clip_files.append(dst)

    lf = tmp / 'concat.txt'
    lf.write_text('\n'.join(f"file '{p}'" for p in clip_files) + '\n', encoding='utf-8')
    subprocess.run([ff, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(lf),
                    '-c', 'copy', args.output], check=True)
    print(f'wrote {args.output}: {len(segs)} segs -> {len(clip_files)} clips, '
          f'mixed_segments={mixed_segments}, tracks_per_seg={track_counter}, temp={tmp}')


if __name__ == '__main__':
    main()
