"""Build a soundtrack from a small JSON plan: music bed(s) + synthesized UI sound effects at cue times.

    python sound.py plan.json --out output/audio        # writes music.wav, sfx.wav, mix.wav (stems + mix)
    python sound.py --list                               # the built-in sounds and their options

Plan (every key optional except duration):
{
  "duration": 30,
  "map": "output/film.map.json",                  # from splice.py: cue times are moved to film time
  "music": [{"file": "assets/track.mp3", "at": 0, "from": 0, "to": 30, "gain": 0.9,
             "fade_in": 0.3, "fade_out": 2.5, "filter": "lowpass=f=1400", "reverse": false}],
  "duck": [[12.0, 20.0, 0.75]],                    # music x0.75 between 12 and 20 s (e.g. under narration)
  "events": [{"sound": "whoosh", "t": 4.2, "dur": 0.5},
             {"sound": "pop", "t": [6.0, 6.4, 6.8], "step": 2, "pan": [-0.5, 0.5]},
             {"sound": "typing", "a": 8.0, "b": 9.2, "n": 12}],
  "cues": [{"file": "output/cues.json", "label": "main",
            "use": {"clicks": "click", "typing": "typing", "done": "chime"}}]
}
"cues" reads lists a page exported with check.py --export (numbers, or {a,b,n} for typing).
Sounds are synthesized here (numpy), so nothing is downloaded and every render sounds the same.
Music files are decoded with ffmpeg; use tracks you have the rights to.
"""
import argparse
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _film import Mapper, load_map  # noqa: E402

SR = 48000
RNG = np.random.default_rng(7)


# ---------------- synth ----------------
def _env(n, decay, attack=0.002):
    t = np.arange(n) / SR
    return np.exp(-t * decay) * np.minimum(1, t / max(attack, 1e-4)), t


def tone(freq=880.0, dur=0.4, decay=8.0, harm=(1.0, 0.25)):
    n = int(dur * SR)
    env, t = _env(n, decay)
    return sum(a * np.sin(2 * np.pi * freq * (k + 1) * t) for k, a in enumerate(harm)) * env


def click(bright=1.0, **_):
    n = int(0.03 * SR)
    env, t = _env(n, 380, 0.0005)
    body = np.sin(2 * np.pi * 1900 * bright * t) * np.exp(-t * 260) * 0.6
    low = np.sin(2 * np.pi * 420 * t) * np.exp(-t * 120) * 0.35
    return RNG.standard_normal(n) * env * 0.5 + body + low


def key(**_):
    n = int(0.045 * SR)
    env, t = _env(n, 300, 0.0005)
    f = RNG.uniform(1300, 2100)
    return (RNG.standard_normal(n) * env * 0.45 + np.sin(2 * np.pi * f * t) * np.exp(-t * 180) * 0.35
            + np.sin(2 * np.pi * 180 * t) * np.exp(-t * 90) * 0.25) * 0.8


def pop(step=0, base=880.0, **_):
    """Short bright pop; step = semitones above base (use 0,2,4,7... for a rising series)."""
    return tone(base * 2 ** (step / 12), 0.25, decay=16, harm=(1, .3)) * 0.5


def ding(freq=1318.5, **_):
    return tone(freq, 0.6, decay=6, harm=(1, .2)) * 0.45


def chime(**_):
    out = np.zeros(int(0.9 * SR))
    for k, f in enumerate((880, 1175, 1568)):
        s = tone(f, 0.5, decay=7, harm=(1, .25, .08))
        i = int(k * 0.16 * SR)
        out[i:i + len(s)] += s
    return out * 0.6


def whoosh(dur=0.5, rising=True, **_):
    n = int(dur * SR)
    u = np.linspace(0, 1, n)
    noise = RNG.standard_normal(n).tolist()
    cut = ((0.02 + 0.25 * u) if rising else (0.27 - 0.25 * u)).tolist()
    out, y = [0.0] * n, 0.0
    for i in range(n):                       # one-pole low-pass with a moving cutoff
        y += cut[i] * (noise[i] - y)
        out[i] = y
    return np.array(out) * np.sin(np.pi * u) ** 1.5 * 2.2


def swoosh(dur=0.5, **_):
    return whoosh(dur, rising=False)


def hit(**_):
    """Low, soft impact for a logo landing."""
    n = int(1.2 * SR)
    env, t = _env(n, 4.5, 0.003)
    f = 55 + 60 * np.exp(-t * 18)
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * env
    air = RNG.standard_normal(n) * np.exp(-t * 30) * 0.15
    return (sub + air) * 0.9


SOUNDS = {'click': click, 'key': key, 'pop': pop, 'ding': ding, 'chime': chime,
          'whoosh': whoosh, 'swoosh': swoosh, 'hit': hit, 'tone': tone}


# ---------------- mixing ----------------
def stereo(m, pan=0.0):
    l, r = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    return np.stack([m * l, m * r], axis=1).astype(np.float32)


def place(buf, clip, t):
    i = int(round(t * SR))
    if i < 0:
        clip, i = clip[-i:], 0
    if i >= len(buf) or not len(clip):
        return
    clip = clip[: len(buf) - i]
    buf[i:i + len(clip)] += clip


def fade(x, fin=0.0, fout=0.0):
    env = np.ones(len(x), dtype=np.float32)
    a, b = min(int(fin * SR), len(x)), min(int(fout * SR), len(x))
    if a:
        env[:a] = np.linspace(0, 1, a)
    if b:
        env[len(x) - b:] = np.minimum(env[len(x) - b:], np.linspace(1, 0, b))
    return x * env[:, None]


def decode(path, af=None):
    ff = shutil.which('ffmpeg') or 'ffmpeg'
    cmd = [ff, '-v', 'error', '-i', str(path)] + (['-af', af] if af else []) + ['-f', 'f32le', '-ac', '2', '-ar', str(SR), '-']
    out = subprocess.run(cmd, capture_output=True)
    if out.returncode:
        raise SystemExit('ffmpeg could not read %s: %s' % (path, out.stderr.decode(errors='replace')[-400:]))
    return np.frombuffer(out.stdout, dtype=np.float32).reshape(-1, 2).copy()


def write_wav(path, x):
    pcm = (np.clip(x, -1, 1) * 32767).astype('<i2')
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def as_list(v):
    return v if isinstance(v, list) else [v]


def play(sfx, ev, mapper, label=None):
    """Place one event (or a list of times) into the sfx buffer."""
    name = ev.get('sound', 'click')
    if name == 'typing':
        a, b = mapper(ev['a'], label), mapper(ev['b'], label)
        if a is None or b is None:
            return 0
        n = int(ev.get('n') or max(2, (b - a) * 14))
        for i in range(n):
            t = a + (b - a) * i / max(1, n - 1) + RNG.uniform(-.01, .01)
            place(sfx, stereo(key() * 0.34 * ev.get('gain', 1.0), RNG.uniform(-.2, .2)), t)
        return n
    if name not in SOUNDS:
        raise SystemExit('Unknown sound %r. Built in: %s, typing' % (name, ', '.join(SOUNDS)))
    opts = {k: v for k, v in ev.items() if k not in ('sound', 't', 'gain', 'pan', 'label')}
    pans, steps, count = as_list(ev.get('pan', 0.0)), opts.pop('step', None), 0
    for k, t in enumerate(as_list(ev['t'])):
        t2 = mapper(t, label)
        if t2 is None:
            continue
        o = dict(opts)
        if steps is not None:   # rising series: step, 2*step, ...
            o['step'] = steps * k if not isinstance(steps, list) else steps[k % len(steps)]
        clip = SOUNDS[name](**o)
        place(sfx, stereo(clip * 0.4 * ev.get('gain', 1.0), pans[k % len(pans)]), t2)
        count += 1
    return count


def build(plan, base=Path('.')):
    dur = float(plan['duration'])
    n = int(dur * SR)
    mapper = Mapper(load_map(base / plan['map']) if plan.get('map') else None)
    music = np.zeros((n, 2), dtype=np.float32)
    for m in plan.get('music', []):
        af = ','.join(x for x in (('areverse' if m.get('reverse') else ''), m.get('filter', '')) if x) or None
        clip = decode(base / m['file'])
        a, b = int(m.get('from', 0) * SR), int(m['to'] * SR) if 'to' in m else len(clip)
        clip = clip[a:b]
        if af:
            clip = decode_buffer(clip, af)
        clip = fade(clip, m.get('fade_in', 0.05), m.get('fade_out', 0.5)) * m.get('gain', 1.0)
        place(music, clip, m.get('at', 0.0))
    env = np.ones(n, dtype=np.float32)
    for a, b, g in plan.get('duck', []):
        ia, ib, r = int(a * SR), int(b * SR), int(0.25 * SR)
        env[ia:ib] = np.minimum(env[ia:ib], g)
        # soft edges
        if ia - r > 0:
            env[ia - r:ia] = np.minimum(env[ia - r:ia], np.linspace(1, g, r))
        if ib + r < n:
            env[ib:ib + r] = np.minimum(env[ib:ib + r], np.linspace(g, 1, r))
    music *= env[:, None]

    sfx = np.zeros((n, 2), dtype=np.float32)
    counts = {}
    for ev in plan.get('events', []):
        counts[ev['sound']] = counts.get(ev['sound'], 0) + play(sfx, ev, mapper, ev.get('label'))
    for c in plan.get('cues', []):
        data = json.loads((base / c['file']).read_text(encoding='utf-8'))
        for key_, sound in c['use'].items():
            if key_ not in data or data[key_] is None:
                print('note: cue list %r not in %s' % (key_, c['file']), file=sys.stderr)
                continue
            spec = sound if isinstance(sound, dict) else {'sound': sound}
            for v in as_list(data[key_]):
                ev = dict(spec, **(v if isinstance(v, dict) else {'t': v}))
                counts[spec['sound']] = counts.get(spec['sound'], 0) + play(sfx, ev, mapper, c.get('label'))
    mapper.report()
    mix = music + sfx
    peak = float(np.abs(mix).max()) or 1.0
    g = min(1.0, 0.89 / peak)
    return music * g, sfx * g, mix * g, {'duration': dur, 'peak_before': round(peak, 3), 'gain': round(g, 3), 'sounds': counts}


def decode_buffer(x, af):
    ff = shutil.which('ffmpeg') or 'ffmpeg'
    p = subprocess.run([ff, '-v', 'error', '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-i', '-', '-af', af,
                        '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'], input=x.astype(np.float32).tobytes(), capture_output=True)
    if p.returncode:
        raise SystemExit('ffmpeg filter failed (%s): %s' % (af, p.stderr.decode(errors='replace')[-300:]))
    return np.frombuffer(p.stdout, dtype=np.float32).reshape(-1, 2).copy()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('plan', nargs='?', help='Plan JSON')
    p.add_argument('--out', default='output/audio', help='Folder for music.wav, sfx.wav, mix.wav')
    p.add_argument('--list', action='store_true', help='List the built-in sounds')
    a = p.parse_args(argv)
    if a.list:
        print('typing (a, b, n) | ' + ' | '.join('%s(%s)' % (k, ', '.join(
            x for x in f.__code__.co_varnames[:f.__code__.co_argcount])) for k, f in SOUNDS.items()))
        return
    if not a.plan:
        p.error('give a plan JSON (or --list)')
    plan_path = Path(a.plan)
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    music, sfx, mix, info = build(plan, plan_path.parent)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, x in (('music', music), ('sfx', sfx), ('mix', mix)):
        write_wav(out / (name + '.wav'), x)
    info['files'] = [str(out / f) for f in ('music.wav', 'sfx.wav', 'mix.wav')]
    print(json.dumps(info, indent=1))


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
