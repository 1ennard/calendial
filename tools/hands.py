#!/usr/bin/env python3
"""
Geometry of the watch hands, shared by tools/gen_watchface.py (draws them as shapes) and
tools/gen_shadows.py (renders their blurred shadow bitmaps).

A hand is described by the length from the pivot (the dial center) to the tip, its visible
width, the stroke width and - for the hour hand - the corner radius of the rounded capsule.
Everything else (PartDraw box, path coordinates, shadow bitmap size, pivot fractions) is
derived from that, so changing a number here keeps both the XML and the shadow bitmaps in sync.

The companion app's "Hands" settings pick one of three steps for the hands' stroke width
and the hour hand's length; the middle step is the default look. Every combination is a hand of
its own, and the face shows the one that is selected. The shadows only follow the length: a
shadow is black on a black face, visible only over lit parts, and under a 5 px blur the +-1 px of
another stroke width don't show. So there is one shadow per hour hand length and one for the
minute hand, rendered from the default stroke.

    python3 tools/gen_shadows.py     # after editing this file

No third-party imports: gen_watchface.py stays runnable without Pillow.
"""

import math
from dataclasses import dataclass

DIAL = 450
CENTER = DIAL / 2

# Steps of the settings, in the order of the app's enums (HandWidth, HourHandLength).
WIDTHS = ("thin", "default", "thick")
LENGTHS = ("short", "default", "long")

HOUR_HOLE = 10  # inner width of the hour hand's capsule: the same for every stroke width; even, so the capsule fills its box
HOUR_STROKE = {"thin": 5, "default": 6, "thick": 7}
HOUR_LENGTH = {"short": 140, "default": 150, "long": 160}
MINUTE_STROKE = {"thin": 7, "default": 8, "thick": 9}
MINUTE_LENGTH = 216


@dataclass(frozen=True)
class Hand:
    kind: str  # "hour" or "minute"
    width_step: str
    length_step: str
    length: float  # pivot -> tip
    width: float  # visible width (stroke included)
    stroke: float
    corner: float = None  # radius of the capsule's path (visible cap: corner + stroke / 2); None: a line
    alpha: float = 0.3  # shadow opacity before the blur

    @property
    def name(self):
        """'hour_default_default', 'minute_thick': also the name of its shadow bitmap."""
        return f"{self.kind}_{self.width_step}" + (f"_{self.length_step}" if self.kind == "hour" else "")


def hour(width="default", length="default"):
    stroke = HOUR_STROKE[width]
    # A capsule: the path's corner radius is half its width, so the ends are half circles.
    return Hand("hour", width, length, HOUR_LENGTH[length], HOUR_HOLE + 2 * stroke, stroke,
                corner=(HOUR_HOLE + stroke) / 2, alpha=0.4)


def minute(width="default"):
    stroke = MINUTE_STROKE[width]
    return Hand("minute", width, "default", MINUTE_LENGTH, stroke, stroke)


def hour_hands():
    return [hour(w, l) for w in WIDTHS for l in LENGTHS]


def minute_hands():
    return [minute(w) for w in WIDTHS]


def hand_box(hand):
    """Box (x, y, width, height) that the hand occupies on the 450 px canvas, in whole pixels: WFF
    ignores a part's x / y that isn't an integer. An even width keeps an odd stroke centred."""
    cap = hand.stroke / 2 + (hand.corner or 0)
    width = 2 * math.ceil(hand.width / 2)
    return (CENTER - width / 2, CENTER - hand.length, width, math.ceil(hand.length + cap))


def pivot(hand):
    """Pivot as a fraction of the box: the middle of the hand's tail cap (= dial center)."""
    return 0.5, round(hand.length / hand_box(hand)[3], 6)


def path(hand):
    """The shape in box-local coordinates.
    ('round_rect', x, y, width, height, radius) or ('line', x1, y1, x2, y2)."""
    s = hand.stroke
    if hand.corner is not None:
        return ("round_rect", s / 2, s / 2, hand.width - s, hand.length + hand.corner - s / 2, hand.corner)
    mid = hand_box(hand)[2] / 2
    return ("line", mid, s / 2, mid, hand.length)


# ---- shadow bitmap: the hand's outline, blurred, with a transparent margin of 3 sigma

BLUR = 5  # Gaussian sigma in px
PAD = 3 * BLUR


def shadow_of(hand):
    """The hand whose outline casts the shadow: same length, default stroke."""
    return hour("default", hand.length_step) if hand.kind == "hour" else minute()


def shadows():
    return [hour("default", l) for l in LENGTHS] + [minute()]


def shadow_box(hand):
    """Image box (x, y, width, height) of the hand's shadow bitmap."""
    x, y, width, height = hand_box(shadow_of(hand))
    return x - PAD, y - PAD, width + 2 * PAD, height + 2 * PAD


def shadow_pivot(hand):
    """Pivot of the shadow image: same dial center, as a fraction of the padded image."""
    return 0.5, round((hand.length + PAD) / shadow_box(hand)[3], 6)


def shadow_file(hand):
    """'hour_long_shadow.png', 'minute_shadow.png'."""
    return f"{hand.kind}{'_' + hand.length_step if hand.kind == 'hour' else ''}_shadow.png"
