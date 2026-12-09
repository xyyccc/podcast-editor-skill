#!/usr/bin/env python3
"""
Aggregate cues into blocks using rules or a provided theme mapping.

Usage:
  # Auto-split by gap + speaker change
  python build_blocks.py cues.json --output blocks.json

  # With theme mapping from LLM
  python build_blocks.py cues.json --themes themes.json --output blocks.json

Output (blocks.json):
  {"blocks": [...], "themes": {...}, "audio": {1: "POD00001.mp3", 2: "POD00002.mp3"}}
"""
import argparse, json, os, sys, re

def load_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def auto_split(cues, parts, gap_threshold=3.0, max_block_dur=300, speaker_change_split=True):
    """Split cues into blocks by gap, speaker change, and max duration."""
    parts = {int(k): v for k, v in parts.items()}
    blocks = []
    current = []
    last_end = 0
    last_sp = None
    current_part = 1
    part_end = parts.get(str(current_part), parts.get(current_part, {})).get('end', float('inf'))

    def flush_block():
        if not current:
            return None
        start = current[0]['s']
        end = current[-1]['e']
        dur = round(end - start, 2)
        # Determine dominant speaker
        sp_counts = {}
        for c in current:
            sp_counts[c['sp']] = sp_counts.get(c['sp'], 0) + (c['e'] - c['s'])
        dominant_sp = max(sp_counts, key=sp_counts.get) if sp_counts else '·'
        # Auto-title from first non-empty cue
        title = current[0]['t'][:40] if current[0]['t'] else '（未命名）'
        if len(title) >= 40:
            title += '...'
        # Detect kind by keywords
        full_text = ' '.join(c['t'] for c in current).lower()
        kind = 'ok'
        if any(k in full_text for k in ['准备', '测试', '试音', '调试', '开始录音', '闲聊']):
            kind = 'invalid'
        elif any(k in full_text for k in ['提问', '问题', '场外', 'q&a']):
            kind = 'excluded'
        return {
            "part": current_part,
            "start": round(start, 3),
            "end": round(end, 3),
            "dur": dur,
            "kind": kind,
            "title": title,
            "theme": "auto",  # Will be overridden by theme mapping
            "star": 1 if kind == 'ok' else 0,
            "note": "",
            "cues": current
        }

    for cue in cues:
        # Check part boundary
        if cue['s'] > part_end and current_part < max(parts.keys() if isinstance(parts, dict) else [1]):
            current_part += 1
            part_end = parts.get(str(current_part), parts.get(current_part, {})).get('end', float('inf'))

        gap = cue['s'] - last_end if last_end > 0 else 0
        sp_changed = speaker_change_split and last_sp is not None and cue['sp'] != last_sp
        would_exceed = current and (cue['e'] - current[0]['s']) > max_block_dur

        if current and (gap > gap_threshold or sp_changed or would_exceed):
            block = flush_block()
            if block:
                blocks.append(block)
            current = []

        current.append(cue)
        last_end = cue['e']
        last_sp = cue['sp']

    block = flush_block()
    if block:
        blocks.append(block)

    # Assign keys
    for i, b in enumerate(blocks):
        b['key'] = str(i)

    return blocks

def apply_themes(blocks, theme_mapping):
    """Apply theme mapping to blocks based on keywords."""
    if not theme_mapping:
        return blocks

    keywords = theme_mapping.get('keywords', {})
    default_theme = theme_mapping.get('default', 'general')

    for b in blocks:
        full_text = b['title'] + ' ' + ' '.join(c['t'] for c in b['cues'])
        full_text = full_text.lower()
        matched = False
        for theme, words in keywords.items():
            if any(w in full_text for w in words):
                b['theme'] = theme
                matched = True
                break
        if not matched:
            b['theme'] = default_theme

    return blocks

def build_star_ratings(blocks, highlight_keywords=None):
    """Auto-assign star ratings based on content quality signals."""
    if not highlight_keywords:
        highlight_keywords = ['核心', '关键', '重要', '观点', '结论', '总结']

    for b in blocks:
        if b['kind'] != 'ok':
            continue
        full_text = ' '.join(c['t'] for c in b['cues'])
        score = 1
        # Length bonus
        if b['dur'] > 60:
            score += 1
        if b['dur'] > 180:
            score += 1
        # Keyword bonus
        if any(k in full_text for k in highlight_keywords):
            score += 1
        b['star'] = min(3, score)

    return blocks

def main():
    parser = argparse.ArgumentParser(description='Build blocks from cues')
    parser.add_argument('cues', help='cues.json path')
    parser.add_argument('--themes', '-t', help='themes.json path (optional)')
    parser.add_argument('--output', '-o', default='blocks.json', help='Output path')
    parser.add_argument('--gap', type=float, default=3.0, help='Gap threshold in seconds')
    parser.add_argument('--max-dur', type=float, default=300, help='Max block duration')
    parser.add_argument('--part1-file', default='POD00001.mp3', help='Audio file part 1')
    parser.add_argument('--part2-file', default=None, help='Audio file part 2')
    parser.add_argument('--review', default=None, help='review.json：嘉宾标注的必留/必删句')
    args = parser.parse_args()

    if not os.path.exists(args.cues):
        print(f"Error: cues.json not found: {args.cues}", file=sys.stderr)
        sys.exit(1)

    data = load_json(args.cues)
    cues = data.get('cues', [])
    for i, c in enumerate(cues, 1):
        c['idx'] = i
    parts = data.get('parts', {1: {"start": 0, "end": cues[-1]['e'] if cues else 0, "file": args.part1_file}})

    print(f"Loaded {len(cues)} cues, {len(parts)} part(s)")

    blocks = auto_split(cues, parts, args.gap, args.max_dur)
    print(f"Auto-split into {len(blocks)} blocks")

    # Apply theme mapping if provided
    if args.themes and os.path.exists(args.themes):
        theme_mapping = load_json(args.themes)
        blocks = apply_themes(blocks, theme_mapping)
        print(f"Applied themes: {list(theme_mapping.get('keywords', {}).keys())}")
    else:
        # Default simple themes
        themes = {"auto": "自动分块", "general": "一般话题"}
        for b in blocks:
            if b['theme'] == 'auto':
                b['theme'] = 'general'
        theme_mapping = {"keywords": {}, "default": "general"}

    blocks = build_star_ratings(blocks)

    # 嘉宾审稿标注：按 cue 序号把必留/必删写进 blocks.json
    if args.review and os.path.exists(args.review):
        review = load_json(args.review)
        by_cue = review.get('by_cue', {})
        for b in blocks:
            n_keep = n_delete = 0
            for c in b['cues']:
                mark = by_cue.get(str(c.get('idx')))
                c['review'] = mark
                if mark == 'keep':
                    n_keep += 1
                elif mark == 'delete':
                    n_delete += 1
            b['must_keep'] = n_keep
            b['must_delete'] = n_delete
        print(f"Applied review: {len(review.get('keep', []))} keep, {len(review.get('delete', []))} delete")

    # Build theme dictionary from blocks
    theme_dict = {}
    for b in blocks:
        t = b['theme']
        if t not in theme_dict:
            theme_dict[t] = t

    # Override audio filenames
    audio = {}
    for p, info in parts.items():
        p_key = int(p) if isinstance(p, str) and p.isdigit() else p
        audio[p_key] = info.get('file', f'POD{p_key:05d}.mp3')
    if args.part2_file and 2 in audio:
        audio[2] = args.part2_file

    parts_out = {}
    for p, info in parts.items():
        p_key = int(p) if isinstance(p, str) and p.isdigit() else p
        parts_out[str(p_key)] = {
            'start': info.get('start', 0),
            'end': info.get('end', 0),
            'file': info.get('file', f'POD{p_key:05d}.mp3')
        }
    result = {
        "blocks": blocks,
        "themes": theme_dict,
        "audio": audio,
        "parts": parts_out
    }

    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"Written {len(blocks)} blocks to {args.output}")
    kind_counts = {}
    for b in blocks:
        kind_counts[b['kind']] = kind_counts.get(b['kind'], 0) + 1
    print(f"  Kinds: {kind_counts}")

if __name__ == '__main__':
    main()
