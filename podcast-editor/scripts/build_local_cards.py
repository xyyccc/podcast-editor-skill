#!/usr/bin/env python3
"""构建"本地逐句"工作台数据：卡片来自个人本地录音，但粒度是段落块。

- 每个本地 SRT 先按停顿切成块（与会议工作台相同粒度）
- 卡片展开后是块内逐句，可勾选删除
- 已有草稿 EDL 的每段 ref_in 通过 alignment delta 映射回本地块
- 左侧按本地句子对应的会议参考时间混排

Usage:
  python build_local_cards.py --locals-config local_recordings.json \
    --edl edl.json --alignment alignment_parts.json --state draft.json \
    --review review_local.json --output-dir . --podcast-name "野话本地逐句"
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_srt import parse_srt
from build_blocks import auto_split


def norm_text(t):
    return re.sub(r'[\s,，。！？!?、；;：:…\-—~～"“”\'‘’()（）\[\]]', '', str(t).lower())


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--locals-config', required=True)
    p.add_argument('--edl', required=True)
    p.add_argument('--reference-blocks', default=None,
                   help='旧稿 blocks.json，用于取回 EDL 段对应的完整逐句文本')
    p.add_argument('--alignment', required=True)
    p.add_argument('--state', required=True)
    p.add_argument('--output-dir', default='.')
    p.add_argument('--podcast-name', default='播客本地逐句')
    p.add_argument('--target-duration', default='20-35分钟')
    p.add_argument('--review', default=None,
                   help='基于本地卡片做出的 review.json；支持 keep/delete 全局句序或 keep_blocks/delete_blocks')
    p.add_argument('--gap', type=float, default=1.2)
    p.add_argument('--max-dur', type=float, default=300.0)
    p.add_argument('--ignore-ref-before', type=float, default=0.0,
                   help='忽略会议参考时间前 N 秒的转写（默认不跳过，避免误删正式开场）')
    p.add_argument('--min-text-score', type=float, default=0.0,
                   help='文本相似度阈值；默认不做文本过滤，只用于候选排序')
    args = p.parse_args()

    out = Path(args.output_dir).resolve()
    cfg = json.loads(Path(args.locals_config).read_text(encoding='utf-8'))
    alignment = json.loads(Path(args.alignment).read_text(encoding='utf-8'))
    edl = json.loads(Path(args.edl).read_text(encoding='utf-8'))['segments']
    draft = json.loads(Path(args.state).read_text(encoding='utf-8'))
    ref_cues = []
    if args.reference_blocks and Path(args.reference_blocks).exists():
        ref_blocks = json.loads(Path(args.reference_blocks).read_text(encoding='utf-8')).get('blocks', [])
        for b in ref_blocks:
            for c in b.get('cues', []):
                ref_cues.append(c)
        ref_cues.sort(key=lambda c: c['s'])

    base = Path(args.locals_config).resolve().parent
    entries = []
    for sp, items in cfg.items():
        for item in items:
            entries.append((sp, item['srt'], item['file']))

    def ref_time_for(file_abs, local_t):
        cands = [s for s in alignment.get('segments', [])
                 if str(Path(s['file']).resolve()) == file_abs]
        if not cands:
            return None
        covered = [s for s in cands
                   if s.get('local_start', -1e12) <= local_t <= s.get('local_end', 1e12)]
        if covered:
            s = max(covered, key=lambda x: x.get('confidence', 0))
            return round(local_t + s.get('delta', 0), 3)
        def dist(s):
            return min(abs(local_t - s['local_start']), abs(local_t - s['local_end']))
        s = min(cands, key=dist)
        return round(local_t + s.get('delta', 0), 3)

    blocks, audio, parts, themes = [], {}, {}, {}
    blocks_by_file = {}
    for part, (sp, srt_rel, audio_rel) in enumerate(entries, 1):
        srt_path = Path(srt_rel)
        if not srt_path.is_absolute():
            srt_path = (base / srt_rel).resolve()
        audio_path = Path(audio_rel)
        if not audio_path.is_absolute():
            audio_path = (base / audio_rel).resolve()
        cues = parse_srt(str(srt_path))
        meta_path = Path(str(srt_path.with_suffix('')) + '_meta.json')
        sources = []
        if meta_path.exists():
            sources = json.loads(meta_path.read_text(encoding='utf-8')).get('sources', [])
        if len(sources) != len(cues):
            sources = list(range(len(cues)))
        audio[str(part)] = audio_rel
        parts[str(part)] = {'start': 0, 'end': round(max(c['e'] for c in cues), 3), 'file': audio_rel}
        themes[sp] = sp

        norm_cues = [{'s': round(c['s'], 3), 'e': round(c['e'], 3),
                      'sp': f'[{sp}]', 't': c['t'], '_src': sources[i]}
                     for i, c in enumerate(cues)]
        local_blocks = auto_split(norm_cues, {1: {'end': max(c['e'] for c in cues)}},
                                  args.gap, args.max_dur, speaker_change_split=False)
        # 同一个原始转写句被静音切成多段时，重新并回同一张块卡，避免前后不完整
        merged_blocks = []
        for b in local_blocks:
            if merged_blocks and merged_blocks[-1]['cues'][-1].get('_src') == b['cues'][0].get('_src'):
                prev = merged_blocks[-1]
                prev['cues'] += b['cues']
                prev['end'] = b['end']
                prev['dur'] = round(prev['end'] - prev['start'], 2)
            else:
                merged_blocks.append(b)
        local_blocks = merged_blocks
        file_key = str(audio_path)
        blocks_by_file[file_key] = []
        for bi, b in enumerate(local_blocks, 1):
            key = f'L{part:02d}-{bi:03d}'
            ref_t = ref_time_for(file_key, b['start'])
            nb = {
                'key': key,
                'ref_start': ref_t if ref_t is not None else 1e9 + part * 1e6 + b['start'],
                'part': part, 'theme': sp, 'star': 1 if b.get('star', 1) else 0,
                'start': b['start'], 'end': b['end'], 'dur': b['dur'],
                'title': b['title'], 'note': b.get('note', ''), 'skip': [],
                'cues': b['cues']
            }
            blocks.append(nb)
            blocks_by_file[file_key].append((b['start'], b['end'], key))

    # 本地审稿标注：下一次审稿稿直接基于本地卡片产出，这里把 1/0 回写到卡片
    if args.review:
        rev = json.loads(Path(args.review).read_text(encoding='utf-8'))
        keep_blocks = set(rev.get('keep_blocks', []))
        delete_blocks = set(rev.get('delete_blocks', []))
        ann = rev.get('annotations', {})
        for b in blocks:
            v = ann.get(b['key'])
            if b['key'] in keep_blocks or v == 1:
                b['must_keep'] = 1
            if b['key'] in delete_blocks or v == 0:
                b['must_delete'] = 1

    blocks_by_key = {b['key']: b for b in blocks}

    def segment_text(seg):
        a, b = seg['in'], seg['out']
        parts = [c['t'] for c in ref_cues if c['e'] > a and c['s'] < b]
        return ' '.join(parts) if parts else seg.get('title', '')

    def card_for_text(ref_t, title):
        """不依赖会议 ASR 的说话人；在所有本地文件的同时间段里按文本相似度选块。"""
        q = norm_text(title)

        def collect(pad_ref, pad_local):
            out = []
            for r in alignment.get('segments', []):
                if not (r['ref_start'] - pad_ref <= ref_t <= r['ref_end'] + pad_ref):
                    continue
                file_key = str(Path(r['file']).resolve())
                local_t = ref_t - r.get('delta', 0)
                for s, e, key in blocks_by_file.get(file_key, []):
                    if not (s - pad_local <= local_t <= e + pad_local):
                        continue
                    btxt = norm_text(' '.join(c['t'] for c in blocks_by_key[key]['cues']))
                    score = 0.0
                    if q and btxt:
                        score = difflib.SequenceMatcher(None, q[:120], btxt[:240]).ratio()
                        if q[:8] in btxt or btxt[:8] in q:
                            score += 0.35
                    out.append((score, -abs(local_t - s), key))
            return out

        cands = collect(0, 0.6)
        if not cands:
            cands = collect(3, 3)
        if not cands:
            # 最后兜底：在所有本地文件里选最近的一块（60 秒内），避免整段丢失
            for r in alignment.get('segments', []):
                file_key = str(Path(r['file']).resolve())
                local_t = ref_t - r.get('delta', 0)
                for s, e, key in blocks_by_file.get(file_key, []):
                    dist = max(s - local_t, local_t - e, 0)
                    if dist > 60:
                        continue
                    btxt = norm_text(' '.join(c['t'] for c in blocks_by_key[key]['cues']))
                    score = 0.0
                    if q and btxt:
                        score = difflib.SequenceMatcher(None, q[:120], btxt[:240]).ratio()
                    cands.append((score - dist * 0.01, -dist, key))
        if not cands:
            return None, 0.0
        cands.sort(reverse=True)
        return cands[0][2], cands[0][0]

    acts_in = draft.get('free', {}).get('acts', [])
    act_counts = [0] * max(1, len(acts_in))
    act_i, seen_blocks, last_key = 0, 0, None
    order, act_of_key, mapping_report = [], {}, []
    for seg in edl:
        if seg['in'] < args.ignore_ref_before:
            continue
        k = seg.get('key')
        if k != last_key:
            while act_i < len(acts_in) and seen_blocks >= sum(a['n'] for a in acts_in[:act_i + 1]):
                act_i += 1
            seen_blocks += 1
            last_key = k
        qtext = segment_text(seg)
        ck, score = card_for_text(seg['in'], qtext)
        qlen = len(norm_text(qtext))
        if qlen >= 8 and score < args.min_text_score:
            continue
        status = 'matched'
        if not ck:
            status = 'no-candidate'
        elif ck in act_of_key:
            status = 'merged-duplicate'
        else:
            order.append(ck)
            act_of_key[ck] = act_i
        mapping_report.append({'edl_index': len(mapping_report) + 1, 'ref_in': seg['in'],
                               'status': status, 'card': ck, 'score': round(score, 3),
                               'title': seg.get('title', '')})
    (out / 'mapping_report.json').write_text(json.dumps(mapping_report, ensure_ascii=False, indent=2), encoding='utf-8')
    act_counts = [0] * max(1, len(acts_in))
    for ai in act_of_key.values():
        if ai < len(act_counts):
            act_counts[ai] += 1
    acts = [{'name': a['name'], 'n': act_counts[i]} for i, a in enumerate(acts_in)]
    if not acts:
        acts = [{'name': '本地音轨草稿', 'n': len(order)}]

    state = {'view': 'free', 'free': {'order': order, 'cut': {}, 'acts': acts},
             'off': {}, 'track': '__auto__', 'sel': None, 'deltas': {}}

    tracks, parts_map = [], {}
    for part, (sp, _, audio_rel) in enumerate(entries, 1):
        parts_map.setdefault(sp, {})
        if sp not in [t['speaker'] for t in tracks]:
            tracks.append({'speaker': sp, 'file': audio_rel, 'delta': 0, 'method': 'local-native'})
        parts_map[sp][str(part)] = {'file': audio_rel, 'delta': 0, 'method': 'local-native'}
    align_out = {'tracks': tracks, 'parts': parts_map, 'segments': []}

    config = {'podcast_name': args.podcast_name, 'target_duration': args.target_duration,
              'audience': '直接基于个人本地音轨逐句编辑', 'avoid_topics': [],
              'presets': [], 'left_sort': 'speech_time'}

    (out / 'blocks_local_cards.json').write_text(
        json.dumps({'blocks': blocks, 'themes': themes, 'audio': audio, 'parts': parts}, ensure_ascii=False),
        encoding='utf-8')
    (out / 'draft_local_cards.json').write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
    (out / 'alignment_local_cards.json').write_text(json.dumps(align_out, ensure_ascii=False), encoding='utf-8')
    (out / 'config_local_cards.json').write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
    cues_n = sum(len(b['cues']) for b in blocks)
    print(f'blocks={len(blocks)} cues={cues_n} mapped_order={len(order)} acts={[a["n"] for a in acts]}')


if __name__ == '__main__':
    main()
