#!/usr/bin/env python3
"""按说话人长句模板对齐单轨本地录音（适合每人一条录音、说话人互不重叠的场景）。

与 align_audio.py 的整轨互相关不同：本脚本从逐字稿里取该说话人的长句，
在混合参考音轨上截一小段作模板，再到本地单轨里找它的位置。多句取中位数，
对本地轨里的长静音不敏感。输出 alignment.json 带 parts（P1/P2 独立声轨与 Δ）。
"""
import argparse
import json
import statistics
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np

RATE = 2000
TEMPLATE_DUR = 18.0
LOCAL_SCAN = 1800.0


def decode(path, start, seconds, rate, ff):
    cmd = [ff, '-v', 'error', '-ss', f'{start:.3f}', '-t', f'{seconds:.3f}',
           '-i', str(path), '-vn', '-ac', '1', '-ar', str(rate),
           '-f', 'f32le', '-']
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError(f'ffmpeg decode failed: {r.stderr.decode("utf-8", "ignore")[:200]}')
    return np.frombuffer(r.stdout, dtype='<f4').astype(np.float64)


def match(tpl, loc):
    n = 1 << (len(tpl) + len(loc) - 1).bit_length()
    T = np.fft.rfft(tpl - tpl.mean(), n)
    L = np.fft.rfft(loc - loc.mean(), n)
    corr = np.fft.irfft(np.conj(T) * L, n)[:len(loc) - len(tpl) + 1]
    k = int(np.argmax(corr))
    conf = float(corr[k] / (np.mean(np.abs(corr)) + 1e-9))
    return k / RATE, conf


def parse_track(s):
    """格式：说话人:段号=文件路径，如 小薇:1=小薇P1.mp3"""
    head, path = s.split('=', 1)
    sp, part = head.rsplit(':', 1)
    return sp.strip(), str(int(part)), path.strip()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--cues', required=True, help='cues.json')
    p.add_argument('--reference', action='append', required=True,
                   help='参考混合轨，格式 段号=文件，如 1=POD00001.m4a')
    p.add_argument('--track', action='append', required=True, help=parse_track.__doc__)
    p.add_argument('--offset', action='append', default=[],
                   help='手填偏移，格式 说话人:段号=Δ，跳过自动对齐')
    p.add_argument('-o', '--output', default='alignment.json')
    args = p.parse_args()

    cues_path = Path(args.cues)
    data = json.loads(cues_path.read_text(encoding='utf-8'))
    parts = {str(k): v for k, v in (data.get('parts') or {}).items()}
    if not parts:
        raise SystemExit('cues.json 缺少 parts；请先运行 parse_srt.py')
    refs = {}
    for item in args.reference:
        k, v = item.split('=', 1)
        refs[str(int(k))] = v
    manual = {}
    for item in args.offset:
        head, val = item.split('=', 1)
        sp, part = head.rsplit(':', 1)
        manual[(sp.strip(), str(int(part)))] = float(val)

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tracks = {}
    part_map = {}
    for item in args.track:
        sp, part, path = parse_track(item)
        lo = float(parts[part].get('start', 0))
        if (sp, part) in manual:
            delta, conf, method = manual[(sp, part)], None, 'manual'
        else:
            candidates = [c for c in data['cues']
                          if lo <= c['s'] < lo + float(parts[part].get('end', 1e12))
                          and c['sp'].strip('[]') == sp and c['e'] - c['s'] >= 12]
            candidates.sort(key=lambda c: -(c['e'] - c['s']))
            deltas, confs = [], []
            for c in candidates[:5]:
                rel_start = c['s'] - lo + 1.0
                dur = min(TEMPLATE_DUR, c['e'] - c['s'] - 2.0)
                if dur < 8:
                    continue
                try:
                    tpl = decode(refs[part], rel_start, dur, RATE, ff)
                    loc = decode(path, 0, min(rel_start + 400, LOCAL_SCAN), RATE, ff)
                    local_start, conf = match(tpl, loc)
                    deltas.append(round(rel_start - local_start, 3))
                    confs.append(round(conf, 2))
                except Exception as e:
                    print(f'warn: {sp} P{part} 模板失败: {e}', flush=True)
            if not deltas:
                raise SystemExit(f'{sp} P{part} 没有可用模板，请用 --offset 手填')
            delta, conf, method = round(statistics.median(deltas), 3), round(statistics.median(confs), 2), 'auto-template'
            print(f'{sp} P{part}: Δ={delta:+.3f}s conf={conf} file={path}', flush=True)

        info = {'file': str(Path(path).resolve()), 'delta': delta,
                'method': method, 'confidence': conf}
        part_map.setdefault(sp, {})[part] = info
        if sp not in tracks:
            tracks[sp] = dict(info)
        else:
            # 全局值取各段中位数，供不支持分段的旧模板回落
            existing = [t['delta'] for t in part_map[sp].values()]
            tracks[sp]['delta'] = round(statistics.median(existing), 3)

    out = {'tracks': [
        {'speaker': sp, 'file': t['file'], 'delta': t['delta'],
         'method': t['method'], 'confidence': t.get('confidence')}
        for sp, t in tracks.items()
    ], 'parts': part_map}
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'wrote {args.output}')


if __name__ == '__main__':
    main()
