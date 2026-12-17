"""Checks for the ready-made tools: splice, subtitles, sound, sheet, check, kit.js.
Skipped (with a reason) when ffmpeg, numpy or Playwright is missing."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'plugins/clapcode/skills/clapcode'
SCRIPTS = SKILL / 'scripts'
HAVE_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))
try:
    import numpy  # noqa: F401
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False
try:
    import playwright  # noqa: F401
    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False


def run(*args):
    out = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding='utf-8')
    if out.returncode:
        raise AssertionError(out.stderr[-1500:] or out.stdout[-1500:])
    return out.stdout


def clip(path, seconds, color):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=%s:s=320x180:r=25:d=%s' % (color, seconds),
                    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(path)], check=True)


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='clapcode_tools_'))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @unittest.skipUnless(HAVE_FFMPEG, 'ffmpeg/ffprobe not on PATH')
    def test_splice_map_and_subtitles(self):
        a, b = self.tmp / 'a.mp4', self.tmp / 'b.mp4'
        clip(a, 6, 'red')
        clip(b, 3, 'blue')
        out = self.tmp / 'film.mp4'
        res = json.loads(run(SCRIPTS / 'splice.py', out, 'main=%s:0-4' % a, 'ins=%s' % b, 'main@4=%s:0-2' % a, '--xfade', '0.5'))
        self.assertAlmostEqual(res['duration'], 4 + 3 + 2 - 1.0, delta=0.06)
        self.assertEqual([s['at'] for s in res['segments']], [0.0, 3.5, 6.0])
        cues = self.tmp / 'cues.json'
        cues.write_text(json.dumps({'lines': [[1, 2, 'na', 'one'], [4.5, 5.5, 'na', 'three']]}), encoding='utf-8')
        ins = self.tmp / 'ins.json'
        ins.write_text(json.dumps([[0.5, 1.5, 'two']]), encoding='utf-8')
        srt = self.tmp / 'film.srt'
        run(SCRIPTS / 'subtitles.py', srt, 'main=%s' % cues, 'ins=%s' % ins, '--map', res['map'],
            '--names', 'na=N', '--default-who', 'na', '--script', self.tmp / 'vo.txt', '--no-bom')
        text = srt.read_text(encoding='utf-8')
        self.assertIn('00:00:01,000 --> 00:00:02,000\nN: one', text)
        self.assertIn('00:00:04,000 --> 00:00:05,000\nN: two', text)
        self.assertIn('00:00:06,500 --> 00:00:07,500\nN: three', text)
        self.assertEqual(len((self.tmp / 'vo.txt').read_text(encoding='utf-8').splitlines()), 3)

    @unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, 'ffmpeg or numpy missing')
    def test_sound_plan(self):
        cues = self.tmp / 'cues.json'
        cues.write_text(json.dumps({'clicks': [0.5, 1.0], 'typing': [{'a': 1.2, 'b': 1.8, 'n': 6}]}), encoding='utf-8')
        plan = self.tmp / 'plan.json'
        plan.write_text(json.dumps({'duration': 3, 'events': [{'sound': 'whoosh', 't': 0.2}, {'sound': 'pop', 't': [2, 2.2], 'step': 2}],
                                    'cues': [{'file': 'cues.json', 'use': {'clicks': 'click', 'typing': 'typing'}}]}), encoding='utf-8')
        res = json.loads(run(SCRIPTS / 'sound.py', plan, '--out', self.tmp / 'audio'))
        self.assertEqual(res['sounds'], {'whoosh': 1, 'pop': 2, 'click': 2, 'typing': 6})
        for name in ('music', 'sfx', 'mix'):
            self.assertTrue((self.tmp / 'audio' / (name + '.wav')).stat().st_size > 3 * 48000 * 4 * 0.9)

    @unittest.skipUnless(HAVE_FFMPEG, 'ffmpeg/ffprobe not on PATH')
    def test_sheet_from_video(self):
        a = self.tmp / 'a.mp4'
        clip(a, 3, 'green')
        res = json.loads(run(SCRIPTS / 'sheet.py', self.tmp / 's.png', '--video', a, '--times', '0.5,1,2', '--cols', '2', '--width', '320'))
        self.assertEqual(res['grid'], [2, 2])
        self.assertTrue((self.tmp / 's.png').is_file())

    @unittest.skipUnless(HAVE_PLAYWRIGHT, 'Playwright for Python is not installed')
    def test_check_and_kit(self):
        shutil.copy(SKILL / 'assets/kit.js', self.tmp / 'kit.js')
        (self.tmp / 'p.html').write_text('''<!doctype html><html><body><div id="w"><p id="cap"></p></div>
<script src="kit.js"></script><script>
window.VIDEO = {width: 640, height: 360, fps: 10, duration: 2};
const cam = Kit.camera([[0, 320, 180, 1, 0, 0], [2, 320, 180, 1.5, 4, 2]]);
const cur = Kit.cursor([[0, 10, 10, {move: 1}], [1, 300, 200, {el: 'b'}]]);
const LINES = [[0.2, 0.9, 'na', 'Hello'], [1.1, 1.9, 'na', 'World']];
window.AUDIO_CUES = {clicks: cur.clicks};
window.renderAt = t => { cam.apply(document.getElementById('w'), t, 640, 360);
  const L = Kit.line(LINES, t); document.getElementById('cap').textContent = L ? L.line[3] + Kit.typed('!!', t, 0, 2) : ''; };
</script></body></html>''', encoding='utf-8')
        res = json.loads(run(SCRIPTS / 'check.py', self.tmp / 'p.html', '--times', '0.5,1.5', '--text', '#cap',
                             '--export', 'AUDIO_CUES=%s' % (self.tmp / 'c.json')))
        self.assertTrue(res['ok'])
        self.assertEqual([x['#cap'] for x in res['text']], ['Hello!', 'World!!'])
        self.assertEqual(json.loads((self.tmp / 'c.json').read_text(encoding='utf-8')), {'clicks': [1]})


if __name__ == '__main__':
    unittest.main()
