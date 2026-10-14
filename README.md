# motion_extraction

Overlay a delayed, inverted copy of a video on itself and everything that stayed still cancels to grey. Only change is left. The technique is Posy's; watch his video first, it is short and better than any description:

**[Motion Extraction, by Posy (YouTube, 2024)](https://www.youtube.com/watch?v=NSS6yAMZF78)**

This tool does it for videos and for timestamped photo sequences. On photo sequences the delay can be a minute, an hour, a day or a year, which a video cannot give you.

There are three ways to use it, all running the same code:
- **[In the browser](#in-the-browser)**: watch the effect live while you adjust it, then render.
- **[By asking an agent](#ask-an-agent)**: an MCP server lets Claude, Codex or any MCP client use it as a tool.
- **[From the command line](#from-the-command-line)**: for scripts and batch work.

![A synthetic scene: a boat sails right, a ball rises, a window lights up. Panels show now, one second earlier, the signed difference, the absolute difference, the chromatic version and the difference from the first frame.](docs/how-it-works.png)

*Synthetic scene (`docs/make_figure.py`). A boat sails right, a ball rises and a window lights up. In the signed result, the window and the ball's new position are lighter than grey and its old position is darker; the posts and the dock vanish. The absolute difference shows where something changed, but not which way. In the chromatic version each colour channel uses a different delay, so the boat leaves a rainbow trail.*

## How it works

Posy's overlay is a 50% blend of the frame and an inverted earlier frame:

```
out = 0.5 * now + 0.5 * (1 - then) = 0.5 + 0.5 * (now - then)
```

So the effect is a **signed difference** on a mid-grey background. Unchanged pixels sit at grey. Pixels that got lighter go above grey, and pixels that got darker go below. The **delay** chooses which changes you see:
- a short delay shows fast motion;
- a long delay shows slow change and hides fast motion that came and went in between.

The four effects people usually describe as separate modes are this one operation with different references:

| Effect | Reference | Flag |
| --- | --- | --- |
| Motion trails (Posy's standard) | the frame `D` earlier | `--delay D` |
| Chromatic trails | a different delay per colour channel (R, G, B) | `--delays R,G,B` |
| Change since a moment | one fixed frame | `--fixed WHEN` |
| Difference on black | absolute instead of signed | `--mode abs` |

`--contrast` scales the difference. The default 0.5 is exactly Posy's 50% overlay. Raise it, for example to 1 or 2, to bring out faint change.

## Install

You need Python 3.9 or later, numpy, Pillow, and ffmpeg. Install the Python packages:

```bash
pip install -r requirements.txt
```

Then get ffmpeg, either from Homebrew (macOS; Linux and Windows have their own packages):

```bash
brew install ffmpeg
```

or from pip, if you have no ffmpeg on the system:

```bash
pip install imageio-ffmpeg
```

To install it, run this in the repository folder:

```bash
pipx install .
```

This puts three commands on your PATH:

| Command | What it starts |
| --- | --- |
| `motion_extraction` | the command-line tool |
| `motion_extraction_web` | the browser UI |
| `motion_extraction_mcp` | the MCP server |

Without installing, run them from the repository folder as `python3 -m motion_extraction`, `python3 -m motion_extraction.web` and `python3 -m motion_extraction.mcp`.

## In the browser

```bash
motion_extraction_web
```

This opens `http://127.0.0.1:8770/` in your browser.

![The web UI: a chromatic preview of a sailing boat on a mid-grey page, with reference, look, range and output settings on the right.](docs/web-ui.jpg)

**Open a source.** Paste a path into the box at the top, or use **Browse…**. Browse lists your folders, videos and folders of photos. At its bottom you can pick an MIT camera and a day.

**Adjust while watching.** The preview is computed in the browser with the same formula as the renderer, at up to 960 px wide. Change the delay, mode or contrast and you see the result at once:
- **Video**: play it, or scrub and step frame by frame with the arrow keys.
- **Photo sequences**: step through the photos. Each one is shown against the reference the renderer would use.

Hold **Hold: original**, or press and hold on the picture, to see the source frame. The page itself is the effect's mid grey, so unchanged parts of the picture blend into it and only the change stands out.

**Render.** **Render** writes the full-quality result with the progress shown on the button; click it again to cancel. When it finishes, the saved file is linked for playback. Under **Same thing on the command line** you can copy the equivalent command.

The server only listens on 127.0.0.1. Each start generates a token that every request must carry, so other web pages cannot use it to read your files.

## Ask an agent

`motion_extraction_mcp` is an MCP server, so an agent can use the tool directly. To add it to Claude Code:

```bash
claude mcp add motion-extraction -- motion_extraction_mcp
```

To add it to Codex:

```bash
codex mcp add motion-extraction -- motion_extraction_mcp
```

For Claude Desktop, add this to `claude_desktop_config.json`, using the full path that `which motion_extraction_mcp` prints:

```json
{"mcpServers": {"motion-extraction": {"command": "/Users/you/.local/bin/motion_extraction_mcp"}}}
```

Then ask in plain words, for example:

> Make a motion extraction of ~/Movies/dance.mp4 with rainbow trails, and show me a frame first.

> What changed on the MIT east camera between 12:00 and 13:00 yesterday, compared with an hour earlier? Render it at 1280 wide.

The server offers three tools:

| Tool | Does |
| --- | --- |
| `preview_motion_frame` | renders one frame and returns it as an image, so the agent can show you and adjust the delay or contrast |
| `plan_motion_extraction` | checks a run without rendering: frame count, which photo is each frame's reference, output path |
| `run_motion_extraction` | renders and returns the summary, including the moments of most change |

All three take the same parameters as the command line. Long renders report progress and can be cancelled. The server needs only the Python standard library besides the tool itself.

## From the command line

```bash
motion_extraction dance.mp4
```

This writes `dance_motion.mp4` next to the input: 1 s delay, Posy's look, the same frame rate, near-lossless H.264 (CRF 18), audio kept.

```bash
motion_extraction dance.mp4 --preview
```

A 5-second, 960-pixel-wide clip, to judge the delay before rendering everything.

```bash
motion_extraction dance.mp4 --delays 0.2s,0.4s,0.6s
```

Chromatic trails.

```bash
motion_extraction street.mp4 --fixed 0 --mode abs --contrast 2
```

Everything that changed since the first frame, bright on black.

```bash
motion_extraction ~/timelapse/ --delay 1h --fps 12
```

Each photo of a timelapse against the one taken an hour earlier.

```bash
motion_extraction mit:E:2026-10-13 --from 12:00 --to 13:00 --delay 1y
```

The MIT Sailing Pavilion east camera, each minute of that hour against the same minute a year before.

## Choosing a delay

Delays take a number and a unit:

| Unit | Meaning |
| --- | --- |
| `f` | frames or photos |
| `ms`, `s` | milliseconds, seconds |
| `m` | minutes |
| `h` | hours |
| `d` | days |
| `w` | weeks |
| `y` | years (calendar) |

A bare number means seconds.

| Delay | Shows |
| --- | --- |
| 1-3 frames | edges of anything moving; a fine outline effect |
| 0.2-1 s | people, vehicles, animals; classic trails |
| several seconds | slow movement: clouds, tides, crowds drifting |
| 1 photo of a timelapse | what happened between two shots |
| 1 hour | shadows turning, clouds, a place filling and emptying |
| 1 day, same clock time | the weather, and what was moved overnight |
| 1 year, same date and time | the season |

Long delays only work on image sequences with timestamps (below). On a video, the output starts once the longest delay has passed, so that every frame has its reference. A 2 s delay on a 10 s clip gives 8 s of output.

## Image sequences

The input can be a directory of images, or a glob pattern in quotes (`"shots/*.jpg"`). Each image needs a time:
- **File name**: `20261013123001`, `20261013_123001` and `2026-10-13 12.30.01` all work.
- **EXIF**: `DateTimeOriginal` is used when the name has none.
- **Choose explicitly**: `--time-from name|exif|mtime`.

If not every image has a time, images are taken in name order, and only frame delays (`1f`, `5f`) work.

For each frame, the reference is the photo nearest to the ideal time, for example now minus one hour. It is used only if it lies within the tolerance:
- by default, 1.5 times the usual spacing between photos, and never more than half the delay;
- set it with `--tolerance 5m`.

Frames without a reference are skipped. Use `--keep-missing` to render them anyway, with that channel left neutral. If a photo cannot be read, the next candidate is tried.

`--from` and `--to` pick a time range. A clock time (`--from 12:00 --to 13:00`) applies on every day; a full date and time (`--from "2026-10-13 12:00"`) applies once. An end without seconds includes the whole minute. Images outside the range still serve as references. Output video plays at `--fps` (default 24).

### Alignment and exposure

Over long delays two things are not motion:
- **Exposure.** The camera adjusts it and clouds change the light. `--normalize` scales the reference so each colour channel has the photo's mean brightness.
- **Drift.** A camera nudged by wind or maintenance moves the whole picture. `--align` finds the integer shift that best lines up the edges (up to about 1% of the width) and applies it.

Both default to on for image sequences and off for video. A short video delay rarely needs them, and alignment costs time on every frame. Turn them on or off with `on`/`off`.

Alignment only corrects a shift. A camera that was re-aimed or zoomed between the two moments cannot be lined up, and the result looks like a double exposure. That is real information about the camera, not a bug.

### The MIT Sailing Pavilion cameras

`mit:CAMERA:YYYY-MM-DD` reads MIT's public camera archive at sailing.mit.edu:
- **Cameras**: four views of the Charles River, `E`, `SE`, `SW` and `W`.
- **Coverage**: about one photo a minute in daylight, since 2025-04-30.
- **What is downloaded**: only the photos needed, including references from other days. They are cached under `~/.cache/motion_extraction/`.
- **Camera timeouts**: some captures are timeout messages rather than photos; these are skipped.

## Output

- **Video**: `-o out.mp4`, or `.mov` / `.mkv`. The default is `<input>_motion.mp4`. For videos, the source frame rate and audio are kept. Set quality with `--crf` (lower is better, default 18) and `--preset`.
- **Frames**: `-o some/dir/` writes PNGs. For image sequences each file is named after its source: `IMG_0042.jpg` becomes `IMG_0042_motion.png`.
- **Size**: `--width 1280` or `--scale 0.5`.

### For scripts and agents

The tool never asks questions. Progress goes to stderr, at most every 0.2 s on a terminal and every 5 s otherwise. `--quiet` silences it. When a run succeeds, a JSON summary goes to stdout:

```json
{
 "input": "src.mp4",
 "kind": "video",
 "size": [640, 360],
 "fps": "30/1",
 "start_s": 1.0,
 "duration_s": 2.0,
 "frames_expected": 60,
 "delays_frames": [30, 30, 30],
 "output": "demo.mp4",
 "frames_written": 60,
 "audio": true,
 "change": {"mean": 0.04628, "max": 0.05185, "most_change": [{"at": "2.700s", "change": 0.05185}]},
 "mode": "signed",
 "contrast": 0.5,
 "delays": ["1s", "1s", "1s"],
 "align": false,
 "normalize": false,
 "dry_run": false,
 "elapsed_s": 0.29
}
```

What the fields mean:
- **`change`** is the mean absolute difference per frame (0-1). `most_change` lists the five frames that changed most. It is a cheap way to find where something happened in hours of footage.
- **Image-sequence runs** also report the photos found, the frames skipped for lack of a reference, the tolerance used, and an example frame with its references.

`--dry-run` reports the plan without decoding or rendering anything. It is useful for checking that references exist before a long MIT download.

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | done |
| 1 | the run failed (a decoder or encoder error, for example) |
| 2 | bad arguments or input (unknown delay, missing file, no references) |
| 130 | interrupted |

Errors are a single line on stderr.

## Options

| Option | Default | |
| --- | --- | --- |
| `-o, --out` | `<input>_motion.mp4` | video file, or a directory for PNG frames |
| `--delay` | `1s` video, `1f` images | reference delay |
| `--delays R,G,B` | | one delay per channel (chromatic) |
| `--fixed WHEN` | | fixed reference: frame (`0`, `12f`), video time (`2.5s`), or image time (`12:00`, `2026-10-13 12:00`) |
| `--mode` | `signed` | `signed` (grey = unchanged) or `abs` (change on black) |
| `--contrast` | 0.5 signed, 3 abs | gain on the difference |
| `--align`, `--normalize` | `auto` | shift alignment and exposure matching (`auto` = on for images, off for video) |
| `--start`, `--duration` | | video: where to start and how much to render |
| `--no-audio` | | video: drop the soundtrack |
| `--from`, `--to` | | images: time range |
| `--time-from` | `auto` | images: `name`, `exif` or `mtime` |
| `--tolerance` | 1.5 x spacing | images: how far a reference may be from its ideal time |
| `--fps` | 24 | images: output frame rate |
| `--keep-missing` | | images: render frames whose reference is missing |
| `--width`, `--scale` | | output size |
| `--crf`, `--preset` | 18, `medium` | H.264 quality and speed |
| `--preview` | | 5 s of video or 24 images, at most 960 px wide |
| `--dry-run` | | print the plan as JSON, render nothing |
| `-q, --quiet` | | no progress output |

## How it is built

The repository is one Python package:
- **`motion_extraction/__init__.py`** holds the core and the command line. `execute()` takes command-line arguments and returns the summary; the web UI and the MCP server both call it, so validation and defaults are the same everywhere.
- **`web.py`** is the browser UI's server: standard library only, serving `static/`.
- **`mcp.py`** is the MCP server: standard library only, JSON-RPC over stdio.

- **Decoding**: ffmpeg decodes frames and pipes them to numpy. Each delay has its own decoder, seeked to its offset and read in step with the main one. Memory therefore does not grow with the delay: a 10-minute delay on a 4K video needs no more memory than a one-frame delay (the price is one extra decoder per distinct delay).
- **Arithmetic**: one function, `extract()`, does the arithmetic for every mode.
- **Encoding**: ffmpeg encodes the result.
- **Frame accuracy**: on a 30 fps test clip, every output frame matched `128 + 0.5 * (frame[n+30] - frame[n])` to within rounding.

## Changes from version 1

Version 1 (2025) was an interactive script built on MoviePy. It asked its settings one at a time, and always encoded at 24 fps, 2 Mbit/s with the `ultrafast` preset. Its four modes map onto the new flags as follows:

| Version 1 | Now |
| --- | --- |
| Standard motion, delay 1.0 | `--delay 1s` (default) |
| Chromatic motion, 0.5/1.0/1.5 s | `--delays 0.5s,1s,1.5s` |
| Fixed frame comparison, reference at T | `--fixed Ts` |
| Frame difference, amplified 3x | `--mode abs` (contrast 3 is the default for abs) |
| Quality 75% / 50% | `--scale 0.75` / `--scale 0.5` |
| Trim edges | always: the output starts once every reference exists |

Output now keeps the source frame rate and quality, and MoviePy is no longer needed.

## Credits

- **The technique**: Michiel de Boer (Posy), [Motion Extraction](https://www.youtube.com/watch?v=NSS6yAMZF78) (2024); featured on [Colossal](https://www.thisiscolossal.com/2024/01/motion-extraction/).
- **Related**:
  - Martino Trapanotto, [Posy Motion Extraction, part 1](https://martinoshelf.neocities.org/posy-motion-part1), compares OpenCV and ffmpeg (`tblend`, `tmix`) implementations.
  - chigozienri, [cog-posy-motion-extraction](https://github.com/chigozienri/cog-posy-motion-extraction), packages the effect for Replicate.

## License

MIT, see [LICENSE](LICENSE).
