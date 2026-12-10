#!/usr/bin/env python3
"""用多轨 block 数据和初始 state 生成工作台 HTML。"""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', required=True)
    p.add_argument('--state', required=True)
    p.add_argument('--template', default=str(Path(__file__).resolve().parents[1] / 'assets' / 'template-blockmix.html'))
    p.add_argument('-o', '--output', required=True)
    args = p.parse_args()

    tpl = Path(args.template).read_text(encoding='utf-8')
    data = json.loads(Path(args.data).read_text(encoding='utf-8'))
    state = json.loads(Path(args.state).read_text(encoding='utf-8'))
    name = data.get('meta', {}).get('podcast_name', '播客')
    out = (tpl.replace('__PODCAST__', name)
              .replace('__DATA__', json.dumps(data, ensure_ascii=False))
              .replace('__INITIAL_STATE__', json.dumps(state, ensure_ascii=False))
              .replace('__LSKEY__', 'blockmix-' + name))
    Path(args.output).write_text(out, encoding='utf-8')
    print('Generated:', args.output)


if __name__ == '__main__':
    main()
