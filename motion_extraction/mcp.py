"""MCP server (stdio) so an agent can use motion_extraction as a tool.

    python3 -m motion_extraction.mcp          (or the motion_extraction_mcp command)

Tools:
  plan_motion_extraction     what a run would do: frames, references found, output size (no rendering)
  preview_motion_frame       render one frame and return it as an image, to judge settings
  run_motion_extraction      render the whole output; returns the JSON summary

All three take the same parameters as the command line. Paths should be absolute. Long renders send
progress notifications when the client provides a progress token, and stop on cancellation.
Standard library only: newline-delimited JSON-RPC 2.0 on stdin/stdout; logs go to stderr.
"""
from __future__ import annotations

import base64
import json
import sys
import tempfile
import threading
import traceback
from pathlib import Path
from typing import Any, Dict, Optional

from . import Cancelled, UsageError, __version__, argv_from, execute

PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
WRITE = threading.Lock()
RUNNING: Dict[Any, threading.Event] = {}

PARAMETERS = {
    'input': {'type': 'string', 'description': 'Absolute path to a video file or a folder of timestamped photos, a quoted glob such as /photos/*.jpg, or mit:CAMERA:YYYY-MM-DD for the MIT Sailing Pavilion cameras (E, SE, SW, W; one photo a minute since 2025-04-30).'},
    'out': {'type': 'string', 'description': 'Absolute output path: .mp4/.mov/.mkv for a video, a folder (ending in /) for PNG frames. Default: next to the input, <name>_motion.mp4.'},
    'delay': {'type': 'string', 'description': 'Reference delay: frames (12f), ms, s, m, h, d, w or y (calendar years). Default 1s for video, 1f (previous photo) for photos. Short delays show fast motion; long delays show slow change (hours: shadows; days: weather; years: seasons; photos only).'},
    'delays': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 3, 'maxItems': 3, 'description': 'Chromatic: one delay per colour channel [R, G, B], e.g. ["0.2s", "0.4s", "0.6s"]. Instead of delay.'},
    'fixed': {'type': 'string', 'description': 'Compare every frame with one fixed reference instead of a delay: frame number (0, 12f), video time (2.5s) or photo time (12:00, 2026-10-13 12:00).'},
    'mode': {'type': 'string', 'enum': ['signed', 'abs'], 'description': 'signed (default): mid grey = unchanged, lighter/darker kept (Posy\'s look). abs: change as brightness on black.'},
    'contrast': {'type': 'number', 'description': 'Gain on the difference. Default 0.5 for signed (exactly Posy\'s 50% overlay), 3 for abs. Raise to bring out faint change.'},
    'align': {'type': 'boolean', 'description': 'Shift-align each reference to the frame (camera drift). Default: true for photos, false for video.'},
    'normalize': {'type': 'boolean', 'description': 'Match the reference\'s exposure per channel. Default: true for photos, false for video.'},
    'start': {'type': 'string', 'description': 'Video: where to start, e.g. 12s or 1m.'},
    'duration': {'type': 'string', 'description': 'Video: how much to render, e.g. 10s.'},
    'no_audio': {'type': 'boolean', 'description': 'Video: drop the soundtrack.'},
    'from': {'type': 'string', 'description': 'Photos: first photo, HH:MM (any day) or YYYY-MM-DD HH:MM.'},
    'to': {'type': 'string', 'description': 'Photos: last photo, same forms; without seconds the whole minute is included.'},
    'time_from': {'type': 'string', 'enum': ['auto', 'name', 'exif', 'mtime'], 'description': 'Photos: where timestamps come from (default auto: file name, then EXIF).'},
    'tolerance': {'type': 'string', 'description': 'Photos: how far a reference may be from its ideal time, e.g. 5m (default 1.5x the usual spacing, at most half the delay).'},
    'fps': {'type': 'string', 'description': 'Photos: output frame rate (default 24).'},
    'keep_missing': {'type': 'boolean', 'description': 'Photos: render frames without a reference (that channel neutral) instead of skipping them.'},
    'width': {'type': 'integer', 'description': 'Output width in pixels.'},
    'scale': {'type': 'number', 'description': 'Output scale factor, e.g. 0.5.'},
    'crf': {'type': 'integer', 'description': 'H.264 quality, lower is better (default 18).'},
    'preset': {'type': 'string', 'description': 'x264 preset (default medium).'},
    'preview': {'type': 'boolean', 'description': 'Quick look: only 5 s of video or 24 photos, at most 960 px wide.'},
}


def schema(*extra_required: str, include=None, exclude=()) -> dict:
    props = {k: v for k, v in PARAMETERS.items() if (include is None or k in include) and k not in exclude}
    return {'type': 'object', 'properties': props, 'required': ['input', *extra_required], 'additionalProperties': False}


AT = {'type': 'string', 'description': 'Which frame: video time (3.2s), photo time (12:30 or 2026-10-13 12:30) or output frame number (40f).'}

TOOLS = [
    {'name': 'plan_motion_extraction',
     'title': 'Plan a motion extraction',
     'description': 'Check a motion-extraction run without rendering: input kind, size, frame rate, how many frames, '
                    'which reference each photo would use and how many have none, and the output path. Use it before a '
                    'long render or an MIT download. Same parameters as run_motion_extraction.',
     'inputSchema': schema(exclude=('preview',)),
     'annotations': {'readOnlyHint': True, 'openWorldHint': True}},
    {'name': 'preview_motion_frame',
     'title': 'Preview one frame',
     'description': 'Render a single frame of the effect and return it as an image (at most `width` px, default 960), '
                    'so you can see whether the delay, mode and contrast show what the user wants before rendering the '
                    'whole thing. Motion extraction (after Posy): the frame minus a delayed copy, on mid grey; grey = '
                    'unchanged, lighter/darker = changed. Also saves the PNG (to `out`, or a temporary file).',
     'inputSchema': {**schema('at', exclude=('preview', 'start', 'duration', 'no_audio', 'fps', 'crf', 'preset', 'from', 'to')),
                     'properties': {**schema(exclude=('preview', 'start', 'duration', 'no_audio', 'fps', 'crf', 'preset', 'from', 'to'))['properties'], 'at': AT}},
     'annotations': {'readOnlyHint': False, 'openWorldHint': True}},
    {'name': 'run_motion_extraction',
     'title': 'Run motion extraction',
     'description': 'Render the motion-extraction video (or PNG frames) for a video or a timestamped photo sequence, '
                    'after Posy\'s technique: overlay a delayed, inverted copy so only change remains. Returns a JSON '
                    'summary: output path, frames written, and per-frame change with the five moments of most change. '
                    'Writes files; renders of long or 4K inputs take minutes.',
     'inputSchema': schema(),
     'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': True}},
]


def send(message: dict) -> None:
    with WRITE:
        sys.stdout.write(json.dumps(message) + '\n')
        sys.stdout.flush()


def result(request_id, value) -> None:
    send({'jsonrpc': '2.0', 'id': request_id, 'result': value})


def error(request_id, code: int, message: str) -> None:
    send({'jsonrpc': '2.0', 'id': request_id, 'error': {'code': code, 'message': message}})


def text(value: Any, is_error: bool = False, extra: Optional[list] = None) -> dict:
    content = [{'type': 'text', 'text': value if isinstance(value, str) else json.dumps(value, indent=1)}] + (extra or [])
    out = {'content': content, 'isError': is_error}
    if isinstance(value, dict):
        out['structuredContent'] = value
    return out


def call_tool(request_id, name: str, args: dict, progress_token) -> dict:
    args = dict(args or {})
    cancel = threading.Event()
    RUNNING[request_id] = cancel

    def progress(done, total):
        if progress_token is not None and (done % 10 == 0 or done == total):
            send({'jsonrpc': '2.0', 'method': 'notifications/progress',
                  'params': {'progressToken': progress_token, 'progress': done, **({'total': total} if total else {})}})

    try:
        if name == 'plan_motion_extraction':
            return text(execute(argv_from({**args, 'dry_run': True, 'quiet': True})))
        if name == 'preview_motion_frame':
            args.setdefault('width', 960)
            if not args.get('out'):
                args['out'] = str(Path(tempfile.mkdtemp(prefix='motion_extraction_')) / 'frame.png')
            summary = execute(argv_from({**args, 'quiet': True}))
            data = base64.b64encode(Path(summary['output']).read_bytes()).decode()
            return text(summary, extra=[{'type': 'image', 'data': data, 'mimeType': 'image/png'}])
        if name == 'run_motion_extraction':
            return text(execute(argv_from({**args, 'quiet': True}), progress, cancel))
        raise UsageError(f'unknown tool {name!r}')
    except UsageError as e:
        return text(f'motion_extraction: {e}', is_error=True)
    except Cancelled:
        return text('motion_extraction: cancelled', is_error=True)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)
        return text(f'motion_extraction failed: {type(e).__name__}: {e}', is_error=True)
    finally:
        RUNNING.pop(request_id, None)


def handle(message: dict) -> None:
    method, request_id, params = message.get('method'), message.get('id'), message.get('params') or {}
    if method is None:      # a response to us; we send no requests
        return
    if request_id is None:  # notification
        if method == 'notifications/cancelled':
            event = RUNNING.get(params.get('requestId'))
            if event:
                event.set()
        return
    if method == 'initialize':
        asked = params.get('protocolVersion')
        return result(request_id, {
            'protocolVersion': asked if asked in PROTOCOLS else PROTOCOLS[0],
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': {'name': 'motion_extraction', 'title': 'Motion extraction', 'version': __version__},
            'instructions': 'Motion extraction after Posy: compare each frame with a delayed copy so only change remains '
                            '(grey = unchanged). Use preview_motion_frame to show the user a frame and settle the delay '
                            'and contrast, plan_motion_extraction to check references, then run_motion_extraction.'})
    if method == 'ping':
        return result(request_id, {})
    if method == 'tools/list':
        return result(request_id, {'tools': TOOLS})
    if method == 'tools/call':
        token = (params.get('_meta') or {}).get('progressToken')
        threading.Thread(target=lambda: result(request_id, call_tool(request_id, params.get('name'), params.get('arguments'), token)),
                         daemon=True).start()
        return
    if method in ('resources/list', 'prompts/list'):
        return result(request_id, {method.split('/')[0]: []})
    return error(request_id, -32601, f'method not found: {method}')


def main() -> int:
    print(f'motion_extraction MCP server {__version__} on stdio', file=sys.stderr, flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            error(None, -32700, 'parse error')
            continue
        try:
            handle(message)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc(file=sys.stderr)
            if message.get('id') is not None:
                error(message['id'], -32603, f'{type(e).__name__}: {e}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
