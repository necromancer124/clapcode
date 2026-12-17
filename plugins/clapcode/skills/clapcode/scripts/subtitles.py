"""Write an .srt (and optionally a narration script) from subtitle lines exported by the page.

    python subtitles.py output/film.srt main=output/cues_main.json soc=output/cues_soc.json \
        --map output/film.map.json --names na=Narrator,ag=Agent --script output/narration.txt --script-who na

Inputs are  [label=]file.json[:key]  (key defaults to "lines"). A file may also be a bare list.
Accepted line shapes: [a, b, text]  |  [a, b, who, text, ...]  |  {"a", "b", "who", "text"}.
With --map, the label says which page the lines came from and times move to film time.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _film import Mapper, load_map, split_label  # noqa: E402


def read_lines(spec):
    label, rest = split_label(spec)
    key = 'lines'
    if ':' in rest and not Path(rest).exists():
        rest, key = rest.rsplit(':', 1)
    data = json.loads(Path(rest).read_text(encoding='utf-8-sig'))
    if isinstance(data, dict):
        if key not in data:
            raise SystemExit('%s has no "%s" key (keys: %s)' % (rest, key, ', '.join(data)))
        data = data[key]
    out = []
    for L in data:
        if isinstance(L, dict):
            out.append((float(L['a']), float(L['b']), L.get('who'), str(L['text'])))
        elif len(L) == 3:
            out.append((float(L[0]), float(L[1]), None, str(L[2])))
        else:
            out.append((float(L[0]), float(L[1]), L[2], str(L[3])))
    return label, out


def ts(t):
    ms = max(0, round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return '%02d:%02d:%02d,%03d' % (h, m, s, ms)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('output', help='Destination .srt')
    p.add_argument('inputs', nargs='+', help='[label=]file.json[:key]')
    p.add_argument('--map', help='Time map from splice.py')
    p.add_argument('--offset', type=float, default=0.0, help='Seconds added to every line')
    p.add_argument('--names', default='', help='Speaker prefixes, e.g. na=Narrator,cu=Customer (empty = no prefix)')
    p.add_argument('--default-who', help='Speaker code for lines that have none (e.g. na)')
    p.add_argument('--script', help='Also write a plain script: one "mm:ss  text" line per subtitle')
    p.add_argument('--script-who', help='Only these speakers in --script (comma-separated codes)')
    p.add_argument('--no-bom', action='store_true', help='Write UTF-8 without BOM (default has a BOM, which most players need for non-Latin text)')
    a = p.parse_args(argv)

    names = dict(x.split('=', 1) for x in a.names.split(',') if '=' in x)
    mapper = Mapper(load_map(a.map), a.offset)
    rows = []
    for spec in a.inputs:
        label, lines = read_lines(spec)
        for s, e, who, text in lines:
            who = who or a.default_who
            s2, e2 = mapper(s, label), mapper(e, label)
            if s2 is None:
                continue
            if e2 is None:
                e2 = s2 + (e - s)
            rows.append((s2, e2, who, text))
    mapper.report()
    rows.sort(key=lambda r: r[0])
    for i in range(len(rows) - 1):          # no overlaps: players stack overlapping cues
        if rows[i][1] > rows[i + 1][0]:
            rows[i] = (rows[i][0], rows[i + 1][0] - 0.02) + rows[i][2:]
    enc = 'utf-8' if a.no_bom else 'utf-8-sig'
    blocks = []
    for n, (s, e, who, text) in enumerate(rows, 1):
        prefix = (names[who] + ': ') if who in names else ''
        blocks.append('%d\n%s --> %s\n%s%s\n' % (n, ts(s), ts(e), prefix, text))
    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Path(a.output).write_text('\n'.join(blocks), encoding=enc)
    result = {'srt': a.output, 'lines': len(rows), 'first': ts(rows[0][0]) if rows else None, 'last': ts(rows[-1][1]) if rows else None}
    if a.script:
        keep = set(a.script_who.split(',')) if a.script_who else None
        script = ['%s  %s' % (ts(s)[3:8], text) for s, e, who, text in rows if keep is None or who in keep]
        Path(a.script).write_text('\n'.join(script) + '\n', encoding=enc)
        result.update(script=a.script, script_lines=len(script))
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
