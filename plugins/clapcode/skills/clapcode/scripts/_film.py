"""Shared helpers: the film time map written by splice.py, and labelled input specs.

A time map says where each rendered segment sits in the finished film:
    {"duration": 75.0, "fps": 25,
     "segments": [{"label": "main", "file": "a.mp4", "from": 0, "to": 39.4, "at": 0},
                  {"label": "soc",  "file": "b.mp4", "from": 0, "to": 16.28, "at": 39.0}, ...]}
A cue at page time t from page "main" lands at  at + (t - page_from)  in the film, where
page_from = from + page_offset (page_offset is set with  label@39.8=part.mp4  when that file was
rendered with render.py --start 39.8, so its second 0 is page time 39.8).
"""
import json
import sys
from pathlib import Path


def split_label(spec):
    """'main=cues.json' -> ('main', 'cues.json'); 'cues.json' -> (None, 'cues.json')."""
    if '=' in spec and not Path(spec).exists():
        label, rest = spec.split('=', 1)
        return label.strip() or None, rest
    return None, spec


def load_map(path):
    if not path:
        return None
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if 'segments' not in data:
        raise SystemExit('Not a time map (no "segments"): ' + str(path))
    return data


class Mapper:
    """Maps page times to film times. Without a map, times pass through (plus an offset)."""

    def __init__(self, film_map=None, offset=0.0):
        self.map, self.offset, self.dropped = film_map, offset, 0

    def __call__(self, t, label=None):
        if t is None:
            return None
        if not self.map or label is None:
            return t + self.offset
        segs = [s for s in self.map['segments'] if s['label'] == label]
        if not segs:
            raise SystemExit('Label %r is not in the time map (labels: %s)' % (
                label, ', '.join(sorted({s['label'] for s in self.map['segments']}))))
        for s in segs:
            a = s['from'] + s.get('page_offset', 0.0)
            b = s['to'] + s.get('page_offset', 0.0)
            if a - 1e-6 <= t <= b + 1e-6:
                return s['at'] + (t - a) + self.offset
        self.dropped += 1          # the cue falls in a part of the page that was cut
        return None

    def report(self):
        if self.dropped:
            print('note: %d cue(s) fall in cut parts of their page and were left out' % self.dropped, file=sys.stderr)
