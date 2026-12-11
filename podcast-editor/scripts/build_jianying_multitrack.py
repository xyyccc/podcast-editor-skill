#!/usr/bin/env python3
"""生成剪映多轨精剪草稿：每人/每段本地音频一条独立轨道。

输入：
- edl_singlemix.json：最终勾选句聚类后的 EDL
- alignment_parts.json：三人五段录音的真实 Δ
- gains_loudnorm.json：五个本地文件的响度增益

输出：
- DraftFolder 标准草稿目录，含 draft_content.json / draft_meta_info.json
- 工程内复制的 5 条本地音频
"""
import argparse
import json
import math
import shutil
from pathlib import Path

import pyJianYingDraft as draft


def part_for_file(name):
    if name.startswith('YY-1'):
        return 3
    if name.startswith('YY-2'):
        return 4
    if name.startswith('YY-3'):
        return 5
    if name.startswith('晓晓'):
        return 1
    if name.startswith('新元'):
        return 2
    return 1


def track_name(sp, file):
    return sp if sp != 'YY' else Path(file).stem


def pick_alignment(alignment, sp, ref_t):
    cands = [s for s in alignment.get('segments', []) if s['speaker'] == sp]
    for s in cands:
        if s['ref_start'] - 0.02 <= ref_t <= s['ref_end'] + 0.02:
            return s
    if not cands:
        return None
    return min(cands, key=lambda s: min(abs(ref_t - s['ref_start']), abs(ref_t - s['ref_end'])))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--edl', required=True)
    p.add_argument('--alignment', required=True)
    p.add_argument('--gains', required=True)
    p.add_argument('--draft-library', required=True)
    p.add_argument('--media-base', default=None,
                   help='EDL 中相对音频路径的根目录；默认取 EDL 所在目录')
    p.add_argument('--name', default='野话第二期-五轨精剪')
    p.add_argument('--merge-gap', type=float, default=0.45,
                   help='同一音轨相邻片段间隔≤该秒数时合并，默认0.45；从 EDL 层兜底')
    args = p.parse_args()

    edl_doc = json.loads(Path(args.edl).read_text(encoding='utf-8'))
    edl = edl_doc['segments']
    final_clips = edl_doc.get('clips')
    media_base = Path(args.media_base).resolve() if args.media_base else Path(args.edl).resolve().parent
    alignment = json.loads(Path(args.alignment).read_text(encoding='utf-8'))
    gains = json.loads(Path(args.gains).read_text(encoding='utf-8'))
    library = Path(args.draft_library).resolve()
    library.mkdir(parents=True, exist_ok=True)
    draft_dir = library / args.name
    if draft_dir.exists():
        shutil.rmtree(draft_dir)

    folder = draft.DraftFolder(str(library))
    script = folder.create_draft(args.name, 1920, 1080, 30, maintrack_adsorb=True, allow_replace=True)

    track_refs = {}
    for sp, name in [('晓晓', '晓晓'), ('新元', '新元'), ('YY', 'YY-1'), ('YY', 'YY-2'), ('YY', 'YY-3')]:
        key = name
        if key not in track_refs:
            track_refs[key] = script.append_track(draft.TrackSpec(draft.TrackType.audio, name=name))

    cursor = 0.0
    plans = []
    stats = {'segments': 0, 'clips': 0, 'merged_clips': 0,
             'clamped_clips': 0, 'tracks': list(track_refs)}

    if final_clips:
        # 来自 block_timeline_edl.py：每轨片段已带 file/local_in/local_out/target_in/out
        for c in final_clips:
            src = Path(c['file'])
            if not src.is_absolute():
                src = media_base / src
            src = src.resolve()
            if not src.exists():
                raise FileNotFoundError(src)
            part = part_for_file(src.name)
            sp = c['sp']
            tname = track_name(sp, src.name)
            gain_db = gains.get(f'{part}|{sp}', {}).get('gain_db', 0)
            target_start = float(c['target_in'])
            target_dur = max(0.01, float(c['target_out']) - target_start)
            source_start = max(0.0, float(c['local_in']))
            source_dur = max(0.01, float(c['local_out']) - source_start)
            plans.append({'track': tname, 'src': src, 'sp': sp, 'part': part,
                          'source_start': source_start, 'source_dur': source_dur,
                          'target_start': target_start, 'target_dur': target_dur,
                          'gain_db': gain_db, 'volume': 10 ** (gain_db / 20)})
        stats['segments'] = len(edl)
        cursor = max([float(c['target_out']) for c in final_clips], default=0.0)
    else:
      for i, seg in enumerate(edl, 1):
        a, b = seg['in'], seg['out']
        pre = seg.get('pre_roll', 0.04)
        post = seg.get('post_roll', 0.12)
        dur = max(0.05, b - a + pre + post)
        for sp in seg.get('speakers', [seg['speaker']]):
            al = pick_alignment(alignment, sp, (a + b) / 2)
            if not al:
                continue
            src = Path(al['file']).resolve()
            if not src.exists():
                raise FileNotFoundError(src)
            part = part_for_file(src.name)
            tname = track_name(sp, src.name)
            delta = al.get('delta', 0)
            gain_db = gains.get(f'{part}|{sp}', {}).get('gain_db', 0)
            volume = 10 ** (gain_db / 20)
            source_start = max(0.0, a - delta - pre)
            plans.append({'track': tname, 'src': src, 'sp': sp, 'part': part,
                          'source_start': source_start, 'source_dur': dur,
                          'target_start': cursor, 'target_dur': dur,
                          'gain_db': gain_db, 'volume': volume})
        cursor += dur
        stats['segments'] += 1

    # EDL 层兜底：旧版 EDL 才需要；block_timeline_edl 的 clips 已经完成合并，不再二次合并
    if final_clips:
        merged_plans = plans
    else:
        merged_plans = []
        for plan in plans:
            prev = merged_plans[-1] if merged_plans else None
            if prev:
                same_track = prev['track'] == plan['track'] and prev['src'] == plan['src']
                source_gap = abs(plan['source_start'] - (prev['source_start'] + prev['source_dur']))
                target_gap = abs(plan['target_start'] - (prev['target_start'] + prev['target_dur']))
                source_forward = plan['source_start'] >= prev['source_start']
                target_forward = plan['target_start'] >= prev['target_start']
                containable = source_forward and target_forward
                if same_track and containable and source_gap <= max(args.merge_gap, 0) and target_gap <= max(args.merge_gap, 0):
                    prev['target_dur'] = max(prev['target_dur'],
                                             plan['target_start'] + plan['target_dur'] - prev['target_start'])
                    prev['source_dur'] = max(prev['source_dur'],
                                             plan['source_start'] + plan['source_dur'] - prev['source_start'])
                    stats['merged_clips'] += 1
                    continue
            merged_plans.append(plan)

    materials = {}
    for plan in merged_plans:
        tname = plan['track']
        if tname not in materials:
            materials[tname] = draft.AudioMaterial(str(plan['src']), material_name=tname)
        material = materials[tname]
        material_seconds = material.duration / 1e6
        source_start = plan['source_start']
        source_dur = plan['source_dur']
        target_dur = plan['target_dur']
        if source_start >= material_seconds - 0.01:
            source_start = max(0.0, material_seconds - 0.01)
            source_dur = 0.01
            target_dur = 0.01
            stats['clamped_clips'] += 1
        elif source_start + source_dur > material_seconds:
            cut = source_start + source_dur - material_seconds
            source_dur = max(0.01, source_dur - cut)
            target_dur = max(0.01, target_dur - cut)
            stats['clamped_clips'] += 1
        source = draft.Timerange(int(round(source_start * 1e6)),
                                 int(round(source_dur * 1e6)))
        target = draft.Timerange(int(round(plan['target_start'] * 1e6)),
                                 int(round(target_dur * 1e6)))
        clip = draft.AudioSegment(materials[tname], target, source_timerange=source,
                                  volume=plan['volume'])
        script.add_segment(clip, track_refs[tname])
        stats['clips'] += 1

    script.save()
    meta_path = draft_dir / 'draft_meta_info.json'
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        meta['draft_name'] = args.name
        meta['draft_fold_path'] = ''
        meta['draft_root_path'] = ''
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    (draft_dir / '工程说明.txt').write_text(
        f'{args.name} · 五轨精剪草稿\n'
        '轨道：晓晓 / 新元 / YY-1 / YY-2 / YY-3\n'
        '每条轨上只放该人最终勾选的句子；同一时间的多轨片段按 block 时间线对齐。\n'
        '片段音量已按五条本地音轨响度分别设置。\n',
        encoding='utf-8')
    (draft_dir / '工程统计.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'draft={draft_dir} clips={stats["clips"]} duration={cursor:.3f}s')


if __name__ == '__main__':
    main()
