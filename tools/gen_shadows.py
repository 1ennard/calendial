#!/usr/bin/env python3
"""
Renders the hand shadow bitmaps (watchface/src/main/res/drawable/*_hand_shadow.png).

    python3 tools/gen_shadows.py

A shadow is the hand's own outline (same geometry as the drawn hand, from tools/hands.py),
blurred with a Gaussian and drawn in black at low alpha. WFF can't blur, so this has to be a
bitmap. The image is rendered at the hand's final pixel size plus a 3 sigma transparent margin
and used 1:1 by watchface.xml (no scaling), so the blur stays round and the shadow covers the
hand exactly.

Re-run it whenever you change a hand in tools/hands.py: it writes one bitmap per shadow (one per
hour hand length, one for the minute hand) and removes bitmaps that are no longer used. (gen_watchface.py checks the bitmap sizes
and reminds you if you forget.)

Needs Pillow + numpy (like the emulator tests).
"""

import glob
import os

import numpy as np
from PIL import Image, ImageDraw

from hands import PAD, BLUR, hand_box, path, shadow_file, shadows

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "watchface", "src", "main", "res", "drawable")
SUPERSAMPLE = 8


def gaussian_blur(a, sigma):
    """Separable Gaussian blur of a float array (no scipy)."""
    radius = int(3 * sigma + 0.5)
    xs = np.arange(-radius, radius + 1)
    kernel = np.exp(-xs ** 2 / (2 * sigma ** 2))
    kernel /= kernel.sum()
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius, radius)
        padded = np.pad(a, pad, mode="constant")
        n = a.shape[axis]
        out = np.zeros_like(a)
        for i, weight in enumerate(kernel):
            out += weight * np.take(padded, np.arange(i, i + n), axis=axis)
        a = out
    return a


def render(hand):
    bx, by, width, height = hand_box(hand)
    W, H = int(width + 2 * PAD), int(height + 2 * PAD)
    stroke = hand.stroke

    # Draw the stroked outline at SUPERSAMPLE x, so edges are smooth after the downscale.
    mask_image = Image.new("L", (W * SUPERSAMPLE, H * SUPERSAMPLE), 0)
    draw = ImageDraw.Draw(mask_image)

    def px(v):
        return (v - bx + PAD) * SUPERSAMPLE

    def py(v):
        return (v - by + PAD) * SUPERSAMPLE

    shape = path(hand)
    if shape[0] == "round_rect":
        _, x, y, w, h, r = shape
        # Pillow strokes inward from the given box, so pass the outer edge of the stroke.
        half = stroke / 2
        draw.rounded_rectangle(
            [px(bx + x - half), py(by + y - half), px(bx + x + w + half), py(by + y + h + half)],
            radius=(r + half) * SUPERSAMPLE, outline=255, width=round(stroke * SUPERSAMPLE))
    else:
        _, x1, y1, x2, y2 = shape
        p1, p2 = (px(bx + x1), py(by + y1)), (px(bx + x2), py(by + y2))
        draw.line([p1, p2], fill=255, width=round(stroke * SUPERSAMPLE))
        cap = stroke / 2 * SUPERSAMPLE
        for cx, cy in (p1, p2):  # Pillow's lines have square ends; add round caps.
            draw.ellipse([cx - cap, cy - cap, cx + cap, cy + cap], fill=255)

    coverage = np.asarray(mask_image.resize((W, H), Image.LANCZOS)).astype(np.float32) / 255
    alpha = gaussian_blur(coverage, BLUR) * hand.alpha
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    image.putalpha(Image.fromarray(np.clip(alpha * 255, 0, 255).round().astype(np.uint8)))
    return image


def write(hand, verbose=True):
    os.makedirs(OUT, exist_ok=True)
    image = render(hand)
    target = os.path.join(OUT, shadow_file(hand))
    image.save(target)
    if verbose:
        print(f"wrote {os.path.relpath(target, ROOT)} ({image.width}x{image.height})")
    return target


def write_all(verbose=True):
    written = {write(hand, verbose) for hand in shadows()}
    for stale in set(glob.glob(os.path.join(OUT, "*_shadow.png"))) - written:
        os.remove(stale)
        if verbose:
            print(f"removed {os.path.relpath(stale, ROOT)}")


if __name__ == "__main__":
    write_all()
