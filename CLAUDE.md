# motion_extraction

Posy-style motion extraction (signed difference against a delayed reference) as a non-interactive CLI for videos and timestamped image sequences. Public GitHub repo yuxiangcheng2002/motion_extraction.

## Layout

- `motion_extraction/__init__.py` - core (`align`, `prepare`, `extract`), delay/time parsing, ffmpeg readers/writer, image sequences (local, `mit:` source), runs, CLI. `execute(argv, progress, cancel)` is the single entry used by CLI, web and MCP; `argv_from(params)` maps parameter dicts to argv so all three share validation.
- `motion_extraction/web.py` + `static/` - browser UI (stdlib server). `motion_extraction/mcp.py` - MCP stdio server (stdlib).
- `docs/make_figure.py` -> `docs/how-it-works.png` (synthetic scene). `docs/web-ui.jpg` - UI screenshot of a synthetic boat video (paths in the fields edited to ~/Movies for the shot).
- `pyproject.toml` - console scripts `motion_extraction`, `motion_extraction_web`, `motion_extraction_mcp`.

## Current goals / open questions

- v2 rewrite done 2026-10-14 (user approved proposals 1, 2, 3, 4, 7: agent-friendly CLI, unified core, ffmpeg streaming, image sequences with time delays, repo cleanup). Not approved: agent skill/AGENTS.md (5), test suite (6).
- 2026-10-14: user asked for two more ways to use it: interact directly in a web UI, and "just ask the agent". User: a skill would not help, it is a tool -> MCP server (user chose MCP over CLI-only, and live in-browser preview over server-rendered previews).
- Possible later: VFR videos are treated as constant rate (avg_frame_rate); frame-accurate only for CFR.

## Key decisions

- 2026-10-14: One operation. out = 128 + contrast * (now - gain * shift(ref)) per channel; abs mode = contrast * |...|. Standard, chromatic, fixed and difference modes of v1 are reference choices (`--delay`, `--delays`, `--fixed`) and `--mode abs`. Default contrast 0.5 = Posy's 50% overlay; abs 3 = v1's amplification.
- Video: one ffmpeg decoder per distinct delay, input-seeked to its offset and read in lockstep, instead of a ring buffer (memory independent of delay) or `tblend`/`tpad`+`blend` filters (cannot do per-frame exposure gain or alignment, and would duplicate the core). Seeks are nudged 0.25 frame early. Output starts at start + longest delay (v1's "trim"). Verified frame-exact on a 30 fps testsrc2 clip (error 0.05 vs +/-1 frame 3.5-6.4).
- Encoding keeps source fps (exact rational), libx264 CRF 18 preset medium, yuv420p, audio copied as AAC from the same range. v1 forced 24 fps / 2000k / ultrafast.
- Images: times from file name (14-digit stamp or YYYY-MM-DD HH.MM.SS), then EXIF; d/w via timedelta on naive local times (same clock), y calendar (29 Feb -> 28). Reference = nearest within tolerance = min(1.5 x median spacing, half the delay); next candidate on read failure. --to without seconds includes the whole minute.
- Align and normalize default on for images, off for video (short delays rarely need them; alignment costs per frame). Alignment = horizontal-gradient correlation on a ~512 px block-mean copy, +/-4 reduced px. Values from earlier measurements on the MIT cameras: still camera within a day; E year refs off by 1 px; W camera re-aimed/zoomed within a year (no shift fits, edge match 0.36).
- `mit:CAM:DATE` reads sailing.mit.edu `/cgi-bin/info` (archive from 2025-04-30), caches indexes (past days only) and photos under ~/.cache/motion_extraction; skips "Snap timeout" JSON captures.
- README figure is synthetic, not MIT photos: the repo is public and MIT's camera images are not licensed for redistribution.
- JSON summary on stdout, progress/errors on stderr, exit 0/1/2/130. `--at WHEN` renders one frame to a PNG (used by the MCP preview tool). A cancelled render deletes its partial video.
- Web UI: the browser computes the preview with the same formula (video: ring buffer of up to 6 s of frames while playing, a second hidden <video> seeked to the reference while paused; photos: server plans references and serves 960 px JPEGs, align shifts from the server). Measured: browser preview vs CLI `--at 2s` frame differ by 0.76/255 mean (decoder colour conversion). Server binds 127.0.0.1, checks Host, requires a per-start token (header or `t=` for media URLs).
- Visual design: the page is mid grey #808080 (the effect's "unchanged" value) so unchanged preview pixels dissolve into the page; raised controls use a lighter top edge / darker bottom edge (the sign of change); Render is the only bright element.
- MCP: tools plan_motion_extraction (dry run), preview_motion_frame (returns a PNG image), run_motion_extraction (progress notifications with a progressToken, notifications/cancelled stops it). Tested with a scripted stdio client; not yet registered in any agent.

## Constraints

- Python 3.9+ (system python is 3.9.6), numpy, Pillow, ffmpeg binary (system or imageio-ffmpeg). pip >= 21.3 for `pip install .` (older pip lacks PEP 621 support).

## Dead ends

- Default tolerance 1.5 x median spacing alone picked a 09:30 photo as the "1h" reference for 12:30 in a sparse set; capped at half the delay.
- `--to 17:45` excluded 17:45:01; end bounds without seconds now pad to the end of the minute.
