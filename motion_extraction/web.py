"""Local web UI: open a video, a folder of photos or an MIT camera day, tune the effect while
watching a live preview in the browser, then render at full quality with the same core as the CLI.

    python3 -m motion_extraction.web [--port 8770] [--no-open]

The browser computes the preview (the same signed difference, at up to 960 px); the server lists
files, serves media, plans image sequences, aligns references and runs renders. It listens on
127.0.0.1 only. Every API call carries a token that is generated at start and embedded in the
page, and the Host header must be the local address, so other web pages cannot drive it.
"""
from __future__ import annotations

import argparse
import io
import json
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from . import (IMAGE_SUFFIXES, MIT_SPEC, Cancelled, Still, StillLoader, UsageError, __version__, align, argv_from,
               default_out, execute, is_video_input, load_sequence, parse_delay, parse_seconds, plan_sequence, probe,
               still_label)

STATIC = Path(__file__).with_name('static')
VIDEO_SUFFIXES = {'.mp4', '.mov', '.m4v', '.mkv', '.webm', '.avi', '.mts', '.m2ts'}
BROWSER_PLAYABLE = {'.mp4', '.mov', '.m4v', '.webm'}
TOKEN = secrets.token_urlsafe(18)
LOCK = threading.Lock()


class Store:
    """Image sequences seen this session (stills by name), preview images, alignments, render jobs."""

    def __init__(self):
        self.stills: Dict[str, Dict[str, Still]] = {}        # input -> name -> Still
        self.previews: 'OrderedDict[tuple, bytes]' = OrderedDict()
        self.arrays: 'OrderedDict[tuple, np.ndarray]' = OrderedDict()
        self.pairs: Dict[tuple, dict] = {}
        self.jobs: Dict[str, dict] = {}

    def remember(self, source: str, stills: List[Still]) -> None:
        with LOCK:
            known = self.stills.setdefault(source, {})
            for s in stills:
                known.setdefault(s.name, s)

    def still(self, source: str, name: str) -> Still:
        with LOCK:
            s = self.stills.get(source, {}).get(name)
        if s is None:
            raise UsageError(f'unknown image {name!r}; plan the sequence first')
        return s

    def array(self, source: str, name: str, width: int) -> np.ndarray:
        key = (source, name, width)
        with LOCK:
            if key in self.arrays:
                self.arrays.move_to_end(key)
                return self.arrays[key]
        from PIL import Image
        with Image.open(self.still(source, name).local()) as im:
            im = im.convert('RGB')
            height = max(2, round(im.height * width / im.width))
            arr = np.asarray(im.resize((width, height), Image.BILINEAR))
        with LOCK:
            self.arrays[key] = arr
            while len(self.arrays) > 48:
                self.arrays.popitem(last=False)
        return arr

    def preview(self, source: str, name: str, width: int) -> bytes:
        key = (source, name, width)
        with LOCK:
            if key in self.previews:
                self.previews.move_to_end(key)
                return self.previews[key]
        from PIL import Image
        buf = io.BytesIO()
        Image.fromarray(self.array(source, name, width)).save(buf, 'JPEG', quality=90)
        data = buf.getvalue()
        with LOCK:
            self.previews[key] = data
            while len(self.previews) > 400:
                self.previews.popitem(last=False)
        return data


STORE = Store()


def open_source(source: str, time_from: str) -> dict:
    source = source.strip()
    if not MIT_SPEC.fullmatch(source) and not Path(source).expanduser().exists():
        raise UsageError(f'not found: {source}')
    if is_video_input(source):
        path = Path(source).expanduser().resolve()
        info = probe(path)
        return {'kind': 'video', 'input': str(path), 'name': path.name, 'width': info.width, 'height': info.height,
                'fps': info.fps_value, 'fps_text': info.fps, 'duration': info.duration, 'has_audio': info.has_audio,
                'url': media_url(path), 'playable': path.suffix.lower() in BROWSER_PLAYABLE,
                'default_out': str(default_out(str(path)))}
    if not MIT_SPEC.fullmatch(source):
        source = str(Path(source).expanduser().resolve())
    pool, targets = load_sequence(source, None, None, time_from, False, [parse_delay('1f')])
    STORE.remember(source, pool)
    timed = all(s.time for s in targets)
    return {'kind': 'images', 'input': source, 'name': Path(source).name if not MIT_SPEC.fullmatch(source) else source,
            'count': len(targets), 'timed': timed, 'first': still_label(targets[0]), 'last': still_label(targets[-1]),
            'default_out': str(default_out(source).resolve() if not MIT_SPEC.fullmatch(source) else Path.home() / 'Movies' / default_out(source))}


def plan_images(params: dict) -> dict:
    source = params['input']
    fixed = params.get('fixed') or None
    delays = [] if fixed else ([parse_delay(x) for x in params['delays']] if params.get('delays') else [parse_delay(params.get('delay') or '1f')] * 3)
    if len(delays) not in (0, 3):
        raise UsageError('per-channel delays take three values')
    pool, targets = load_sequence(source, params.get('from') or None, params.get('to') or None,
                                  params.get('time_from') or 'auto', False, delays)
    STORE.remember(source, pool)
    tolerance = parse_seconds(params['tolerance']) if params.get('tolerance') else None
    plan = plan_sequence(pool, targets, delays, fixed, tolerance, bool(params.get('keep_missing')))
    index = {id(s): i for i, s in enumerate(pool)}
    frames = [{'name': t.name, 'label': still_label(t), 'index': index[id(t)], 'refs': [cs[0].name if cs else None for cs in refs]}
              for t, refs in plan.jobs]
    return {'frames': frames, 'targets': len(targets), 'missing': plan.missing, 'tolerance_s': round(plan.tolerance, 1)}


def pair(source: str, frame: str, ref: str, width: int) -> dict:
    key = (source, frame, ref, width)
    if key not in STORE.pairs:
        dx, dy, match = align(STORE.array(source, frame, width), STORE.array(source, ref, width))
        STORE.pairs[key] = {'dx': dx, 'dy': dy, 'match': round(float(match), 3)}
    return STORE.pairs[key]


def start_render(params: dict) -> str:
    params = {k: v for k, v in params.items() if v not in (None, '')}
    params['quiet'] = True
    argv = argv_from(params)
    job_id = secrets.token_hex(4)
    job = {'id': job_id, 'state': 'running', 'done': 0, 'total': None, 'result': None, 'error': None,
           'argv': argv, 'cancel': threading.Event(), 'started': time.time()}

    def progress(done, total):
        job['done'], job['total'] = done, total

    def run():
        try:
            result = execute(argv, progress, job['cancel'])
            if result.get('output'):
                out = Path(result['output'])
                if out.is_file():
                    result['url'] = media_url(out.resolve())
            job.update(state='done', result=result)
        except Cancelled:
            job.update(state='cancelled')
        except UsageError as e:
            job.update(state='failed', error=str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            job.update(state='failed', error=f'{type(e).__name__}: {e}')

    STORE.jobs[job_id] = job
    threading.Thread(target=run, daemon=True).start()
    return job_id


def media_url(path: Path) -> str:
    return '/api/media?' + urllib.parse.urlencode({'path': str(path), 't': TOKEN})


def browse(path: Optional[str]) -> dict:
    base = Path(path).expanduser() if path else Path.home()
    if base.is_file():
        base = base.parent
    base = base.resolve()
    if not base.is_dir():
        raise UsageError(f'not a folder: {base}')
    entries = []
    try:
        items = sorted(os.scandir(base), key=lambda e: e.name.lower())
    except PermissionError:
        raise UsageError(f'no permission to read {base}')
    for e in items:
        if e.name.startswith('.'):
            continue
        suffix = Path(e.name).suffix.lower()
        try:
            if e.is_dir():
                images = 0
                try:
                    with os.scandir(e.path) as it:
                        for k, f in enumerate(it):
                            if k > 5000:
                                break
                            images += Path(f.name).suffix.lower() in IMAGE_SUFFIXES
                except OSError:
                    pass
                entries.append({'name': e.name, 'path': e.path, 'kind': 'dir', 'images': images})
            elif suffix in VIDEO_SUFFIXES:
                entries.append({'name': e.name, 'path': e.path, 'kind': 'video', 'size': e.stat().st_size})
            elif suffix in IMAGE_SUFFIXES:
                entries.append({'name': e.name, 'path': e.path, 'kind': 'image'})
        except OSError:
            continue
    images = sum(1 for e in entries if e['kind'] == 'image')
    return {'path': str(base), 'parent': str(base.parent) if base.parent != base else None, 'home': str(Path.home()),
            'entries': [e for e in entries if e['kind'] != 'image'], 'images_here': images}


class Handler(BaseHTTPRequestHandler):
    server_version = f'motion_extraction/{__version__}'

    def log_message(self, fmt, *args):  # quiet: one line per error only
        if args and str(args[1]).startswith(('4', '5')):
            sys.stderr.write('%s %s\n' % (self.command, fmt % args))

    # ---- plumbing
    def allowed_host(self) -> bool:
        host = (self.headers.get('Host') or '').split(':')[0]
        return host in ('127.0.0.1', 'localhost')

    def authorised(self, query: dict) -> bool:
        return secrets.compare_digest(self.headers.get('X-Token') or query.get('t', [''])[0], TOKEN)

    def send_json(self, value, status=200):
        raw = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(raw)

    def body(self) -> dict:
        length = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(length) or b'{}') if length else {}

    def guard(self, fn):
        try:
            return fn()
        except UsageError as e:
            return self.send_json({'error': str(e)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            return None
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self.send_json({'error': f'{type(e).__name__}: {e}'}, 500)

    # ---- routes
    def do_GET(self):
        if not self.allowed_host():
            return self.send_error(403)
        url = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(url.query)
        if url.path in ('/', '/index.html'):
            raw = (STATIC / 'index.html').read_text().replace('{{TOKEN}}', TOKEN).replace('{{VERSION}}', __version__).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            return self.wfile.write(raw)
        if url.path.startswith('/static/'):
            target = (STATIC / url.path[len('/static/'):]).resolve()
            if STATIC.resolve() not in target.parents or not target.is_file():
                return self.send_error(404)
            return self.send_file(target)
        if not url.path.startswith('/api/'):
            return self.send_error(404)
        if not self.authorised(q):
            return self.send_json({'error': 'missing or wrong token'}, 403)
        arg = lambda name, default=None: q.get(name, [default])[0]
        if url.path == '/api/browse':
            return self.guard(lambda: self.send_json(browse(arg('path'))))
        if url.path == '/api/media':
            return self.guard(lambda: self.send_media(Path(arg('path', ''))))
        if url.path == '/api/still':
            def still():
                data = STORE.preview(arg('input'), arg('name'), int(arg('w', '960')))
                self.send_response(200)
                self.send_header('Content-Type', 'image/jpeg')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'private, max-age=3600')
                self.end_headers()
                self.wfile.write(data)
            return self.guard(still)
        if url.path == '/api/pair':
            return self.guard(lambda: self.send_json(pair(arg('input'), arg('frame'), arg('ref'), int(arg('w', '960')))))
        m = re.fullmatch(r'/api/jobs/([0-9a-f]+)', url.path)
        if m:
            job = STORE.jobs.get(m[1])
            if not job:
                return self.send_json({'error': 'no such job'}, 404)
            return self.send_json({k: v for k, v in job.items() if k != 'cancel'})
        return self.send_error(404)

    def do_POST(self):
        if not self.allowed_host():
            return self.send_error(403)
        url = urllib.parse.urlsplit(self.path)
        if not self.authorised({}):
            return self.send_json({'error': 'missing or wrong token'}, 403)
        if url.path == '/api/open':
            return self.guard(lambda: (lambda b: self.send_json(open_source(b.get('input', ''), b.get('time_from') or 'auto')))(self.body()))
        if url.path == '/api/plan':
            return self.guard(lambda: self.send_json(plan_images(self.body())))
        if url.path == '/api/render':
            return self.guard(lambda: self.send_json({'job': start_render(self.body())}))
        m = re.fullmatch(r'/api/jobs/([0-9a-f]+)/cancel', url.path)
        if m and m[1] in STORE.jobs:
            STORE.jobs[m[1]]['cancel'].set()
            return self.send_json({'ok': True})
        return self.send_error(404)

    def send_file(self, path: Path):
        data = path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(data)

    def send_media(self, path: Path):
        """Video and image files with HTTP range support (needed for seeking in <video>)."""
        path = path.expanduser()
        if path.suffix.lower() not in VIDEO_SUFFIXES | IMAGE_SUFFIXES or not path.is_file():
            raise UsageError('not a media file')
        size = path.stat().st_size
        start, end = 0, size - 1
        m = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
        if m and (m[1] or m[2]):
            if m[1]:
                start, end = int(m[1]), int(m[2]) if m[2] else size - 1
            else:
                start, end = max(0, size - int(m[2])), size - 1
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        else:
            self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(end - start + 1))
        self.end_headers()
        with open(path, 'rb') as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='motion_extraction_web', description='Local web UI for motion_extraction.')
    p.add_argument('--port', type=int, default=8770, help='port on 127.0.0.1 (default 8770; 0 = any free port)')
    p.add_argument('--no-open', action='store_true', help='do not open a browser')
    args = p.parse_args(argv)
    if not shutil.which('ffmpeg'):
        try:
            import imageio_ffmpeg  # noqa: F401
        except ImportError:
            print('motion_extraction_web: ffmpeg not found; video preview works, rendering will not', file=sys.stderr)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.daemon_threads = True
    url = f'http://127.0.0.1:{server.server_port}/'
    print(f'motion_extraction web UI: {url}', file=sys.stderr, flush=True)
    if not args.no_open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
