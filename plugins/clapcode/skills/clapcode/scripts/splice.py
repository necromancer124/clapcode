"""Join rendered segments into one film with crossfades, add a soundtrack, write a time map.

Instead of re-rendering a whole video after a change, render only the part that changed and splice:

    python splice.py output/film.mp4 main=output/v1.mp4:0-39.4 soc=output/soc.mp4 main=output/v1.mp4:39.8- \
        --xfade 0.4,0.48 --audio output/mix.wav

Each segment is  [label[@page_start]=]file.mp4[:from-to]  (seconds in that file; an open end means "to the end").
Give @page_start when the file was rendered with --start, e.g.  main@39.8=output/end.mp4 , so cues from
that page still land in the right place.
--xfade is one value for every join or one per join. Offsets are computed for you.
Writes output/film.map.json (see _film.py) so sound.py and subtitles.py can move page cues to film time.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _film import split_label  # noqa: E402


def ffprobe_json(path, entries):
    exe = shutil.which('ffprobe') or 'ffprobe'
    out = subprocess.run([exe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', entries, '-of', 'json', str(path)],
                         capture_output=True, text=True)
    if out.returncode:
        raise SystemExit('ffprobe failed on %s: %s' % (path, out.stderr.strip()))
    return json.loads(out.stdout)


def parse_segment(spec):
    label, rest = split_label(spec)
    rng = None
    if ':' in rest and not Path(rest).exists():
        head, tail = rest.rsplit(':', 1)
        if '-' in tail:
            rest, rng = head, tail
    path = Path(rest)
    if not path.is_file():
        raise SystemExit('Segment file not found: ' + rest)
    dur = float(ffprobe_json(path, 'format=duration')['format']['duration'])
    a, b = 0.0, dur
    if rng:
        lo, hi = rng.split('-', 1)
        a = float(lo) if lo.strip() else 0.0
        b = min(float(hi), dur) if hi.strip() else dur
    if not 0 <= a < b:
        raise SystemExit('Bad range in %s' % spec)
    offset = 0.0
    if label and '@' in label:
        label, off = label.split('@', 1)
        offset = float(off)
    return {'label': label or path.stem, 'file': str(path), 'from': round(a, 4), 'to': round(b, 4), 'page_offset': offset}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('output', help='Destination .mp4')
    p.add_argument('segments', nargs='+', help='[label=]file.mp4[:from-to]')
    p.add_argument('--xfade', default='0', help='Crossfade seconds: one value, or one per join (comma-separated)')
    p.add_argument('--transition', default='fade', help='ffmpeg xfade transition (default fade)')
    p.add_argument('--fps', type=float, help='Output fps (default: the first segment)')
    p.add_argument('--crf', type=int, default=16)
    p.add_argument('--audio', help='Soundtrack (wav/mp3); trimmed to the film length')
    p.add_argument('--loudness', type=float, default=-16.0, help='Loudness target in LUFS for --audio (default -16); 0 = off')
    p.add_argument('--map', help='Time map path (default: OUTPUT with .map.json)')
    a = p.parse_args(argv)

    segs = [parse_segment(s) for s in a.segments]
    fades = [float(x) for x in a.xfade.split(',')]
    joins = len(segs) - 1
    if len(fades) == 1:
        fades = fades * joins
    if len(fades) != joins and joins:
        raise SystemExit('--xfade needs 1 or %d values' % joins)
    if not a.fps:
        num, den = ffprobe_json(segs[0]['file'], 'stream=avg_frame_rate')['streams'][0]['avg_frame_rate'].split('/')
        a.fps = float(num) / float(den)

    files = []
    for s in segs:
        if s['file'] not in files:
            files.append(s['file'])
    chains, length = [], 0.0
    for i, s in enumerate(segs):
        chains.append('[%d:v]trim=%s:%s,setpts=PTS-STARTPTS,fps=%s,format=yuv420p,settb=1/%d[s%d]' % (
            files.index(s['file']), s['from'], s['to'], a.fps, round(a.fps), i))
        d = s['to'] - s['from']
        if i == 0:
            s['at'], length = 0.0, d
        else:
            x = fades[i - 1]
            if x >= min(d, length):
                raise SystemExit('Crossfade %.2f s is longer than a segment' % x)
            s['at'] = round(length - x, 4)
            length = length - x + d
    last = 's0'
    for i in range(1, len(segs)):
        out = 'j%d' % i
        if fades[i - 1] > 0:
            chains.append('[%s][s%d]xfade=transition=%s:duration=%s:offset=%s[%s]' % (
                last, i, a.transition, fades[i - 1], segs[i]['at'], out))
        else:
            chains.append('[%s][s%d]concat=n=2:v=1:a=0[%s]' % (last, i, out))
        last = out

    output = Path(a.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    ff = shutil.which('ffmpeg') or 'ffmpeg'
    cmd = [ff, '-v', 'error', '-y']
    for f in files:
        cmd += ['-i', f]
    if a.audio:
        cmd += ['-i', a.audio]
    cmd += ['-filter_complex', ';'.join(chains), '-map', '[%s]' % last,
            '-c:v', 'libx264', '-crf', str(a.crf), '-preset', 'slow', '-pix_fmt', 'yuv420p']
    if a.audio:
        cmd += ['-map', '%d:a' % len(files), '-c:a', 'aac', '-b:a', '256k', '-ar', '48000']
        if a.loudness:
            cmd += ['-af', 'loudnorm=I=%s:TP=-1.5:LRA=11' % a.loudness]
    cmd += ['-t', '%.3f' % length, '-movflags', '+faststart', str(output)]
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode:
        raise SystemExit('ffmpeg failed: ' + run.stderr.strip()[-1500:])

    film_map = {'duration': round(length, 4), 'fps': a.fps, 'segments': segs}
    map_path = Path(a.map) if a.map else output.with_suffix('.map.json')
    map_path.write_text(json.dumps(film_map, indent=1), encoding='utf-8')
    measured = ffprobe_json(output, 'format=duration')['format']['duration']
    print(json.dumps({'mp4': str(output), 'duration': round(float(measured), 3), 'expected': round(length, 3),
                      'map': str(map_path), 'segments': [{k: s[k] for k in ('label', 'page_offset', 'from', 'to', 'at')} for s in segs]},
                     indent=1))


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
