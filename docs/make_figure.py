#!/usr/bin/env python3
"""Renders docs/how-it-works.png: a small synthetic scene run through motion_extraction.extract().

Scene: a still dock with posts, a dark boat sailing right, a white ball rising, and a window
light switching on. Panels: now, then (delayed), signed (Posy), abs, chromatic, fixed.
Run from the repository root: python3 docs/make_figure.py
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import motion_extraction as me  # noqa: E402

W, H = 360, 216


def scene(t: float) -> np.ndarray:
    """t in seconds; the boat moves 40 px/s, the ball rises 25 px/s, the window lights up at t=1.5."""
    img = Image.new('RGB', (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):  # sky to water gradient
        c = (150 - y // 4, 175 - y // 5, 200 - y // 6) if y < 110 else (70, 100 - (y - 110) // 6, 120 - (y - 110) // 5)
        d.line([(0, y), (W, y)], fill=c)
    d.rectangle([250, 40, 330, 110], fill=(120, 95, 80))                       # boathouse
    d.rectangle([272, 60, 290, 80], fill=(250, 220, 140) if t >= 1.5 else (40, 40, 50))  # its window
    for x in range(20, 240, 34):
        d.rectangle([x, 95, x + 5, 160], fill=(60, 50, 45))                     # dock posts
    d.rectangle([0, 150, 250, 162], fill=(110, 90, 70))                         # dock
    bx = 30 + 40 * t
    d.polygon([(bx, 128), (bx + 60, 128), (bx + 50, 142), (bx + 8, 142)], fill=(30, 30, 35))  # hull
    d.polygon([(bx + 28, 70), (bx + 28, 126), (bx + 58, 126)], fill=(235, 235, 230))         # sail
    by = 195 - 25 * t
    d.ellipse([170, by - 9, 188, by + 9], fill=(245, 245, 245))                 # ball
    return np.asarray(img)


def run(frame, ref, mode='signed', contrast=0.5):
    prepared = me.prepare(frame, ref, do_align=False, normalize=False)
    return me.extract(frame, [prepared] * 3, mode, contrast)[0]


now, then = scene(2.0), scene(1.0)
chromatic = me.extract(now, [me.prepare(now, scene(2.0 - d), False, False) for d in (0.3, 0.7, 1.4)], 'signed', 0.5)[0]
panels = [
    (now, 'now'),
    (then, 'then (1 s earlier)'),
    (run(now, then), 'signed: 0.5 + 0.5 (now - then)'),
    (run(now, then, 'abs', 1.5), 'abs: |now - then|'),
    (chromatic, 'chromatic: R 0.3 s, G 0.7 s, B 1.4 s'),
    (run(now, scene(0.0)), 'fixed: now vs the first frame'),
]
pad, label, cols = 8, 22, 3
rows = (len(panels) + cols - 1) // cols
sheet = Image.new('RGB', (cols * (W + pad) + pad, rows * (H + label + pad) + pad), (250, 250, 248))
draw = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype('Helvetica.ttc', 13)
except OSError:
    font = ImageFont.load_default()
for k, (img, text) in enumerate(panels):
    x, y = pad + (k % cols) * (W + pad), pad + (k // cols) * (H + label + pad)
    sheet.paste(Image.fromarray(img), (x, y))
    draw.text((x, y + H + 5), text, fill=(40, 40, 40), font=font)
out = Path(__file__).with_name('how-it-works.png')
sheet.save(out, optimize=True)
print(out)
