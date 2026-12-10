#!/usr/bin/env python3
"""
Inject blocks data into HTML templates to generate the final podcast editor files.

Usage:
  python build_html.py blocks.json --config config.json --output-dir ./

Requires templates in the skill assets directory, or specify via --template-dir.
"""
import argparse, json, os, sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TEMPLATE_DIR = os.path.join(SKILL_DIR, 'assets')

def load_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def inject_data(template_path, data, output_path):
    with open(template_path, 'r', encoding='utf-8') as f:
        template = f.read()
    data_json = json.dumps(data, ensure_ascii=False)
    html = template.replace('const D = __DATA__;', f'const D = {data_json};')
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    return output_path

def build(blocks_path, config_path, output_dir, template_dir, alignment_path=None, state_path=None):
    blocks = load_json(blocks_path)
    config = load_json(config_path) if config_path and os.path.exists(config_path) else {}
    alignment = load_json(alignment_path) if alignment_path and os.path.exists(alignment_path) else {}
    initial_state = load_json(state_path) if state_path and os.path.exists(state_path) else None

    tracks = {}
    for t in alignment.get('tracks', []):
        if not t.get('file'):
            continue
        tracks[t['speaker']] = {
            'file': t['file'],
            'delta': t.get('delta', 0),
            'method': t.get('method', 'manual'),
            'confidence': t.get('confidence'),
            'parts': {}
        }
    # 按段（P1/P2）独立的声轨与偏移，优先于全局值
    for speaker, pmap in (alignment.get('parts') or {}).items():
        if not pmap:
            continue
        entry = tracks.setdefault(speaker, {'file': None, 'delta': 0, 'method': 'auto', 'confidence': None, 'parts': {}})
        entry.setdefault('parts', {})
        for part, info in pmap.items():
            if not info.get('file'):
                continue
            entry['parts'][str(part)] = {
                'file': info['file'],
                'delta': info.get('delta', 0),
                'method': info.get('method', 'auto'),
                'confidence': info.get('confidence')
            }
            if not entry.get('file'):
                entry['file'] = info['file']
                entry['delta'] = info.get('delta', 0)

    # Merge config into data structure expected by templates
    data = {
        "blocks": blocks.get("blocks", []),
        "themes": blocks.get("themes", {}),
        "audio": blocks.get("audio", {}),
        "parts": blocks.get("parts", {}),
        "tracks": tracks,
        "alignment": alignment,
        "initialState": initial_state,
        "presets": config.get("presets", blocks.get("presets", [])),
        "meta": {
            "podcast_name": config.get("podcast_name", "播客重组台"),
            "target_duration": config.get("target_duration", "60-90分钟"),
            "audience": config.get("audience", ""),
            "avoid_topics": config.get("avoid_topics", []),
            "left_sort": config.get("left_sort", "")
        }
    }

    os.makedirs(output_dir, exist_ok=True)

    recom_template = os.path.join(template_dir, 'template-recom.html')
    analysis_template = os.path.join(template_dir, 'template-analysis.html')

    if not os.path.exists(recom_template):
        print(f"Error: Template not found: {recom_template}", file=sys.stderr)
        sys.exit(1)
    if not os.path.exists(analysis_template):
        print(f"Error: Template not found: {analysis_template}", file=sys.stderr)
        sys.exit(1)

    # Generate filenames from podcast name
    name = config.get("podcast_name", "播客")
    base_name = name.replace(' ', '-').replace('·', '-')

    recom_path = os.path.join(output_dir, f'{base_name}-重组台.html')
    analysis_path = os.path.join(output_dir, f'{base_name}-录制分析.html')

    inject_data(recom_template, data, recom_path)
    inject_data(analysis_template, data, analysis_path)

    print(f"Generated:")
    print(f"  {recom_path}")
    print(f"  {analysis_path}")
    print(f"  Blocks: {len(data['blocks'])}, Themes: {len(data['themes'])}, Presets: {len(data['presets'])}")

    return recom_path, analysis_path

def main():
    parser = argparse.ArgumentParser(description='Build podcast editor HTML from data + config')
    parser.add_argument('blocks', help='blocks.json path')
    parser.add_argument('--config', '-c', default='config.json', help='config.json path')
    parser.add_argument('--output-dir', '-o', default='.', help='Output directory')
    parser.add_argument('--template-dir', '-t', default=DEFAULT_TEMPLATE_DIR, help='Template directory')
    parser.add_argument('--alignment', '-a', default=None, help='alignment.json（本地声轨偏移校准）')
    parser.add_argument('--state', help='内嵌工作台草稿 JSON（分享包用）')
    args = parser.parse_args()

    if not os.path.exists(args.blocks):
        print(f"Error: blocks.json not found: {args.blocks}", file=sys.stderr)
        sys.exit(1)

    build(args.blocks, args.config, args.output_dir, args.template_dir, args.alignment, args.state)

if __name__ == '__main__':
    main()
