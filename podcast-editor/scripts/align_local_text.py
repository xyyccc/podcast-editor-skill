#!/usr/bin/env python3
"""按文本逐句对齐多人多段本地录音（支持一个文件内多段时间线）。

本地录音可能因会议分段/暂停产生了多次时间跳变，因此不能一个文件只求一个 Δ。
本脚本用「唯一长句锚点」计算每个锚点的 delta=ref_start-local_start，再按本地
时间顺序切分成偏移稳定的连续区段，每段单独输出 file/delta/ref_start/ref_end。

Input local_recordings.json:
{
  "晓晓": [{"file": "locals/晓晓.mp3", "srt": "locals/晓晓.srt"}],
  "YY": [
    {"file": "locals/yy1.m4a", "srt": "locals/yy1.srt"},
    {"file": "locals/yy2.m4a", "srt": "locals/yy2.srt"}
  ]
}
"""
import argparse
import difflib
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt

FILLERS = {'嗯', '啊', '呃', '哦', '对', '是的', '好的', 'ok', '明白', '可以', '嗯嗯', '对对'}


def norm(t):
    t = t.lower()
    t = t.replace('小小', '晓晓').replace('小肖', '晓晓')
    t = t.replace('新源', '新元').replace('新月', '新元').replace('新路', '新元')
    t = t.replace('歪歪', 'yy').replace('丫丫', 'yy')
    t = t.replace('石幺', '石瑶').replace('石遥', '石瑶')
    t = re.sub(r'[\s,，。！？!?、；;：:…\-—~～"“”\'‘’()（）]', '', t)
    return t


def track_regions(anchors, tol=3.0, min_switch=8):
    """按本地时间顺序跟踪 delta；只有连续 min_switch 个锚点支持新偏移才切换。"""
    anchors = sorted(anchors, key=lambda x: x[0])
    if len(anchors) < 3:
        return [anchors]
    cur_delta = statistics.median([a[2] for a in anchors[:min(20, len(anchors))]])
    regions = [[]]
    pending = []
    for a in anchors:
        if abs(a[2] - cur_delta) <= tol:
            regions[-1].append(a)
            pending = []
            continue
        pending.append(a)
        if len(pending) >= min_switch:
            new_delta = statistics.median([p[2] for p in pending[-min_switch:]])
            if abs(new_delta - cur_delta) > tol:
                regions.append(list(pending))
                cur_delta = new_delta
                pending = []
    if pending:
        regions[-1].extend(pending)
    return [r for r in regions if r]


def split_regions(anchors, shift_tol=6.0, min_anchors=6):
    """anchors: [(local_t, ref_t, delta, text)] sorted by local_t."""
    regions, cur = [], []
    for a in anchors:
        if not cur:
            cur = [a]
            continue
        med = statistics.median([x[2] for x in cur[-6:]])
        if len(cur) >= min_anchors and abs(a[2] - med) > shift_tol:
            regions.append(cur)
            cur = [a]
        else:
            cur.append(a)
    if cur:
        regions.append(cur)

    # 太短的区段并入相邻区段或丢弃
    merged = []
    for r in regions:
        if len(r) >= min_anchors:
            if merged and abs(statistics.median([x[2] for x in r]) -
                              statistics.median([x[2] for x in merged[-1]])) <= shift_tol:
                merged[-1].extend(r)
            else:
                merged.append(r)
        elif merged:
            merged[-1].extend(r)
    return merged


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--cues', required=True, help='合并后会议音频的 cues.json')
    p.add_argument('--config', required=True, help='local_recordings.json')
    p.add_argument('-o', '--output', default='alignment.json')
    p.add_argument('--shift-tol', type=float, default=3.0,
                   help='相邻锚点 delta 超过该秒数视为时间线跳变')
    args = p.parse_args()

    ref = json.loads(Path(args.cues).read_text(encoding='utf-8'))['cues']
    cfg = json.loads(Path(args.config).read_text(encoding='utf-8'))

    ref_by_sp = defaultdict(list)
    for i, c in enumerate(ref):
        ref_by_sp[c['sp'].strip('[]')].append((i, c))

    segments, parts = [], {}
    for sp, entries in cfg.items():
        ref_list = ref_by_sp.get(sp, [])
        ref_tokens = [norm(c['t']) for _, c in ref_list]
        ref_pos = defaultdict(list)
        for j, t in enumerate(ref_tokens):
            if len(t) >= 8 and t not in FILLERS:
                ref_pos[t].append(j)

        for si, entry in enumerate(entries, 1):
            srt = Path(entry['srt'])
            if not srt.exists():
                raise SystemExit(f'找不到本地转写 {srt}')
            loc = parse_srt(str(srt))
            loc_tokens = [norm(c['t']) for c in loc]

            # 模糊长句锚点：ASR 两段转写常有出入，不能只接受完全相同文本
            anchors = []
            ref_idx = [(j, t) for j, t in enumerate(ref_tokens) if len(t) >= 8 and t not in FILLERS]
            for lj, t in enumerate(loc_tokens):
                if len(t) < 8 or t in FILLERS:
                    continue
                scores = sorted(((difflib.SequenceMatcher(None, t, rt).ratio(), rj)
                                 for rj, rt in ref_idx), reverse=True)[:2]
                if not scores or scores[0][0] < 0.72:
                    continue
                if len(scores) > 1 and scores[0][0] - scores[1][0] < 0.06:
                    continue
                rj = scores[0][1]
                anchors.append((loc[lj]['s'], ref_list[rj][1]['s'],
                                round(ref_list[rj][1]['s'] - loc[lj]['s'], 3), t))
            if len(anchors) < 6:
                for lj, t in enumerate(loc_tokens):
                    if len(t) < 8 or t in FILLERS:
                        continue
                    scores = sorted(((difflib.SequenceMatcher(None, t, rt).ratio(), rj)
                                     for rj, rt in ref_idx), reverse=True)[:2]
                    if not scores or scores[0][0] < 0.62:
                        continue
                    if len(scores) > 1 and scores[0][0] - scores[1][0] < 0.06:
                        continue
                    rj = scores[0][1]
                    anchors.append((loc[lj]['s'], ref_list[rj][1]['s'],
                                    round(ref_list[rj][1]['s'] - loc[lj]['s'], 3), t))
            if len(anchors) < 3:
                raise SystemExit(f'{sp} 段{si} 锚点不足，请检查转写或手填')

            anchors.sort(key=lambda x: x[0])
            regions = track_regions(anchors, args.shift_tol)
            file_end = max(c['e'] for c in loc) + 3.0
            for ri, region in enumerate(regions, 1):
                ds = [x[2] for x in region]
                med = statistics.median(ds)
                inliers = [d for d in ds if abs(d - med) <= 5.0] or ds
                delta = round(statistics.median(inliers), 3)
                # 用相邻锚点的中点作为区段边界，保证本地时间轴无空隙
                if ri == 1:
                    local_start = 0.0
                else:
                    local_start = (regions[ri - 2][-1][0] + region[0][0]) / 2
                if ri == len(regions):
                    local_end = file_end
                else:
                    local_end = (region[-1][0] + regions[ri][0][0]) / 2
                info = {
                    'file': str(Path(entry['file']).resolve()),
                    'delta': delta, 'method': 'text-multi',
                    'confidence': round(len(inliers) / max(1, len(region)), 3),
                    'matched': len(inliers),
                    'local_start': round(local_start, 3),
                    'local_end': round(local_end, 3),
                    'ref_start': round(local_start + delta, 3),
                    'ref_end': round(local_end + delta, 3),
                }
                if entry.get('part'):
                    info['part'] = str(entry['part'])
                segments.append({'speaker': sp, 'segment': si, 'region': ri, **info})
                # parts 只保留每个文件的第一段，兼容旧工作台
                parts.setdefault(sp, {}).setdefault(str(entry.get('part') or si), info)
                print(f'{sp} file{si} region{ri}: Δ={delta:+.3f}s anchors={len(inliers)} '
                      f'local={local_start:.1f}-{local_end:.1f} conf={info["confidence"]}')

    out = {
        'tracks': [
            {'speaker': sp,
             'file': parts[sp][next(iter(parts[sp]))]['file'],
             'delta': round(statistics.median([s['delta'] for s in segments if s['speaker'] == sp]), 3),
             'method': 'text-multi'}
            for sp in parts
        ],
        'parts': parts,
        'segments': segments,
    }
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'wrote {args.output} ({len(segments)} regions)')


if __name__ == '__main__':
    main()
