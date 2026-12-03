"""
Measuring the face on a screenshot, for run_scenarios.py's pixel checks: positions in px of the 450 px
face, scaled to the screenshot; colors as the face draws them; the hands where they stand at a device
time (they move on the full minute).
"""

import math
import os
import sys
from datetime import timedelta

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "tools"))
from gen_watchface import DIAL_RADIUS, hour_angle  # noqa: E402

# Face geometry (450 canvas): the event ring's centre line, the text rows.
# Face geometry (450 canvas): event ring radius 176, label/title box, date row.
CANVAS = 450
RING_R = 176
TEXT_BOX = (70, 134, 380, 208)
LABEL_BOX = (70, 140, 380, 166)  # the time string's ink, not the title's
TITLE_LOWER_BOX = (70, 174, 380, 206)
DATE_BOX = (90, 90, 360, 138)  # the date's ink; no arc or dial number reaches in

THEME = (0xDD, 0xB6, 0xF2)  # default "lavender"
GRAY, GRAY_ALPHA = 0xA0, 0x99 / 255
COLORS = {
    "black": (0, 0, 0),
    "theme": THEME,
    "gray": tuple(round(GRAY * GRAY_ALPHA) for _ in range(3)),
    "gray_on_theme": tuple(round(GRAY * GRAY_ALPHA + c * (1 - GRAY_ALPHA)) for c in THEME),
    "double_gray": tuple(round(GRAY * GRAY_ALPHA * (2 - GRAY_ALPHA)) for _ in range(3)),
}


# ---------------------------------------------------------------------------- the hands

def hand_angles(t):
    """Hour and minute hand angles at device time t; like the face, they move on the full minute."""
    return ((t.hour * 60 + t.minute) / 4 + 180) % 360, t.minute * 6


def apart(a, b, degrees):
    return min(abs(a - b) % 360, 360 - abs(a - b) % 360) >= degrees


def draw_hands(img, t, fill):
    """Paint both hands in `fill`: where they are at the screenshot time and a minute before (the time is
    read just after the screenshot, which may still show that minute)."""
    d = ImageDraw.Draw(img)
    s = img.width / CANVAS
    c = img.width / 2
    for hour, minute in (hand_angles(t), hand_angles(t - timedelta(minutes=1))):
        for angle, length, width in ((minute, 222, 18), (hour, 156, 30)):
            a = math.radians(angle)
            d.line([(c, c), (c + length * s * math.sin(a), c - length * s * math.cos(a))], fill=fill, width=round(width * s))
    return img


def mask_hands(img, t):
    """Paint both hands black so they can't disturb text checks (see draw_hands)."""
    return draw_hands(img.copy(), t, (0, 0, 0))


def masked_columns(t, b):
    """x (face px) of the columns in box b that mask_hands paints over at device time t."""
    crop = box(draw_hands(Image.new("L", (CANVAS, CANVAS)), t, 255), b)
    return {b[0] + i % crop.width for i, p in enumerate(crop.getdata()) if p}


def hands_cross_date(t):
    """True if a hand passes over the date row at device time t (the checks would be unreliable)."""
    return any(min(abs(a), 360 - abs(a)) < 60 for a in hand_angles(t))


# ---------------------------------------------------------------------------- colors

def ring_point(img, minute_of_day):
    """Pixel position on the event ring for a local minute of day."""
    s = img.width / CANVAS
    a = math.radians((minute_of_day / 4 + 180) % 360)
    c = img.width / 2
    return c + RING_R * s * math.sin(a), c - RING_R * s * math.cos(a)


def sample(img, x, y):
    px = [img.getpixel((int(x) + dx, int(y) + dy))[:3] for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
    return tuple(sum(p[i] for p in px) / len(px) for i in range(3))


def classify(rgb):
    name, dist = min(((n, math.dist(rgb, c)) for n, c in COLORS.items()), key=lambda t: t[1])
    return name if dist < 28 else f"other{tuple(round(v) for v in rgb)}"


def box(img, b):
    s = img.width / CANVAS
    return img.crop(tuple(round(v * s) for v in b))


def themed(img, b):
    """Number of pixels in a box that are clearly the accent color."""
    return sum(1 for p in box(img, b).getdata() if math.dist(p[:3], THEME) < 28)


# ---------------------------------------------------------------------------- lengths along / across a radius, arcs

def lit_along(img, angle, r, offset, threshold=100):
    """Is the face lit at polar (angle, r), shifted by `offset` px perpendicular to the radius?
    100 is half of the hands' brightness; the translucent gray arcs need a lower threshold."""
    s = img.width / CANVAS
    a = math.radians(angle)
    x = CANVAS / 2 + r * math.sin(a) + offset * math.cos(a)
    y = CANVAS / 2 - r * math.cos(a) + offset * math.sin(a)
    return max(img.getpixel((int(x * s), int(y * s)))[:3]) > threshold


def across(img, angle, r, half=20, step=0.25):
    """Across the radius at r: (lit length, extent from the first to the last lit sample) in px."""
    hits = [o * step for o in range(int(-half / step), int(half / step) + 1) if lit_along(img, angle, r, o * step)]
    return (len(hits) * step, hits[-1] - hits[0] + step) if hits else (0, 0)


def radial(img, angle, r0, r1, step=0.25, threshold=100):
    """Along the radius from r0 outward: lit samples (px) and the radius where the lit run from r0 ends."""
    rs = [r0 + i * step for i in range(int((r1 - r0) / step))]
    hits = [r for r in rs if lit_along(img, angle, r, 0, threshold)]
    end = next((r for r in rs if not lit_along(img, angle, r, 0, threshold)), r1)
    return len(hits) * step, end


def run_through(img, angle, r, threshold=100, step=0.25):
    """Length of the lit run along the radius through r (stops at the gaps to text / dial numbers)."""
    inner = outer = r
    while lit_along(img, angle, inner - step, 0, threshold):
        inner -= step
    while lit_along(img, angle, outer + step, 0, threshold):
        outer += step
    return outer - inner + step if lit_along(img, angle, r, 0, threshold) else 0


def arc_ends(img, start, end, r, threshold, margin=5, step=0.05):
    """Angles where the lit run along the circle r begins (searched from `start` - margin on) and
    ends (from `end` + margin back); None where nothing is lit."""
    def first_lit(angles):
        return next((a for a in angles if lit_along(img, a % 360, r, 0, threshold)), None)
    steps = range(int(2 * margin / step) + 1)
    return first_lit(start - margin + i * step for i in steps), first_lit(end + margin - i * step for i in steps)


# ---------------------------------------------------------------------------- the dial, the date row

def lit_hours(img, t, threshold=0):
    """How many hours of the dial show something brighter than `threshold` (hands masked)."""
    img = mask_hands(img, t)
    s = img.width / CANVAS
    lit = 0
    for h in range(24):
        a = math.radians(hour_angle(h))
        cx, cy = (CANVAS / 2 + DIAL_RADIUS * math.sin(a)) * s, (CANVAS / 2 - DIAL_RADIUS * math.cos(a)) * s
        brightest = max(max(img.getpixel((x, y))[:3]) for x in range(int(cx - 8 * s), int(cx + 8 * s) + 1)
                        for y in range(int(cy - 8 * s), int(cy + 8 * s) + 1))
        lit += brightest > threshold
    return lit


def ambient_settled(img, t):
    """True once the AOD face is fully there: at most two hours of the dial lit (the current / upcoming
    hour's number), every other one exactly black. While the interactive face still fades out, even a
    stalled fade's dark ghost of the dial (brightness ~3) shows at every hour. (Not a brightness
    threshold: the Wear OS 7 emulator dims a lit number to ~110.)"""
    return lit_hours(img, t) <= 2


def dial_mark(img, hour):
    """(lit area in face px^2, brightest value) around an hour's place on the dial circle."""
    s = img.width / CANVAS
    a = math.radians(hour_angle(hour))
    cx, cy = (CANVAS / 2 + DIAL_RADIUS * math.sin(a)) * s, (CANVAS / 2 - DIAL_RADIUS * math.cos(a)) * s
    r = 19 * s
    values = [max(img.getpixel((x, y))[:3]) for x in range(int(cx - r), int(cx + r) + 1)
              for y in range(int(cy - r), int(cy + r) + 1)
              if 0 <= x < img.width and 0 <= y < img.height and math.hypot(x - cx, y - cy) <= r]
    return sum(v > 64 for v in values) / s ** 2, max(values, default=0)


def date_runs(img, t, colors=True):
    """Ink of the date row, left to right, as runs of 'theme' / 'white' columns:
    [(color, x_start, x_end)] in face coordinates (hands at device time t masked).
    colors=False: any ink counts, down to faint anti-aliased edges (for the geometry; also because AOD
    screenshots of the emulator are dimmed and color-reduced)."""
    s = img.width / CANVAS
    crop = box(mask_hands(img, t), DATE_BOX)
    cols = []
    for x in range(crop.width):
        theme = white = 0
        for y in range(crop.height):
            p = crop.getpixel((x, y))[:3]
            if not colors:
                theme += 2 * (max(p) > 40)
            elif min(p) > 200 and max(p) - min(p) < 25:
                white += 1
            elif p[1] > 60 and p[2] - p[1] > 25 and p[0] - p[1] > 10:  # lavender hue at any brightness
                theme += 1
        cols.append("theme" if theme >= 2 and theme >= white else "white" if white >= 2 else None)
    runs = []
    for x, c in enumerate(cols):
        fx = DATE_BOX[0] + x / s
        # Glyphs of one word: up to 8 apart (the stems of u|n, D|i in Quicksand: "Sun", "Jun", "Dim"), words 10+ (system font).
        if c and runs and runs[-1][0] == c and fx - runs[-1][2] < 9:
            runs[-1] = (c, runs[-1][1], fx)
        elif c:
            runs.append((c, fx, fx))
    return runs
