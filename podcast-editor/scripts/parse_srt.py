#!/usr/bin/env python3
"""
Parse SRT/ASS subtitle files exported from Tongyi Tingwu (通义听悟) into structured cue data.
Supports common speaker formats: [Speaker], Speaker：, Speaker:, etc.

Usage:
  python parse_srt.py podcast.srt --output cues.json

Output (cues.json):
  {
    "cues": [
      {"s": 1.24, "e": 3.229, "sp": "陈言", "t": "要准备点什么主题吗"}
    ],
    "parts": {1: {"start": 1.24, "end": 3600, "file": "POD00001.mp3"}}
  }
"""
import argparse, json, re, sys, os

def parse_time(t):
    """Parse SRT time like 00:01:24,500 or 00:01:24.500 to seconds."""
    t = t.replace('.', ',')
    m = re.match(r'(\d+):(\d+):(\d+),(\d+)', t)
    if not m: return 0
    h, m, s, ms = map(int, m.groups())
    return h * 3600 + m * 60 + s + ms / 1000

SPEAKER_PATTERNS = [
    r'^(\S+)[\s：:]+',           # 陈言：xxx
    r'^\[(\S+)\]',                # [陈言] xxx
    r'^(\S+?)\s*[\s：:]+',        # 陈言 xxx
]

def extract_speaker(text):
    for p in SPEAKER_PATTERNS:
        m = re.match(p, text)
        if m:
            sp = m.group(1).strip()
            rest = text[m.end():].strip()
            return sp, rest
    return '·', text

def parse_srt(path):
    with open(path, 'r', encoding='utf-8-sig') as f:
        content = f.read()
    cues = []
    # SRT blocks: number, time line, text lines, blank
    blocks = re.split(r'\n\s*\n', content.strip())
    for block in blocks:
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 3:
            continue
        # time line: 00:00:01,240 --> 00:00:03,229
        time_line = None
        for line in lines[1:]:
            if '-->' in line:
                time_line = line
                break
        if not time_line:
            continue
        times = time_line.split('-->')
        if len(times) != 2:
            continue
        start = parse_time(times[0].strip())
        end = parse_time(times[1].strip())
        # text starts after time line
        text_lines = []
        found_time = False
        for line in lines:
            if '-->' in line:
                found_time = True
                continue
            if found_time:
                text_lines.append(line)
        text = ' '.join(text_lines).strip()
        if not text:
            continue
        sp, t = extract_speaker(text)
        cues.append({"s": round(start, 3), "e": round(end, 3), "sp": sp, "t": t})
    return cues

def detect_parts(cues):
    """Detect audio parts based on large time gaps (> 5 min) or explicit part markers."""
    parts = {}
    current_part = 1
    last_end = 0
    # 第一段音频文件本身从 0 开始；后续段用绝对起点，播放时减去可得到段内时间
    part_start = 0
    for i, c in enumerate(cues):
        if c["s"] - last_end > 300 and last_end > 0:
            # New part detected
            parts[current_part] = {"start": part_start, "end": last_end, "file": f"POD{current_part:05d}.mp3"}
            current_part += 1
            part_start = c["s"]
        last_end = c["e"]
    if cues:
        parts[current_part] = {"start": part_start, "end": cues[-1]["e"], "file": f"POD{current_part:05d}.mp3"}
    return parts

def main():
    parser = argparse.ArgumentParser(description='Parse SRT from Tongyi Tingwu into cue JSON')
    parser.add_argument('srt', help='SRT file path')
    parser.add_argument('--output', '-o', default='cues.json', help='Output JSON path')
    parser.add_argument('--part1-file', default=None, help='Audio file for part 1 (e.g. POD00001.mp3)')
    parser.add_argument('--part2-file', default=None, help='Audio file for part 2 (e.g. POD00002.mp3)')
    args = parser.parse_args()

    if not os.path.exists(args.srt):
        print(f"Error: File not found: {args.srt}", file=sys.stderr)
        sys.exit(1)

    cues = parse_srt(args.srt)
    parts = detect_parts(cues)

    # Override audio filenames if provided
    if args.part1_file and 1 in parts:
        parts[1]["file"] = args.part1_file
    if args.part2_file and 2 in parts:
        parts[2]["file"] = args.part2_file

    result = {"cues": cues, "parts": parts, "total_cues": len(cues), "total_duration": round(cues[-1]["e"], 3) if cues else 0}

    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"Parsed {len(cues)} cues, {len(parts)} part(s) → {args.output}")
    for p, info in parts.items():
        print(f"  Part {p}: {info['start']:.1f}s - {info['end']:.1f}s ({info['file']})")

if __name__ == '__main__':
    main()
