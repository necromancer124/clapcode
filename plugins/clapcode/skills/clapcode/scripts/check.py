"""Fast page check without screenshots: JS errors, the text on screen, and data exported by the page.

    python check.py video/index.html                       # renderAt every 0.5 s, report any errors
    python check.py video/index.html --text "#caption,#sub" --times 1,4.5,9
    python check.py video/index.html --export AUDIO_CUES=output/cues.json

--text prints the visible text of the selectors at each time, so captions, numbers and
subtitles can be checked against the brief without taking or reading images.
--export writes a global the page defines (cue lists, subtitle lines) to JSON for sound.py
and subtitles.py. The page is served and gated exactly like render.py (network blocked).
"""
import argparse
import json
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render import CHECK, SEEK, serve_folder  # noqa: E402

TEXT = """(sels) => sels.map(s => {
  const el = document.querySelector(s);
  if (!el) return [s, null];
  let vis = true, n = el;
  while (n && n.nodeType === 1) {
    const cs = getComputedStyle(n);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) { vis = false; break; }
    n = n.parentElement;
  }
  return [s, vis ? el.innerText.replace(/\\s+/g, ' ').trim() : ''];
})"""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input', help='Trusted local HTML')
    p.add_argument('--times', help='Comma-separated seconds (default: every --step across the video)')
    p.add_argument('--step', type=float, default=0.5)
    p.add_argument('--text', help='Comma-separated CSS selectors whose visible text to print at each time')
    p.add_argument('--export', action='append', default=[], help='NAME=out.json: write window[NAME] to JSON (repeatable)')
    p.add_argument('--browser', choices=('chromium', 'chrome', 'msedge'), default='chromium')
    a = p.parse_args(argv)
    from playwright.sync_api import sync_playwright

    src = Path(a.input).resolve()
    httpd, origin = serve_folder(src.parent)
    errors, blocked, console = [], [], []
    report = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'channel': a.browser} if a.browser != 'chromium' else {}))
        try:
            ctx = browser.new_context(viewport={'width': 1920, 'height': 1080})
            ctx.add_init_script('window.__RENDERING__ = true;')

            def gate(route):
                if route.request.url.startswith(origin + '/'):
                    route.continue_()
                else:
                    blocked.append(route.request.url)
                    route.abort()
            ctx.route('**/*', gate)
            page = ctx.new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: m.type == 'error' and console.append(m.text))
            page.goto(origin + '/' + urllib.parse.quote(src.name), wait_until='load', timeout=60000)
            try:
                page.wait_for_function('() => typeof window.renderAt === "function" && !!window.VIDEO', timeout=15000)
            except Exception:
                pass
            problem = page.evaluate(CHECK)
            if problem:
                raise SystemExit(problem + (('; ' + errors[0]) if errors else ''))
            load_errors = list(errors)
            video = page.evaluate('() => window.VIDEO')
            report['video'] = video
            dur = float(video['duration'])
            if a.times:
                times = [float(x) for x in a.times.split(',') if x.strip()]
            else:
                n = int(dur / a.step)
                times = [round(i * a.step, 3) for i in range(n + 1)] + [max(0.0, dur - 1 / float(video['fps']))]
            sels = [s.strip() for s in a.text.split(',')] if a.text else []
            frame_errors, texts = [], []
            for t in times:
                before = len(errors)
                page.evaluate(SEEK, min(t, dur))
                if len(errors) > before:
                    frame_errors.append({'t': t, 'error': errors[-1]})
                if sels:
                    texts.append({'t': t, **dict(page.evaluate(TEXT, sels))})
            for spec in a.export:
                name, _, out = spec.partition('=')
                val = page.evaluate('(n) => window[n] === undefined ? null : JSON.parse(JSON.stringify(window[n]))', name)
                if val is None:
                    frame_errors.append({'export': name, 'error': 'window.%s is not defined' % name})
                    continue
                out = out or name + '.json'
                Path(out).parent.mkdir(parents=True, exist_ok=True)
                Path(out).write_text(json.dumps(val, ensure_ascii=False, indent=1), encoding='utf-8')
                report.setdefault('exported', {})[name] = out
            report.update(times_checked=len(times), errors=frame_errors, load_errors=load_errors,
                          console_errors=console[:10], blocked=blocked[:5])
            if texts:
                report['text'] = texts
        finally:
            browser.close()
            httpd.shutdown()
    ok = not (report['errors'] or report['load_errors'] or report['blocked'])
    report['ok'] = ok
    print(json.dumps(report, indent=1, ensure_ascii=False))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
