"""Make one contact-sheet PNG from stills or from frames of an MP4 at chosen times.

    python sheet.py output/sheet.png output/stills/*.png
    python sheet.py output/joins.png --video output/film.mp4 --times 38.8,39.2,54.6,55.2 --cols 4

Reading one sheet costs far fewer tokens than reading every still. Tiles are in the order
given, left to right, top to bottom; the JSON output lists which time or file each tile is.
"""
import argparse
import glob
import json
import shutil
import sys
import subprocess
import tempfile
from pathlib import Path


def run(cmd):
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode:
        raise SystemExit('ffmpeg failed: ' + out.stderr.strip()[-800:])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('output', help='Destination .png')
    p.add_argument('images', nargs='*', help='PNG/JPG files (globs are expanded)')
    p.add_argument('--video', help='Take frames from this video instead')
    p.add_argument('--times', help='Comma-separated seconds for --video')
    p.add_argument('--cols', type=int, default=4)
    p.add_argument('--width', type=int, default=640, help='Tile width in px (default 640)')
    a = p.parse_args(argv)
    ff = shutil.which('ffmpeg') or 'ffmpeg'
    tmp = Path(tempfile.mkdtemp(prefix='sheet_'))
    try:
        tiles, labels = [], []
        if a.video:
            if not a.times:
                raise SystemExit('--video needs --times')
            for i, t in enumerate(float(x) for x in a.times.split(',') if x.strip()):
                f = tmp / ('f%03d.png' % i)
                run([ff, '-v', 'error', '-y', '-ss', str(t), '-i', a.video, '-frames:v', '1', '-vf', 'scale=%d:-2' % a.width, str(f)])
                tiles.append(f)
                labels.append(t)
        else:
            for pat in a.images:
                tiles += sorted(Path(x) for x in glob.glob(pat)) or [Path(pat)]
            labels = [x.name for x in tiles]
        if not tiles:
            raise SystemExit('No images')
        cols = max(1, min(a.cols, len(tiles)))
        rows = (len(tiles) + cols - 1) // cols
        cmd = [ff, '-v', 'error', '-y']
        for f in tiles:
            cmd += ['-i', str(f)]
        n, cells = len(tiles), rows * cols
        th = a.width * 9 // 16 // 2 * 2
        fit = 'scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1' % (a.width, th, a.width, th)
        chains = ['[%d:v]%s[t%d]' % (i, fit, i) for i in range(n)]
        chains += ['color=c=black:s=%dx%d:d=1[t%d]' % (a.width, th, i) for i in range(n, cells)]
        if cells == 1:
            chains.append('[t0]null[out]')
        else:
            layout = '|'.join('%d_%d' % ((i % cols) * a.width, (i // cols) * th) for i in range(cells))
            chains.append('%sxstack=inputs=%d:layout=%s[out]' % (''.join('[t%d]' % i for i in range(cells)), cells, layout))
        Path(a.output).parent.mkdir(parents=True, exist_ok=True)
        run(cmd + ['-filter_complex', ';'.join(chains), '-map', '[out]', '-frames:v', '1', a.output])
        print(json.dumps({'png': a.output, 'grid': [cols, rows], 'tiles': labels}, indent=1))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
