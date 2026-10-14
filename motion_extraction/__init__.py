#!/usr/bin/env python3
"""Motion extraction for videos and image sequences, after Posy (Michiel de Boer, 2024).

Posy overlays a delayed, inverted copy of footage on itself at 50% opacity. Whatever stayed the
same cancels to mid grey; only change remains. That overlay is a signed difference,

    out = 0.5 + contrast * (now - then),          contrast 0.5 = Posy's 50% overlay

and the delay selects which changes appear: short delays show fast motion, long ones slow change.
Every variant is the same operation with a different reference:

    --delay D            one delay for all channels (Posy's standard effect)
    --delays R,G,B       one delay per colour channel (Posy's chromatic effect)
    --fixed WHEN         one fixed reference frame (everything that changed since then)
    --mode abs           |now - then| on black instead of signed on grey (loses lighter/darker)

Delays: 12f (frames), 500ms, 1s, 2m, 1h, 1d, 1w, 1y. Image sequences use timestamps from file
names or EXIF, so a delay can be an hour, a day or a year of a timelapse. Optional per-frame
exposure normalisation and shift alignment keep long delays from showing exposure or camera drift.

Input: a video file, a directory or glob of images, or mit:CAMERA:YYYY-MM-DD (the MIT Sailing
Pavilion cameras, one photo a minute since 2025-04-30, fetched and cached on demand).
Output: a video (default) or, when -o names a directory, numbered PNG frames. A JSON summary goes to
stdout; progress and errors go to stderr. Nothing is asked interactively.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

__version__ = '2.0.0'
IMAGE_SUFFIXES = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp'}
DEFAULT_CONTRAST = {'signed': 0.5, 'abs': 3.0}


class UsageError(Exception):
    """Bad arguments or input; exit status 2."""


# ---- core -------------------------------------------------------------------------------------------

def luma(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722


def _block_mean(img: np.ndarray, factor: int) -> np.ndarray:
    if factor <= 1:
        return img
    h, w = img.shape[0] // factor * factor, img.shape[1] // factor * factor
    return img[:h, :w].reshape(h // factor, factor, w // factor, factor).mean(axis=(1, 3))


def align(frame: np.ndarray, ref: np.ndarray, radius: int = 4, work_width: int = 512) -> Tuple[int, int, float]:
    """Integer shift (dx, dy) in full-resolution pixels that lines `ref` up with `frame`, i.e. the
    reference is sampled at (x + dx, y + dy), and the normalised edge correlation at that shift.

    Correlates horizontal-gradient magnitudes (edges, so exposure does not matter) on a block-mean
    reduced copy about `work_width` wide, +/- `radius` reduced pixels. A camera that was re-aimed or
    zoomed cannot be fixed by a shift; its match stays low (about 0.35 vs 0.9 for a still camera).
    """
    factor = max(1, frame.shape[1] // work_width)
    a = _block_mean(luma(frame.astype(np.float32)), factor)
    b = _block_mean(luma(ref.astype(np.float32)), factor)
    ga, gb = np.abs(np.diff(a, axis=1)), np.abs(np.diff(b, axis=1))
    m = radius + 1
    core = ga[m:-m, m:-m]
    h, w = core.shape
    best, shift, match = -1.0, (0, 0), 0.0
    na = float((core * core).sum())
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            other = gb[m + dy:m + dy + h, m + dx:m + dx + w]
            s = float((core * other).sum())
            score = s * (0.995 if (dx or dy) else 1.0)  # prefer no shift unless clearly better
            if score > best:
                best, shift = score, (dx, dy)
                match = s / (np.sqrt(na * float((other * other).sum())) or 1.0)
    return shift[0] * factor, shift[1] * factor, match


def shifted(img: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """img sampled at (x + dx, y + dy), edges repeated."""
    if not dx and not dy:
        return img
    h, w = img.shape[:2]
    return img[np.clip(np.arange(h) + dy, 0, h - 1)][:, np.clip(np.arange(w) + dx, 0, w - 1)]


@dataclass
class Prepared:
    """A reference made ready for one frame: aligned, with per-channel exposure gains."""
    pixels: np.ndarray
    gain: np.ndarray
    shift: Tuple[int, int] = (0, 0)
    match: Optional[float] = None


def prepare(frame: np.ndarray, ref: np.ndarray, do_align: bool, normalize: bool) -> Prepared:
    dx = dy = 0
    match = None
    if do_align:
        dx, dy, match = align(frame, ref)
        ref = shifted(ref, dx, dy)
    gain = np.ones(3, np.float32)
    if normalize:
        fm = frame.reshape(-1, 3).mean(axis=0)
        rm = np.maximum(ref.reshape(-1, 3).mean(axis=0), 1.0)
        gain = np.clip(fm / rm, 0.5, 2.0).astype(np.float32)
    return Prepared(ref, gain, (dx, dy), match)


def extract(frame: np.ndarray, refs: Sequence[Optional[Prepared]], mode: str = 'signed', contrast: float = 0.5) -> Tuple[np.ndarray, float]:
    """The one operation. frame: HxWx3 uint8. refs: one Prepared per channel (R, G, B); the same
    object three times for a single delay. A missing reference (None) leaves its channel at the
    neutral value (mid grey for signed, black for abs). Returns the image and the mean absolute
    change (0-1) over the channels that had a reference."""
    out = np.empty(frame.shape, np.float32)
    x = frame.astype(np.float32)
    change, counted = 0.0, 0
    for c in range(3):
        ref = refs[c]
        if ref is None:
            out[..., c] = 128.0 if mode == 'signed' else 0.0
            continue
        d = x[..., c] - ref.gain[c] * ref.pixels[..., c].astype(np.float32)
        change += float(np.abs(d).mean()) / 255.0
        counted += 1
        out[..., c] = (128.0 + contrast * d) if mode == 'signed' else contrast * np.abs(d)
    return np.clip(out, 0, 255).astype(np.uint8), (change / counted if counted else 0.0)


# ---- delays and times ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Delay:
    text: str
    frames: Optional[int] = None      # set for 'f'
    seconds: Optional[float] = None   # set for ms/s/m/h/d/w
    years: int = 0                    # set for 'y' (calendar)

    def before(self, t: dt.datetime) -> dt.datetime:
        if self.years:
            try:
                return t.replace(year=t.year - self.years)
            except ValueError:  # 29 February
                return t.replace(year=t.year - self.years, day=28)
        return t - dt.timedelta(seconds=self.seconds)


UNITS = {'ms': 0.001, 's': 1, 'sec': 1, 'm': 60, 'min': 60, 'h': 3600, 'd': 86400, 'w': 604800}


def parse_delay(text: str) -> Delay:
    m = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*(f|ms|s|sec|m|min|h|d|w|y)?\s*', text)
    if not m:
        raise UsageError(f'bad delay {text!r}: use e.g. 12f, 500ms, 1s, 2m, 1h, 1d, 1w, 1y')
    value, unit = float(m[1]), m[2] or 's'
    if value <= 0:
        raise UsageError(f'delay must be positive: {text!r}')
    if unit == 'f':
        if value != int(value):
            raise UsageError(f'frame delays are whole numbers: {text!r}')
        return Delay(text, frames=int(value))
    if unit == 'y':
        if value != int(value):
            raise UsageError(f'year delays are whole numbers: {text!r}')
        return Delay(text, years=int(value))
    return Delay(text, seconds=value * UNITS[unit])


def parse_seconds(text: str) -> float:
    if re.fullmatch(r'\s*0+(\.0+)?\s*', text):
        return 0.0
    d = parse_delay(text)
    if d.seconds is None:
        raise UsageError(f'expected a time such as 2.5s or 1m: {text!r}')
    return d.seconds


NAME_STAMPS = [
    re.compile(r'(?<!\d)(\d{4})(\d{2})(\d{2})[_\-T ]?(\d{2})(\d{2})(\d{2})(?!\d)'),   # 20261013123001
    re.compile(r'(\d{4})-(\d{2})-(\d{2})[ _T](\d{2})[:\-.](\d{2})[:\-.](\d{2})'),     # 2026-10-13 12.30.01
]


def time_from_name(name: str) -> Optional[dt.datetime]:
    for pattern in NAME_STAMPS:
        m = pattern.search(name)
        if m:
            try:
                return dt.datetime(*map(int, m.groups()))
            except ValueError:
                continue
    return None


def time_from_exif(path: Path) -> Optional[dt.datetime]:
    from PIL import Image
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            value = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal, DateTime
        return dt.datetime.strptime(str(value).strip(), '%Y:%m:%d %H:%M:%S') if value else None
    except Exception:
        return None


def parse_when(text: str) -> Tuple[Optional[dt.datetime], Optional[dt.time]]:
    """'YYYY-MM-DD HH:MM[:SS]' -> datetime; 'HH:MM[:SS]' -> clock time of day."""
    text = text.strip().replace('T', ' ')
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return dt.datetime.strptime(text, fmt), None
        except ValueError:
            pass
    for fmt in ('%H:%M:%S', '%H:%M'):
        try:
            return None, dt.datetime.strptime(text, fmt).time()
        except ValueError:
            pass
    raise UsageError(f'bad time {text!r}: use HH:MM[:SS] or YYYY-MM-DD HH:MM[:SS]')


# ---- ffmpeg ------------------------------------------------------------------------------------------

def ffmpeg_exe() -> str:
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # optional: bundles an ffmpeg binary
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise UsageError('ffmpeg not found: install it (e.g. brew install ffmpeg) or pip install imageio-ffmpeg')


@dataclass
class VideoInfo:
    width: int
    height: int
    fps: str          # exact rate as ffmpeg writes it, e.g. 30000/1001
    fps_value: float
    duration: float
    has_audio: bool


def probe(path: Path) -> VideoInfo:
    """Width/height after rotation metadata, frame rate, duration, audio presence. Uses ffprobe
    when present, otherwise parses `ffmpeg -i`."""
    if shutil.which('ffprobe'):
        raw = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)],
                             capture_output=True, text=True)
        if raw.returncode:
            raise UsageError(f'cannot read video {path}: {raw.stderr.strip()}')
        info = json.loads(raw.stdout)
        video = next((s for s in info.get('streams', []) if s.get('codec_type') == 'video'), None)
        if not video:
            raise UsageError(f'no video stream in {path}')
        w, h = int(video['width']), int(video['height'])
        rotation = 0
        for side in video.get('side_data_list', []):
            rotation = int(side.get('rotation', rotation) or rotation)
        rotation = int(video.get('tags', {}).get('rotate', rotation) or rotation)
        if abs(rotation) % 180 == 90:  # phones store portrait video as rotated landscape
            w, h = h, w
        rate = video.get('avg_frame_rate') if video.get('avg_frame_rate') not in (None, '0/0') else video.get('r_frame_rate', '25/1')
        num, den = (rate.split('/') + ['1'])[:2]
        duration = float(info.get('format', {}).get('duration') or video.get('duration') or 0)
        has_audio = any(s.get('codec_type') == 'audio' for s in info.get('streams', []))
        return VideoInfo(w, h, rate, float(num) / float(den), duration, has_audio)
    raw = subprocess.run([ffmpeg_exe(), '-hide_banner', '-i', str(path)], capture_output=True, text=True).stderr
    m = re.search(r'Video:.*?(\d{2,5})x(\d{2,5}).*?([\d.]+) (?:fps|tbr)', raw)
    d = re.search(r'Duration: (\d+):(\d+):([\d.]+)', raw)
    if not m:
        raise UsageError(f'cannot read video {path}')
    duration = int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else 0.0
    return VideoInfo(int(m[1]), int(m[2]), m[3], float(m[3]), duration, 'Audio:' in raw)


class FrameReader:
    """Decodes a video from `start` seconds as raw RGB frames of a fixed size (input seeking is
    frame-accurate when transcoding)."""

    def __init__(self, path: Path, start: float, width: int, height: int, duration: Optional[float] = None, frames: Optional[int] = None):
        cmd = [ffmpeg_exe(), '-v', 'error', '-nostdin']
        if start > 0:
            cmd += ['-ss', f'{start:.6f}']
        cmd += ['-i', str(path)]
        if duration is not None:
            cmd += ['-t', f'{duration:.6f}']
        if frames is not None:
            cmd += ['-frames:v', str(frames)]
        cmd += ['-an', '-vf', f'scale={width}:{height}:flags=area', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-']
        self.size = width * height * 3
        self.shape = (height, width, 3)
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def read(self) -> Optional[np.ndarray]:
        buf = self.proc.stdout.read(self.size)
        if len(buf) < self.size:
            return None
        return np.frombuffer(buf, np.uint8).reshape(self.shape)

    def close(self) -> None:
        self.proc.stdout.close()
        self.proc.kill()
        self.proc.wait()


class VideoWriter:
    def __init__(self, out: Path, width: int, height: int, fps: str, crf: int, preset: str,
                 audio_from: Optional[Tuple[Path, float, Optional[float]]] = None):
        cmd = [ffmpeg_exe(), '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}', '-r', fps, '-i', '-']
        if audio_from:
            path, start, duration = audio_from
            cmd += ['-ss', f'{start:.6f}'] + (['-t', f'{duration:.6f}'] if duration is not None else [])
            cmd += ['-i', str(path), '-map', '0:v', '-map', '1:a:0?', '-c:a', 'aac', '-b:a', '192k', '-shortest']
        cmd += ['-c:v', 'libx264', '-crf', str(crf), '-preset', preset, '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(out)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    def write(self, frame: np.ndarray, name: Optional[str] = None) -> None:
        self.proc.stdin.write(np.ascontiguousarray(frame).tobytes())

    def close(self) -> None:
        self.proc.stdin.close()
        err = self.proc.stderr.read().decode(errors='replace')
        if self.proc.wait():
            raise RuntimeError(f'ffmpeg encoder failed: {err.strip()}')


class FrameDirWriter:
    def __init__(self, out: Path):
        out.mkdir(parents=True, exist_ok=True)
        self.out, self.count = out, 0

    def write(self, frame: np.ndarray, name: Optional[str] = None) -> None:
        from PIL import Image
        self.count += 1
        Image.fromarray(frame).save(self.out / (name or f'frame_{self.count:06d}.png'))

    def close(self) -> None:
        pass


# ---- image sequences -----------------------------------------------------------------------------------

MIT_ORIGIN = 'https://sailing.mit.edu'
MIT_SPEC = re.compile(r'mit:(E|SE|SW|W):(\d{4}-\d{2}-\d{2})', re.I)
MIT_PHOTO = re.compile(r'^/img/(E|SE|SW|W)/(\d{8})/(\d{14})\.jpg$')


def cache_dir() -> Path:
    return Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache')) / 'motion_extraction'


@dataclass
class Still:
    """One image of a sequence: a local file, or a MIT photo downloaded on first use."""
    name: str
    time: Optional[dt.datetime]
    path: Optional[Path] = None
    url: Optional[str] = None

    def local(self) -> Path:
        if self.path is None:
            target = cache_dir() / 'mit' / urllib.parse.urlparse(self.url).path.lstrip('/')
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                request = urllib.request.Request(self.url, headers={'User-Agent': f'motion_extraction/{__version__}'})
                with urllib.request.urlopen(request, timeout=30) as response:
                    raw = response.read(16 * 1024 * 1024)
                # Some MIT captures are "Snap timeout" JSON served as image/jpeg.
                if not raw.startswith(b'\xff\xd8'):
                    raise IOError(f'{self.name}: not a JPEG (camera timeout)')
                tmp = target.with_suffix('.part')
                tmp.write_bytes(raw)
                tmp.replace(target)
            self.path = target
        return self.path


def mit_index(camera: str, date: str) -> List[Still]:
    from zoneinfo import ZoneInfo
    day = dt.datetime.strptime(date, '%Y-%m-%d').replace(tzinfo=ZoneInfo('America/New_York'))
    key = cache_dir() / 'mit' / 'index' / f'{camera}-{date}.json'
    today = dt.datetime.now(ZoneInfo('America/New_York')).date()
    if key.exists() and day.date() < today:  # past days are complete; today's index grows
        assets = json.loads(key.read_text())
    else:
        query = urllib.parse.urlencode({'camera': camera, 'type': 'img', 'start': int(day.timestamp()),
                                        'end': int((day + dt.timedelta(days=1)).timestamp()) - 1})
        with urllib.request.urlopen(f'{MIT_ORIGIN}/cgi-bin/info?{query}', timeout=30) as response:
            assets = sorted({a.get('source', '') for a in json.loads(response.read()).get('assets', [])})
        key.parent.mkdir(parents=True, exist_ok=True)
        key.write_text(json.dumps(assets))
    out = []
    for path in assets:
        m = MIT_PHOTO.match(path)
        if m and m[1] == camera:
            out.append(Still(f'{camera}-{m[3]}.jpg', dt.datetime.strptime(m[3], '%Y%m%d%H%M%S'), url=MIT_ORIGIN + path))
    return out


def local_stills(spec: str, time_from: str) -> List[Still]:
    p = Path(spec).expanduser()
    if p.is_dir():
        files = [f for f in p.iterdir() if f.suffix.lower() in IMAGE_SUFFIXES and not f.name.startswith('.')]
    else:
        files = [Path(f) for f in glob.glob(os.path.expanduser(spec)) if Path(f).suffix.lower() in IMAGE_SUFFIXES]
    if not files:
        raise UsageError(f'no images found for {spec!r}')
    stills = []
    for f in files:
        t = None
        if time_from in ('auto', 'name'):
            t = time_from_name(f.name)
        if t is None and time_from in ('auto', 'exif'):
            t = time_from_exif(f)
        if t is None and time_from == 'mtime':
            t = dt.datetime.fromtimestamp(f.stat().st_mtime)
        stills.append(Still(f.name, t, path=f))
    timed = all(s.time for s in stills)
    stills.sort(key=lambda s: (s.time, s.name) if timed else s.name)
    if not timed:
        for s in stills:
            s.time = None  # partial timestamps would mislead; fall back to name order
    return stills


class StillLoader:
    """Decodes stills at the output size, with a small cache (references are often reused)."""

    def __init__(self, size: Optional[Tuple[int, int]] = None, keep: int = 8):
        self.size, self.cache, self.keep = size, OrderedDict(), keep

    def load(self, still: Still) -> np.ndarray:
        if still.name in self.cache:
            self.cache.move_to_end(still.name)
            return self.cache[still.name]
        from PIL import Image
        with Image.open(still.local()) as im:
            im = im.convert('RGB')
            if self.size and im.size != self.size:
                im = im.resize(self.size, Image.LANCZOS)
            arr = np.asarray(im)
        self.cache[still.name] = arr
        while len(self.cache) > self.keep:
            self.cache.popitem(last=False)
        return arr


def candidates(pool: List[Still], i: int, delay: Delay, tolerance: float, limit: int = 3) -> List[Still]:
    """Reference candidates for pool[i], best first."""
    if delay.frames is not None:
        j = i - delay.frames
        return [pool[j]] if j >= 0 else []
    target = pool[i].time
    if target is None:
        raise UsageError(f'delay {delay.text} needs timestamps; use a frame delay (e.g. 1f) or --time-from')
    want = delay.before(target)
    # Never further from the ideal time than half the delay: a "1h" reference 50 min off is not
    # an hour ago. Matters for sparse or irregular sequences.
    tolerance = min(tolerance, 0.5 * (delay.seconds if delay.seconds is not None else delay.years * 365.25 * 86400))
    near = [s for s in pool if s is not pool[i] and abs((s.time - want).total_seconds()) <= tolerance]
    return sorted(near, key=lambda s: abs((s.time - want).total_seconds()))[:limit]


def nearest_fixed(pool: List[Still], when: str) -> Still:
    if re.fullmatch(r'\d+f?', when.strip()):
        k = int(when.strip().rstrip('f'))
        if k >= len(pool):
            raise UsageError(f'--fixed {when}: only {len(pool)} images')
        return pool[k]
    at, clock = parse_when(when)
    if any(s.time is None for s in pool):
        raise UsageError('--fixed with a time needs timestamps; give a frame number instead')
    if clock is not None:
        at = dt.datetime.combine(pool[0].time.date(), clock)
    return min(pool, key=lambda s: abs((s.time - at).total_seconds()))


def filter_range(stills: List[Still], start: Optional[str], end: Optional[str]) -> List[Still]:
    def keep(s: Still, when: Optional[str], after: bool) -> bool:
        if not when:
            return True
        if s.time is None:
            raise UsageError('--from/--to need timestamps')
        at, clock = parse_when(when)
        if not after:
            # An end without seconds includes that whole minute (or day): --to 17:45 keeps 17:45:01.
            pad = dt.timedelta(days=1) - dt.timedelta(microseconds=1) if re.fullmatch(r'\s*\d{4}-\d{2}-\d{2}\s*', when) \
                else dt.timedelta(seconds=59.999999) if not re.search(r'\d:\d{2}:\d{2}', when) else dt.timedelta(0)
            if at is not None:
                at += pad
            else:
                clock = (dt.datetime.combine(dt.date(2000, 1, 1), clock) + pad).time()
        value, bound = (s.time, at) if at is not None else (s.time.time(), clock)
        return value >= bound if after else value <= bound
    return [s for s in stills if keep(s, start, True) and keep(s, end, False)]


def mit_pool(camera: str, targets: List[Still], delays: List[Delay], day: List[Still]) -> List[Still]:
    """The target day plus every other day a reference can fall on (an hour before 00:30 is
    yesterday; 1d, 1w and 1y need their own days; the previous photo of the first may be too)."""
    dates = set()
    for d in delays:
        if d.frames is None:
            for t in (targets[0], targets[-1]):
                dates.add(d.before(t.time).strftime('%Y-%m-%d'))
    if any(d.frames is not None for d in delays) and targets[0] is day[0]:
        dates.add((targets[0].time - dt.timedelta(days=1)).strftime('%Y-%m-%d'))
    pool = {s.name: s for s in day}
    for date in sorted(dates - {targets[0].time.strftime('%Y-%m-%d')}):
        if date >= '2025-04-30':  # the start of MIT's archive
            for s in mit_index(camera, date):
                pool.setdefault(s.name, s)
    return sorted(pool.values(), key=lambda s: s.time)


# ---- runs ---------------------------------------------------------------------------------------------

class Cancelled(Exception):
    """The caller asked the run to stop (web UI, MCP)."""


@dataclass
class Options:
    mode: str
    contrast: float
    delays: List[Delay]          # three (one per channel); empty with fixed
    fixed: Optional[str]
    align: bool
    normalize: bool
    out: Path
    frames_out: bool
    width: Optional[int]
    scale: Optional[float]
    crf: int
    preset: str
    quiet: bool
    dry_run: bool
    preview: bool
    at: Optional[str] = None                                            # render one frame to an image
    progress: Optional[Callable[[int, Optional[int]], None]] = None     # (done, total) after each frame
    cancel: Optional[threading.Event] = None


class Progress:
    def __init__(self, total: Optional[int], opts: Options):
        self.total, self.quiet, self.done, self.last = total, opts.quiet, 0, 0.0
        self.callback, self.cancel = opts.progress, opts.cancel
        self.tty = sys.stderr.isatty()

    def step(self) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled('cancelled')
        self.done += 1
        if self.callback:
            self.callback(self.done, self.total)
        now = time.monotonic()
        if self.quiet or now - self.last < (0.2 if self.tty else 5):
            return
        self.last = now
        text = f'{self.done}/{self.total} frames' if self.total else f'{self.done} frames'
        print(('\r' if self.tty else '') + f'motion_extraction: {text}', end='' if self.tty else '\n', file=sys.stderr, flush=True)

    def finish(self) -> None:
        if not self.quiet and self.tty and self.done:
            print(file=sys.stderr)


def output_size(w: int, h: int, opts: Options) -> Tuple[int, int]:
    if opts.width:
        w, h = opts.width, round(h * opts.width / w)
    elif opts.scale:
        w, h = round(w * opts.scale), round(h * opts.scale)
    if opts.preview:
        f = min(1.0, 960 / w)
        w, h = round(w * f), round(h * f)
    return max(2, w // 2 * 2), max(2, h // 2 * 2)  # even sizes for yuv420p


class ChangeLog:
    """Per-frame change, for the summary: the mean, and when the most change happened."""

    def __init__(self):
        self.values: List[Tuple[float, str]] = []

    def add(self, value: float, label: str) -> None:
        self.values.append((value, label))

    def summary(self) -> Dict:
        if not self.values:
            return {}
        v = np.array([x for x, _ in self.values])
        top = sorted(self.values, reverse=True)[:5]
        return {'mean': round(float(v.mean()), 5), 'max': round(float(v.max()), 5),
                'most_change': [{'at': label, 'change': round(x, 5)} for x, label in top]}


def save_image(path: Path, image: np.ndarray) -> None:
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image).save(path)


def grab_frame(path: Path, t: float, w: int, h: int, fps: float) -> Optional[np.ndarray]:
    reader = FrameReader(path, max(0.0, t - 0.25 / fps) if t > 0 else 0.0, w, h, frames=1)
    try:
        return reader.read()
    finally:
        reader.close()


def fixed_seconds(when: str, fps: float) -> float:
    when = when.strip()
    return int(when.rstrip('f')) / fps if re.fullmatch(r'\d+f?', when) else parse_seconds(when)  # bare integer = frame


def run_video(path: Path, opts: Options, start: float, duration: Optional[float], audio: bool) -> Dict:
    info = probe(path)
    w, h = output_size(info.width, info.height, opts)
    fps = info.fps_value
    channel_frames: List[int] = []
    for d in opts.delays:
        if d.years:
            raise UsageError('year delays need an image sequence with timestamps')
        k = d.frames if d.frames is not None else round(d.seconds * fps)
        if k < 1:
            raise UsageError(f'delay {d.text} is shorter than one frame at {fps:.3f} fps')
        channel_frames.append(k)
    if opts.at is not None:
        return video_frame(path, info, opts, channel_frames, w, h)
    lead = max(channel_frames) if channel_frames else 0
    t0 = start + lead / fps   # output begins where every reference exists
    if opts.preview and duration is None:
        duration = 5.0
    if duration is None and info.duration:
        duration = max(0.0, info.duration - t0)
    if info.duration and t0 >= info.duration:
        raise UsageError(f'delay {lead / fps:.2f}s leaves nothing of a {info.duration:.2f}s video')
    total = int(duration * fps) if duration else None
    plan = {'input': str(path), 'kind': 'video', 'size': [w, h], 'fps': info.fps, 'start_s': round(t0, 3),
            'duration_s': round(duration, 3) if duration else None, 'frames_expected': total,
            'delays_frames': channel_frames or None, 'fixed': opts.fixed}
    if opts.dry_run:
        return plan
    # One decoder per distinct delay, read in lockstep: memory does not grow with the delay.
    nudge = 0.25 / fps  # seek slightly early so float rounding never skips the intended frame
    seek = lambda t: max(0.0, t - nudge) if t > 0 else 0.0
    fixed_ref = None
    readers: Dict[int, FrameReader] = {}
    if opts.fixed is not None:
        fixed_ref = grab_frame(path, fixed_seconds(opts.fixed, fps), w, h, fps)
        if fixed_ref is None:
            raise UsageError(f'--fixed {opts.fixed}: no frame there')
    current = FrameReader(path, seek(t0), w, h, duration)
    for k in sorted(set(channel_frames)):
        readers[k] = FrameReader(path, seek(t0 - k / fps), w, h, duration)
    writer = FrameDirWriter(opts.out) if opts.frames_out else VideoWriter(
        opts.out, w, h, info.fps, opts.crf, opts.preset, (path, t0, duration) if audio and info.has_audio else None)
    progress, log, n = Progress(total, opts), ChangeLog(), 0
    try:
        while True:
            frame = current.read()
            if frame is None:
                break
            if fixed_ref is not None:
                refs = [prepare(frame, fixed_ref, opts.align, opts.normalize)] * 3
            else:
                raw = {k: r.read() for k, r in readers.items()}
                if any(v is None for v in raw.values()):
                    break
                ready = {k: prepare(frame, v, opts.align, opts.normalize) for k, v in raw.items()}
                refs = [ready[k] for k in channel_frames]
            image, change = extract(frame, refs, opts.mode, opts.contrast)
            writer.write(image)
            log.add(change, f'{t0 + n / fps:.3f}s')
            n += 1
            progress.step()
    finally:
        progress.finish()
        current.close()
        for r in readers.values():
            r.close()
        writer.close()
    return {**plan, 'output': str(opts.out), 'frames_written': n,
            'audio': bool(audio and info.has_audio and not opts.frames_out), 'change': log.summary()}


def video_frame(path: Path, info: VideoInfo, opts: Options, channel_frames: List[int], w: int, h: int) -> Dict:
    """One output frame, at video time `opts.at`, saved as an image."""
    fps = info.fps_value
    t = parse_seconds(opts.at)
    lead = max(channel_frames) if channel_frames else 0
    if t + 1e-9 < lead / fps:
        raise UsageError(f'--at {opts.at}: the reference would fall before the start (the delay is {lead / fps:.2f}s)')
    frame = grab_frame(path, t, w, h, fps)
    if frame is None:
        raise UsageError(f'--at {opts.at}: no frame there')
    if opts.fixed is not None:
        ref = grab_frame(path, fixed_seconds(opts.fixed, fps), w, h, fps)
        if ref is None:
            raise UsageError(f'--fixed {opts.fixed}: no frame there')
        refs = [prepare(frame, ref, opts.align, opts.normalize)] * 3
    else:
        ready = {}
        for k in set(channel_frames):
            ref = grab_frame(path, t - k / fps, w, h, fps)
            if ref is None:
                raise UsageError(f'--at {opts.at}: no reference frame {k} frames earlier')
            ready[k] = prepare(frame, ref, opts.align, opts.normalize)
        refs = [ready[k] for k in channel_frames]
    image, change = extract(frame, refs, opts.mode, opts.contrast)
    if not opts.dry_run:
        save_image(opts.out, image)
    return {'input': str(path), 'kind': 'video', 'at_s': round(t, 3), 'size': [w, h], 'output': None if opts.dry_run else str(opts.out),
            'delays_frames': channel_frames or None, 'fixed': opts.fixed, 'change': round(change, 5)}


@dataclass
class SequencePlan:
    jobs: List[Tuple[Still, List[List[Still]]]]   # (frame, reference candidates per channel)
    missing: int
    tolerance: float
    fixed: Optional[Still]


def load_sequence(source: str, start: Optional[str], end: Optional[str], time_from: str, preview: bool,
                  delays: List[Delay]) -> Tuple[List[Still], List[Still]]:
    """(pool, targets): every image references may come from, and the images to render."""
    mit = MIT_SPEC.fullmatch(source)
    if mit:
        camera, date = mit[1].upper(), mit[2]
        every = mit_index(camera, date)
        if not every:
            raise UsageError(f'MIT has no {camera} photos on {date} (the archive starts 2025-04-30)')
    else:
        every = local_stills(source, time_from)
    targets = filter_range(every, start, end)
    if preview:
        targets = targets[:24]
    if not targets:
        raise UsageError('no images in the --from/--to range')
    return (mit_pool(mit[1].upper(), targets, delays, every) if mit else every), targets


def plan_sequence(pool: List[Still], targets: List[Still], delays: List[Delay], fixed_when: Optional[str],
                  tolerance: Optional[float], keep_missing: bool) -> SequencePlan:
    timed = all(s.time for s in pool)
    if tolerance is None:
        # Half again the typical spacing: tolerates a lost photo, never picks a far one.
        gaps = np.diff([s.time.timestamp() for s in pool]) if timed and len(pool) > 1 else np.array([1.0])
        tolerance = max(1.0, 1.5 * float(np.median(gaps)))
    index = {id(s): i for i, s in enumerate(pool)}
    fixed = nearest_fixed(pool, fixed_when) if fixed_when is not None else None
    jobs, missing = [], 0
    for t in targets:
        refs = [[fixed]] * 3 if fixed else [candidates(pool, index[id(t)], d, tolerance) for d in delays]
        if not any(refs) or (not keep_missing and not all(refs)):
            missing += 1
            continue
        jobs.append((t, refs))
    return SequencePlan(jobs, missing, tolerance, fixed)


def still_label(s: Still) -> str:
    return s.time.isoformat(sep=' ') if s.time else s.name


def render_still(frame_still: Still, refs: List[List[Still]], loader: StillLoader, opts: Options,
                 keep_missing: bool) -> Optional[Tuple[np.ndarray, float]]:
    """One frame of a sequence; None if it or a needed reference cannot be read."""
    frame = loader.load(frame_still)
    prepared: Dict[str, Prepared] = {}
    channel: List[Optional[Prepared]] = []
    for cs in refs:
        ref = None
        for c in cs:  # next candidate if one cannot be read (camera timeouts)
            if c.name in prepared:
                ref = prepared[c.name]
                break
            try:
                ref = prepared[c.name] = prepare(frame, loader.load(c), opts.align, opts.normalize)
                break
            except Exception:
                continue
        channel.append(ref)
    if not any(channel) or (not keep_missing and not all(channel)):
        return None
    return extract(frame, channel, opts.mode, opts.contrast)


def pick_job(plan: SequencePlan, when: str) -> Tuple[Still, List[List[Still]]]:
    if not plan.jobs:
        raise UsageError('no frame has a reference')
    if re.fullmatch(r'\s*\d+f?\s*', when):
        k = int(when.strip().rstrip('f'))
        if k >= len(plan.jobs):
            raise UsageError(f'--at {when}: only {len(plan.jobs)} frames')
        return plan.jobs[k]
    at, clock = parse_when(when)
    if any(t.time is None for t, _ in plan.jobs):
        raise UsageError('--at with a time needs timestamps; give a frame number such as 12f')
    if clock is not None:
        at = dt.datetime.combine(plan.jobs[0][0].time.date(), clock)
    return min(plan.jobs, key=lambda j: abs((j[0].time - at).total_seconds()))


def run_stills(pool: List[Still], targets: List[Still], opts: Options, tolerance: Optional[float], fps: str,
               keep_missing: bool, source: str) -> Dict:
    plan = plan_sequence(pool, targets, opts.delays, opts.fixed, tolerance, keep_missing)
    jobs = plan.jobs
    summary = {'input': source, 'kind': 'images', 'images': len(pool), 'targets': len(targets), 'frames_expected': len(jobs),
               'skipped_no_reference': plan.missing, 'tolerance_s': round(plan.tolerance, 1), 'fps': fps,
               'first': still_label(jobs[0][0]) if jobs else None, 'last': still_label(jobs[-1][0]) if jobs else None,
               'fixed': plan.fixed.name if plan.fixed else None,
               'example': {'frame': jobs[0][0].name, 'references': [c[0].name if c else None for c in jobs[0][1]]} if jobs else None}
    if opts.at is not None:
        frame_still, refs = pick_job(plan, opts.at)
        first = StillLoader().load(frame_still)
        loader = StillLoader(output_size(first.shape[1], first.shape[0], opts))
        rendered = render_still(frame_still, refs, loader, opts, keep_missing)
        if rendered is None:
            raise UsageError(f'--at {opts.at}: {frame_still.name} or its reference could not be read')
        if not opts.dry_run:
            save_image(opts.out, rendered[0])
        return {'input': source, 'kind': 'images', 'frame': frame_still.name, 'at': still_label(frame_still),
                'references': [c[0].name if c else None for c in refs], 'size': [rendered[0].shape[1], rendered[0].shape[0]],
                'output': None if opts.dry_run else str(opts.out), 'change': round(rendered[1], 5)}
    if opts.dry_run:
        return summary
    if not jobs:
        raise UsageError(f'no frame has a reference ({plan.missing} skipped); widen --tolerance or check the delay')
    first = StillLoader().load(jobs[0][0])
    w, h = output_size(first.shape[1], first.shape[0], opts)
    loader = StillLoader((w, h))
    writer = FrameDirWriter(opts.out) if opts.frames_out else VideoWriter(opts.out, w, h, fps, opts.crf, opts.preset)
    # Download MIT photos a few frames ahead.
    fetcher = concurrent.futures.ThreadPoolExecutor(4)
    remote, seen = [], set()
    for t, refs in jobs:
        for s in [t] + [cs[0] for cs in refs if cs]:
            if s.path is None and s.name not in seen:
                seen.add(s.name)
                remote.append(s)
    ahead = 0
    progress, log, n, unreadable = Progress(len(jobs), opts), ChangeLog(), 0, 0
    try:
        for j, (t, refs) in enumerate(jobs):
            while ahead < len(remote) and ahead < (j + 6) * 4:
                fetcher.submit(remote[ahead].local)
                ahead += 1
            try:
                rendered = render_still(t, refs, loader, opts, keep_missing)
            except Exception:
                rendered = None
            if rendered is None:
                unreadable += 1
                continue
            writer.write(rendered[0], Path(t.name).stem + '_motion.png')
            log.add(rendered[1], still_label(t))
            n += 1
            progress.step()
    finally:
        progress.finish()
        fetcher.shutdown(wait=False, cancel_futures=True)
        writer.close()
    return {**summary, 'size': [w, h], 'output': str(opts.out), 'frames_written': n, 'skipped_unreadable': unreadable,
            'change': log.summary()}


# ---- command line ------------------------------------------------------------------------------------

class _RaisingParser(argparse.ArgumentParser):
    """For execute(): argument errors become UsageError instead of printing and exiting."""

    def error(self, message):
        raise UsageError(message)


def build_parser(raising: bool = False) -> argparse.ArgumentParser:
    p = (_RaisingParser if raising else argparse.ArgumentParser)(
        prog='motion_extraction',
        description='Posy-style motion extraction: overlay a delayed, inverted copy so only change remains. '
                    'Works on videos and on timestamped image sequences (delays up to years).',
        epilog='examples:\n'
               '  motion_extraction dance.mp4                          1 s delay, Posy look\n'
               '  motion_extraction dance.mp4 --delays 0.2s,0.4s,0.6s  chromatic trails\n'
               '  motion_extraction street.mp4 --fixed 0 --mode abs    what changed since the first frame\n'
               '  motion_extraction timelapse/ --delay 1h --fps 12     each photo vs an hour earlier\n'
               '  motion_extraction mit:E:2026-10-13 --from 12:00 --to 13:00 --delay 1y\n'
               '  motion_extraction clip.mp4 --at 3.2s -o look.png     one frame, to judge settings\n'
               '  motion_extraction clip.mp4 --preview                 5 s at <= 960 px wide\n'
               '  motion_extraction clip.mp4 --dry-run                 plan only, JSON\n'
               '\nalso: motion_extraction_web (browser UI), motion_extraction_mcp (MCP server for agents)\n',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input', help='video file, image directory or glob, or mit:CAMERA:YYYY-MM-DD')
    p.add_argument('-o', '--out', help='output video (.mp4/.mov/.mkv), a directory for PNG frames, or with --at an image (.png/.jpg) (default: next to the input)')
    ref = p.add_mutually_exclusive_group()
    ref.add_argument('--delay', help='reference delay: 12f, 500ms, 1s, 2m, 1h, 1d, 1w, 1y (default: 1s for video, 1f for images)')
    ref.add_argument('--delays', help='three delays R,G,B, one per colour channel (chromatic)')
    ref.add_argument('--fixed', help='fixed reference: frame number (0, 12f), video time (2.5s), or image time (HH:MM, YYYY-MM-DD HH:MM)')
    p.add_argument('--mode', choices=['signed', 'abs'], default='signed', help='signed: grey = unchanged, lighter/darker kept (default); abs: change on black')
    p.add_argument('--contrast', type=float, help="difference gain (default 0.5 for signed = Posy's 50%% overlay; 3 for abs)")
    p.add_argument('--align', choices=['auto', 'on', 'off'], default='auto', help='shift-align each reference (auto: on for images, off for video)')
    p.add_argument('--normalize', choices=['auto', 'on', 'off'], default='auto', help='match reference exposure per channel (auto: on for images, off for video)')
    p.add_argument('--at', metavar='WHEN', help='render only one frame, to an image: video time (3.2s), image time (12:30) or frame number (40f)')
    g = p.add_argument_group('video')
    g.add_argument('--start', default='0', help='start time in the input, e.g. 12s or 1m (default 0)')
    g.add_argument('--duration', help='output length, e.g. 10s')
    g.add_argument('--no-audio', action='store_true', help='drop the input audio')
    g = p.add_argument_group('images')
    g.add_argument('--from', dest='from_', metavar='WHEN', help='first image: HH:MM[:SS] (clock time, any day) or YYYY-MM-DD HH:MM')
    g.add_argument('--to', metavar='WHEN', help='last image, same forms')
    g.add_argument('--time-from', choices=['auto', 'name', 'exif', 'mtime'], default='auto', help='image timestamps (auto: file name, then EXIF)')
    g.add_argument('--tolerance', help='how far a reference may sit from its ideal time (default 1.5 x the median spacing, at most half the delay)')
    g.add_argument('--fps', default='24', help='output frame rate for image sequences (default 24)')
    g.add_argument('--keep-missing', action='store_true', help='render frames with a missing reference (that channel neutral) instead of skipping them')
    g = p.add_argument_group('output')
    g.add_argument('--width', type=int, help='output width in pixels (height follows)')
    g.add_argument('--scale', type=float, help='output scale factor, e.g. 0.5')
    g.add_argument('--crf', type=int, default=18, help='x264 quality, lower is better (default 18)')
    g.add_argument('--preset', default='medium', help='x264 preset (default medium)')
    g.add_argument('--preview', action='store_true', help='quick look: 5 s of video or 24 images, at most 960 px wide')
    g.add_argument('--dry-run', action='store_true', help='print the plan (frames, references found) as JSON and stop')
    g.add_argument('-q', '--quiet', action='store_true', help='no progress on stderr')
    p.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    return p


def default_out(source: str, suffix: str = '_motion.mp4') -> Path:
    m = MIT_SPEC.fullmatch(source)
    if m:
        return Path(f'mit_{m[1].upper()}_{m[2].replace("-", "")}{suffix}')
    p = Path(source.rstrip('/')).expanduser()
    if p.is_file():
        return p.with_name(p.stem + suffix)
    if p.is_dir():
        return p.with_name(p.name + suffix)
    return Path('motion' + suffix)


def is_video_input(source: str) -> bool:
    return not MIT_SPEC.fullmatch(source) and Path(source).expanduser().is_file() and Path(source).suffix.lower() not in IMAGE_SUFFIXES


def execute(argv: Sequence[str], progress: Optional[Callable[[int, Optional[int]], None]] = None,
            cancel: Optional[threading.Event] = None) -> Dict:
    """Run with command-line arguments and return the summary. Raises UsageError for bad input,
    Cancelled when `cancel` is set, other exceptions for failures. Used by the CLI, web UI and MCP."""
    args = build_parser(raising=True).parse_args(list(argv))
    started = time.monotonic()
    source = args.input
    mit = MIT_SPEC.fullmatch(source)
    if not mit and not Path(source).expanduser().exists() and not glob.has_magic(source):
        raise UsageError(f'input not found: {source}' + (' (MIT sources look like mit:E:2026-10-13)' if source.lower().startswith('mit') else ''))
    is_video = is_video_input(source)
    if args.delays:
        delays = [parse_delay(x) for x in args.delays.split(',')]
        if len(delays) != 3:
            raise UsageError('--delays takes three delays: R,G,B')
    elif args.fixed is not None:
        delays = []
    else:
        delays = [parse_delay(args.delay or ('1s' if is_video else '1f'))] * 3
    if args.at is not None:
        tag = re.sub(r'[^0-9A-Za-z.]+', '-', args.at.strip())
        out = Path(args.out).expanduser() if args.out else default_out(source, f'_motion_at_{tag}.png')
        frames_out = False
        if out.suffix.lower() not in ('.png', '.jpg', '.jpeg'):
            raise UsageError(f'with --at the output is an image (.png/.jpg), not {out}')
    else:
        out = Path(args.out).expanduser() if args.out else default_out(source)
        frames_out = bool(args.out) and (args.out.endswith('/') or out.is_dir() or out.suffix == '')
        if not frames_out and out.suffix.lower() not in ('.mp4', '.mov', '.mkv', '.m4v'):
            raise UsageError(f'output {out} is not a video (.mp4/.mov/.mkv) or a directory')
    opts = Options(
        mode=args.mode, contrast=args.contrast if args.contrast is not None else DEFAULT_CONTRAST[args.mode],
        delays=delays, fixed=args.fixed,
        align={'on': True, 'off': False}.get(args.align, not is_video),
        normalize={'on': True, 'off': False}.get(args.normalize, not is_video),
        out=out, frames_out=frames_out, width=args.width, scale=args.scale, crf=args.crf, preset=args.preset,
        quiet=args.quiet, dry_run=args.dry_run, preview=args.preview, at=args.at, progress=progress, cancel=cancel)
    if not args.dry_run and not frames_out:
        out.parent.mkdir(parents=True, exist_ok=True)
    try:
        if is_video:
            result = run_video(Path(source).expanduser(), opts, parse_seconds(args.start),
                               parse_seconds(args.duration) if args.duration else None, not args.no_audio)
        else:
            pool, targets = load_sequence(source, args.from_, args.to, args.time_from, args.preview, delays)
            tolerance = parse_seconds(args.tolerance) if args.tolerance else None
            result = run_stills(pool, targets, opts, tolerance, args.fps, args.keep_missing, source)
    except Cancelled:
        if not frames_out and out.is_file():
            out.unlink()  # a cancelled render leaves no half-written video behind
        raise
    result.update({'mode': opts.mode, 'contrast': opts.contrast, 'delays': [d.text for d in delays] or None,
                   'align': opts.align, 'normalize': opts.normalize, 'dry_run': opts.dry_run,
                   'elapsed_s': round(time.monotonic() - started, 2)})
    return result


# Programmatic parameters (web UI, MCP) -> command-line arguments, so all three share one validation.
PARAMS = {
    'out': '--out', 'delay': '--delay', 'delays': '--delays', 'fixed': '--fixed', 'mode': '--mode', 'contrast': '--contrast',
    'align': '--align', 'normalize': '--normalize', 'at': '--at', 'start': '--start', 'duration': '--duration',
    'no_audio': '--no-audio', 'from': '--from', 'to': '--to', 'time_from': '--time-from', 'tolerance': '--tolerance',
    'fps': '--fps', 'keep_missing': '--keep-missing', 'width': '--width', 'scale': '--scale', 'crf': '--crf',
    'preset': '--preset', 'preview': '--preview', 'dry_run': '--dry-run', 'quiet': '--quiet',
}
FLAGS = {'no_audio', 'keep_missing', 'preview', 'dry_run', 'quiet'}


def argv_from(params: Dict[str, Any]) -> List[str]:
    if not params.get('input'):
        raise UsageError('input is required')
    argv = [str(params['input'])]
    for key, value in params.items():
        if key == 'input' or value is None or value == '':
            continue
        if key not in PARAMS:
            raise UsageError(f'unknown parameter {key!r}')
        if key in FLAGS:
            if value:
                argv.append(PARAMS[key])
            continue
        if key in ('align', 'normalize') and isinstance(value, bool):
            value = 'on' if value else 'off'
        if key == 'delays' and isinstance(value, (list, tuple)):
            value = ','.join(map(str, value))
        argv += [PARAMS[key], str(value)]
    return argv


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    build_parser().parse_args(argv)  # --help, --version and argument errors exit here, as argparse does
    try:
        result = execute(argv)
        print(json.dumps(result, indent=1))
        return 0
    except UsageError as e:
        print(f'motion_extraction: error: {e}', file=sys.stderr)
        return 2
    except (KeyboardInterrupt, Cancelled):
        print('motion_extraction: interrupted', file=sys.stderr)
        return 130
    except Exception as e:  # one clear line for agents and scripts
        print(f'motion_extraction: failed: {type(e).__name__}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
