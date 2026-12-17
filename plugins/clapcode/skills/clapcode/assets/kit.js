/* clapcode kit: ready-made, pure-of-t helpers for UI demos and launch-film style videos.
   Load before your own script:  <script src="kit.js"></script>   (copy this file next to the page)
   Everything is a pure function of t, so it is safe with render.py.

   Kit.camera(keys)            keys: [[t, fx, fy, scale, rotY, rotX], ...]  focus point in stage px
     .at(t)                    -> [fx, fy, s, ry, rx] eased between keys
     .apply(el, t, w, h)       sets el.style.transform (el = a full-stage "world" wrapper), clamps to the frame
   Kit.cursor(items)           items: [[t, x, y, opts], ...]  a click happens AT t (the pointer arrives just before);
                               opts: {move: 1} = move only, {fast: 1}, {el: 'id'} = element pressed by this click
     .at(t)                    -> [x, y]  curved, eased path
     .click(t)                 -> last click at or before t ({t, x, y, el}) or null
     .ring(t)                  -> 0..1 progress of the click ring (0 when idle)
     .pressed(t, id)           -> true while that element is being pressed (for a button press state)
     .clicks                   -> click times, for sound cues
   Kit.typed(text, t, t0, t1)  -> the part of text typed by time t (with Kit.caret(t) for a blinking caret)
   Kit.line(lines, t)          lines: [[a, b, who, text], ...]  -> {line, opacity} with soft in/out, or null
   Kit.seq(t, steps)           steps: [[t0, t1], ...] -> index of the active step (or -1) and its progress
   Kit.ease, Kit.prog, Kit.lerp, Kit.clamp, Kit.rng(seed)      the usual helpers (namespaced, no clashes)
   Kit.cues                    put cue times here (or on window.AUDIO_CUES) and export them with check.py --export
*/
(function () {
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const lerp = (a, b, p) => a + (b - a) * p;
  const ease = {
    lin: x => x,
    in: x => x * x * x,
    out: x => 1 - Math.pow(1 - x, 3),
    io: x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2,
    back: x => { const c = 1.70158, d = c + 1; return 1 + d * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); },
  };
  const prog = (t, a, b, f = ease.io) => f(clamp((t - a) / (b - a)));
  function rng(seed) { return function () { seed |= 0; seed = (seed + 0x6D2B79F5) | 0; let r = Math.imul(seed ^ (seed >>> 15), 1 | seed); r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r; return ((r ^ (r >>> 14)) >>> 0) / 4294967296; }; }

  function camera(keys) {
    const at = t => {
      if (t <= keys[0][0]) return keys[0].slice(1);
      for (let i = 0; i < keys.length - 1; i++) {
        const a = keys[i], b = keys[i + 1];
        if (t < b[0]) { const u = ease.io((t - a[0]) / (b[0] - a[0])); return a.slice(1).map((v, j) => lerp(v, b[j + 1], u)); }
      }
      return keys[keys.length - 1].slice(1);
    };
    return {
      at,
      apply(el, t, w = 1920, h = 1080) {
        let [fx, fy, s, ry = 0, rx = 0] = at(t);
        const hx = w / 2 / s, hy = h / 2 / s;
        fx = s >= 1 ? clamp(fx, hx, w - hx) : w / 2; fy = s >= 1 ? clamp(fy, hy, h - hy) : h / 2;
        el.style.transformOrigin = '0 0';
        el.style.transform = `translate(${w / 2}px,${h / 2}px) rotateY(${ry}deg) rotateX(${rx}deg) scale(${s}) translate(${-fx}px,${-fy}px)`;
      },
    };
  }

  function cursor(items) {
    const pts = [], clicks = [];
    for (const [t, x, y, o] of items) {
      const isClick = !(o && o.move);
      pts.push({ t: isClick ? t - 0.08 : t, x, y, fast: o && o.fast });
      if (isClick) clicks.push({ t, x, y, el: o && o.el });
    }
    const at = t => {
      if (t <= pts[0].t) return [pts[0].x, pts[0].y];
      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        if (t >= b.t) continue;
        const d = Math.hypot(b.x - a.x, b.y - a.y);
        const dur = clamp(d / 2600 + 0.18, b.fast ? 0.24 : 0.28, 0.40);
        const s = Math.max(a.t, b.t - dur);
        if (t < s) return [a.x, a.y];
        const u = ease.io(clamp((t - s) / (b.t - s)));
        const k = 0.16 * (i % 2 ? 1 : -1), cx = (a.x + b.x) / 2 - (b.y - a.y) * k, cy = (a.y + b.y) / 2 + (b.x - a.x) * k;
        return [(1 - u) * (1 - u) * a.x + 2 * (1 - u) * u * cx + u * u * b.x, (1 - u) * (1 - u) * a.y + 2 * (1 - u) * u * cy + u * u * b.y];
      }
      const L = pts[pts.length - 1]; return [L.x, L.y];
    };
    const click = t => { let c = null; for (const k of clicks) if (k.t <= t) c = k; return c; };
    return {
      at, click, clicks: clicks.map(c => c.t),
      ring(t) { const c = click(t); return c && t - c.t < 0.45 ? (t - c.t) / 0.45 : 0; },
      pressed(t, id) { return clicks.some(c => c.el === id && t >= c.t - 0.06 && t < c.t + 0.14); },
    };
  }

  const typed = (text, t, t0, t1) => t < t0 ? '' : text.slice(0, Math.min(text.length, Math.floor((t - t0) / (t1 - t0) * text.length + 1e-6) + 1));
  const caret = t => (Math.floor(t * 2.2) % 2 ? 0 : 1);

  function line(lines, t, fade = 0.12) {
    for (const L of lines) {
      const [a, b] = L;
      if (t >= a - 0.05 && t <= b + 0.1) {
        return { line: L, opacity: Math.min(prog(t, a - 0.05, a + fade, ease.lin), 1 - prog(t, b - 0.05, b + 0.1, ease.lin)) };
      }
    }
    return null;
  }

  function seq(t, steps) {
    for (let i = 0; i < steps.length; i++) if (t >= steps[i][0] && t < steps[i][1]) return [i, (t - steps[i][0]) / (steps[i][1] - steps[i][0])];
    return [-1, 0];
  }

  window.Kit = { clamp, lerp, ease, prog, rng, camera, cursor, typed, caret, line, seq, cues: {} };
})();
