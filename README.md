# clapcode

![clapcode: cubes, a tunnel of spheres and a field of blocks fly past, then a clapperboard snaps shut on the word clapcode](docs/clapcode-hero.gif)

**Coded, not generated.** Short explainer and demo videos that your AI assistant writes as code and renders to MP4.

<sub>Formerly `coded-video`. Old links redirect here.</sub>

clapcode is an [Agent Skill](https://agentskills.io/specification) and Claude Code plugin. Your assistant first writes a scene-by-scene brief. Once you say go, it builds the animation as HTML, CSS, SVG and JavaScript (or real, lit 3D with the bundled Three.js), then renders it frame by frame into an MP4.

<!-- SHOWCASE -->
### Showcase

**The loop at the top** was made with the skill itself, by a Claude Opus session using the ready-made tools: real lit 3D, four camera shots and a seamless loop, rendered and encoded to GIF from code.

**A 15-second 3D product tutorial**, made by a fresh Claude Opus session from one phone photo of a supermarket shelf: brief first, then lit 3D (three.js), camera moves, pinned fact cards and step captions. The brand is made up for this demo.

![3D tutorial: a noodle cup is opened, filled from a kettle, closed, timed and stirred](docs/noodle-tutorial-3d.gif)

**Engineering diagrams in motion**: a few seconds from a longer coded explainer, showing what the skill can draw: isometric 3D parts that assemble themselves, labelled callouts, camera cones sweeping a scene, laser beams and live readouts that update every frame.

![Coded explainer clips: parts assemble with labels, camera cones sweep, lasers align while readouts update](docs/align-highlights.gif)

*Side note: the full explainer this clip comes from was part of a project that won a hackathon.*

**The two starters** that ship with the skill, rendered as they are:

| 3D starter (`template-3d.html`) | 2D starter (`template.html`) |
| --- | --- |
| ![3D starter: a lit product on a turntable with a pinned callout](docs/starter-3d.gif) | ![2D starter: title, bar chart and counter](docs/starter-2d.gif) |

No image or video model is involved. Every shape, number and word on screen is exactly what's in the source file, so you can read it, fix a typo and render again.

## What it's for
- Product and feature demos
- Technical explainers and process walkthroughs
- Animated diagrams and data stories
- Title cards, logo reveals, intros and outros
- Short 2D, isometric and 3D animations for decks, READMEs and social posts
- 3D product shots: packaging, devices and mechanisms, with real lighting and soft shadows

## What it's not for
Realistic people, faces, places or camera-style footage. For that you need a generative video tool. clapcode makes clean motion graphics: precise, editable and repeatable, but drawn, not filmed.

## Install as a Claude Code plugin

In Claude Code, run:

```
/plugin install clapcode --marketplace necromancer124/clapcode
```

On Claude Code older than 2.1.275, use two steps instead:

```
/plugin marketplace add necromancer124/clapcode
/plugin install clapcode@clapcode
```

Then start a new session. The skill loads as `clapcode:clapcode`, and Claude picks it up on its own when you ask for an explainer, a demo video or an animation.

**Other assistants:** copy `plugins/clapcode/skills/clapcode/` into your client's skills folder (for example `.claude/skills/` or `.agents/skills/`), or point the assistant at `plugins/clapcode/skills/clapcode/SKILL.md`. It needs file and shell tools to build and render.

## Requirements for rendering
- Python 3.10+
- Playwright with a browser:
  ```sh
  python -m pip install playwright
  python -m playwright install chromium
  ```
  Or use an installed Chrome or Edge with `--browser chrome` or `--browser msedge`.
- ffmpeg on PATH: `winget install Gyan.FFmpeg`, `brew install ffmpeg` or `sudo apt install ffmpeg`.

Nothing is installed automatically.

## How it works
1. **Brief.** You describe the video. The assistant writes `brief.md`: goal, length, style, and a numbered scene list with exact times, on-screen text and motion. Then it **stops and waits for your go**.
2. **Build.** After your go, it writes one HTML page that defines `window.VIDEO` (size, fps, length) and `window.renderAt(t)`, a function that draws the frame at time `t`. Open the page in a browser to preview and scrub it.
3. **Render.** `render.py` draws every frame at its exact time, captures it with a headless browser and pipes it to ffmpeg.
   Ready-made tools save the assistant from rewriting the same helpers every project: `kit.js` (camera flights, cursor and clicks, typing, subtitle lines), `check.py` (JS errors and on-screen text without screenshots), `sheet.py` (one contact sheet), `splice.py` (re-render only the changed part and join with crossfades), `subtitles.py` (.srt and a voice-over script) and `sound.py` (music bed plus synthesized UI sounds from cue times).
4. **Check.** It grabs stills from each scene and inspects them before calling the video done.

Try the included 5-second starters, one 2D and one 3D:

```sh
python plugins/clapcode/skills/clapcode/scripts/render.py plugins/clapcode/skills/clapcode/assets/template.html --output output/starter.mp4
python plugins/clapcode/skills/clapcode/scripts/render.py plugins/clapcode/skills/clapcode/assets/template-3d.html --output output/starter-3d.mp4 --sheet output/starter-3d-sheet.png
```

Useful flags: `--sheet sheet.png` for a one-frame-per-second contact sheet, `--stills 1.5,4.9` for single frames, `--scale 0.5` for a half-size draft, `--start`/`--end` to render one section, `--fps` to override the page, `--audio track.mp3` to add a soundtrack, `--gl swiftshader` for software-only 3D that looks the same on any machine (the default uses the GPU and is 3–4× faster). The script prints the frame count, duration and size measured from the finished file.

The renderer serves the page's own folder on a private local address and blocks every other host unless you pass `--allow-network`, so bundle fonts, images and models locally. **Render trusted HTML only:** blocking the network is not a sandbox.

## What the plugin runs, sends and fetches
- **Runs, only when you or your assistant render a video:** `plugins/clapcode/skills/clapcode/scripts/render.py` with your local Python. It starts a headless Chromium, Chrome or Edge through Playwright, serves the folder of the HTML page you render on a private `127.0.0.1` port while it runs, and pipes the frames to your local `ffmpeg`.
- **Sends:** nothing. There are no hooks, no MCP servers, no telemetry and no API keys. Rendered files stay on your machine.
- **Also runs, only when asked:** the helper tools next to it (`check.py`, `sheet.py`, `splice.py`, `subtitles.py`, `sound.py`). They read and write local files, call your local ffmpeg, and `check.py` opens the page the same way `render.py` does. `sound.py` needs numpy and synthesizes its sounds itself; nothing is downloaded.
- **Fetches:** nothing by default. The renderer blocks every request that is not for the local page folder, unless you pass `--allow-network`. Three.js is bundled in `plugins/clapcode/skills/clapcode/assets/vendor/three/` (readable, unminified, MIT) so 3D pages render offline.
- **Installs:** nothing on its own. Playwright, a browser and ffmpeg are installed by you, with the commands above.

## Is it "AI-generated"?
It's made by an AI assistant writing code. It's not synthetic footage: no model invents pixels, and the renderer adds no watermark. If you publish it, check the disclosure rules of the platform you post on. They differ by platform and change over time.

## Check the package

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m unittest discover -s tests -v
```

The tests check the skill metadata, the plugin manifests and a real render: frame count, size, duration, and that the same time always gives the same frame.

## License
MIT. See [LICENSE](LICENSE). Bundled three.js 0.187.0 is MIT-licensed by the three.js authors; see `plugins/clapcode/skills/clapcode/assets/vendor/three/LICENSE`.
