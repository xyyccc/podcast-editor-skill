#!/usr/bin/env python3
"""
把 AudioTranscribe 的逐字稿格式转成带说话人的 SRT。

输入每行格式：
  [0:0.040,0:0.390,0]  嗯。
  [1:5.200,1:9.400,1]  下一句。

输出 SRT：
  1
  00:00:00,040 --> 00:00:00,390
  [新元] 嗯。

Usage:
  python transcript_to_srt.py 逐字稿.md -o podcast.srt \
      --s0 新元 --s1 小薇
"""
import argparse
import re
import sys

LINE = re.compile(r'^\[(\d+):([\d.]+),(\d+):([\d.]+),(\d+)\]\s*(.*)$')


def to_sec(mm, ss):
    return int(mm) * 60 + float(ss)


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def convert(src, dst, s0, s1, extra, offset=0.0, ignore=None):
    names = {'0': s0, '1': s1}
    names.update(extra or {})
    n = 0
    with open(src, 'r', encoding='utf-8-sig') as f, \
         open(dst, 'w', encoding='utf-8') as o:
        for raw in f:
            m = LINE.match(raw.strip())
            if not m:
                continue
            a = to_sec(m.group(1), m.group(2)) + offset
            b = to_sec(m.group(3), m.group(4)) + offset
            sid, text = m.group(5), m.group(6).strip()
            if not text or (ignore and sid in ignore):
                continue
            n += 1
            sp = names.get(sid, f'说话人{sid}')
            o.write(f'{n}\n{srt_time(a)} --> {srt_time(b)}\n[{sp}] {text}\n\n')
    print(f'Converted {n} cues → {dst}')
    return n


def main():
    p = argparse.ArgumentParser(description='AudioTranscript bracket format → SRT')
    p.add_argument('src', help='逐字稿 .md/.txt')
    p.add_argument('-o', '--output', default='podcast.srt')
    p.add_argument('--s0', default='说话人0', help='说话人 0 的名字')
    p.add_argument('--s1', default='说话人1', help='说话人 1 的名字')
    p.add_argument('--map', default='', help='额外映射，如 "2=场外,3=主持人"')
    p.add_argument('--offset', type=float, default=0.0, help='整体时间偏移秒数，用于拼接多段录音')
    p.add_argument('--ignore', default='', help='忽略的说话人编号，如 "3"')
    args = p.parse_args()
    extra = {}
    for pair in filter(None, args.map.split(',')):
        if '=' in pair:
            k, v = pair.split('=', 1)
            extra[k.strip()] = v.strip()
    ignore = {x.strip() for x in args.ignore.split(',') if x.strip()}
    convert(args.src, args.output, args.s0, args.s1, extra, args.offset, ignore)


if __name__ == '__main__':
    main()
