#!/usr/bin/env python3
"""
Looks: the emulator suite's visual tests, judged by eye instead of by pixels.

A pixel check is the right tool where pixels are exact: published data, colors at given points, sizes
and positions measured on a screenshot. What is only fuzzy in pixels (is this text bold? cut off with an
ellipsis? which way is this number turned? is the screen black but for the hands?) is a Look: how to get
its screenshots (Frames), and statements of what must be seen on them. tests/emulator/run_scenarios.py
takes the screenshots (Taken) and draws a review card per look: every frame, enlarged Views of it, the
statements. A reviewer (the developer, or Claude reading the card image) records a verdict here:

    python3 tests/emulator/looks.py                      # every look of the last run: status, card
    python3 tests/emulator/looks.py pass NAME [NAME ...] # every statement is true on the card
    python3 tests/emulator/looks.py fail NAME "what is wrong"

A verdict belongs to the images and statements it was given for (a digest of both): a new run, or a
changed statement, makes the look pending again. Exit status: 0 all looks passed, 1 a look failed or
its screenshots couldn't be taken, 2 looks still pending.
"""

import hashlib
import json
import math
import os
import sys
from dataclasses import dataclass, field
from enum import Enum

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIR = os.path.join(ROOT, "build", "emulator-tests", "looks")
MANIFEST = os.path.join(DIR, "manifest.json")  # the last run's looks (written by run_scenarios.py)
VERDICTS = os.path.join(DIR, "verdicts.json")  # the reviewer's verdicts (written by this script)
CANVAS = 450  # face px


# ---------------------------------------------------------------------------- the type

@dataclass(frozen=True)
class View:
    """A part of the face shown enlarged on the card, under every frame: a box in face px
    (x0, y0, x1, y1) of the 450 px canvas."""
    name: str
    box: tuple


@dataclass(frozen=True)
class Frame:
    """One screenshot of a look: the look's setup plus these changes, in this order:
    clock (`at`), events, settings, the user's complication, then the shot."""
    name: str
    settings: dict = field(default_factory=dict)  # on top of the look's: preference key -> value
    at: str = None  # "HH:MM": first move the clock forward to the next such time (events follow it)
    ambient: bool = False  # taken in AOD
    complication: tuple = None  # (data source, complication type) in the user's slot; None: empty


@dataclass(frozen=True)
class Look:
    """A visual test: how to get its screenshots, and what must be seen on them. Each statement is
    true or false on the card; it names the frames it is about (by their names) unless it is about
    all of them. Events are (title, begin, end) in minutes from the clock of the first frame (and of
    every frame that moves the clock); settings apply to every frame, and every setting a look
    touches goes back to its default afterwards."""
    name: str
    expect: tuple
    frames: tuple = (Frame("face"),)
    events: tuple = ()
    settings: dict = field(default_factory=dict)
    views: tuple = ()

    def __post_init__(self):
        assert self.expect and all(isinstance(s, str) and s for s in self.expect), f"{self.name}: no statements"
        names = [f.name for f in self.frames]
        assert names and len(set(names)) == len(names), f"{self.name}: frame names must be unique"
        assert all(len(e) == 3 for e in self.events), f"{self.name}: events are (title, begin, end)"


class Status(Enum):
    PENDING = "pending"  # taken, no verdict for these images yet
    PASS = "pass"
    FAIL = "fail"
    BROKEN = "setup failed"  # the screenshots couldn't be taken as defined: nothing to review


@dataclass
class Taken:
    """A look's screenshots as a run took them, and what went wrong on the way."""
    look: Look
    shots: dict = field(default_factory=dict)  # frame name -> screenshot path
    times: dict = field(default_factory=dict)  # frame name -> device time of the shot, "HH:MM"
    errors: list = field(default_factory=list)
    card: str = None

    def digest(self):
        h = hashlib.sha256("\n".join((self.look.name,) + self.look.expect).encode())
        for frame in self.look.frames:
            h.update(frame.name.encode())
            if frame.name in self.shots:
                with open(self.shots[frame.name], "rb") as f:
                    h.update(f.read())
        return h.hexdigest()


# ---------------------------------------------------------------------------- the review card

def describe(settings):
    """Settings in a few words: switches by name (on) or "no name" (off), AOD switches as one list."""
    aod = [k[4:].replace("_", " ") for k, v in settings.items() if k.startswith("aod_") and v]
    parts = [k if v is True else f"no {k}" if v is False else f"{k}={v}"
             for k, v in settings.items() if not k.startswith("aod_")]
    if any(k.startswith("aod_") for k in settings):
        parts.insert(0, "AOD: " + (", ".join(aod) or "nothing"))
    return ", ".join(parts)


def _wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if line and draw.textlength(candidate, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = candidate
    return lines + [line] if line else lines


TILE, PAD, COLS = 360, 14, 4  # a frame's size on the card, its margin, frames per row
VIEW_MAX_H, VIEW_ZOOM = 300, 4  # a view at most this tall, enlarged at most this much


def _view_layout(views):
    """[(view, x, y, w, h)] of the views under a frame, flowed left to right in its column (enlarged as
    far as the column's width, VIEW_MAX_H and VIEW_ZOOM allow), and the height they take."""
    placed, x, y, row_h = [], 0, 0, 0
    for view in views:
        bw, bh = view.box[2] - view.box[0], view.box[3] - view.box[1]
        k = min(TILE / bw, VIEW_MAX_H / bh, VIEW_ZOOM)
        w, h = round(bw * k), round(bh * k)
        if x and x + w > TILE:
            x, y, row_h = 0, y + row_h + 26, 0
        placed.append((view, x, y, w, h))
        x += w + 8
        row_h = max(row_h, h)
    return placed, (y + row_h + 26 if placed else 0)


def render_card(taken, path):
    """One image with everything the reviewer needs: the look's setup, every frame (name, time, its
    settings) with its views enlarged below it, and the numbered statements."""
    from PIL import Image, ImageDraw, ImageFont

    look = taken.look
    font, small, big = (ImageFont.load_default(s) for s in (17, 14, 24))
    frames = [f for f in look.frames if f.name in taken.shots]
    cols = max(1, min(COLS, len(frames)))
    cell_w = TILE + 2 * PAD
    width = max(cols * cell_w, 900)
    scratch = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    setup = []
    if look.events:
        setup.append("events: " + "; ".join(f"{t} {b:+g}..{e:+g} min" for t, b, e in look.events))
    if look.settings:
        setup.append("settings: " + describe(look.settings))
    header = [line for s in setup for line in _wrap(scratch, s, small, width - 2 * PAD)]
    errors = [line for e in taken.errors for line in _wrap(scratch, "setup: " + e, small, width - 2 * PAD)]
    captions = {f.name: _wrap(scratch, " · ".join(x for x in (taken.times.get(f.name, ""), "AOD" if f.ambient else "",
                                                               describe(f.settings)) if x), small, TILE)
                for f in frames}
    caption_h = 26 + 18 * max((len(c) for c in captions.values()), default=0)
    placed, views_h = _view_layout(look.views)
    cell_h = caption_h + TILE + views_h + PAD
    statements = [(i, line) for i, s in enumerate(look.expect, 1)
                  for line in _wrap(scratch, s, font, width - 2 * PAD - 30)]
    top = PAD + 34 + 18 * len(header) + 18 * len(errors) + PAD
    rows = math.ceil(len(frames) / cols)
    height = top + rows * cell_h + 30 + 22 * len(statements) + PAD

    card = Image.new("RGB", (width, height), (24, 24, 24))
    d = ImageDraw.Draw(card)
    d.text((PAD, PAD), look.name, fill="white", font=big)
    y = PAD + 34
    for line in header:
        d.text((PAD, y), line, fill=(190, 190, 190), font=small)
        y += 18
    for line in errors:
        d.text((PAD, y), line, fill=(255, 90, 90), font=small)
        y += 18

    for i, frame in enumerate(frames):
        x, y = PAD + (i % cols) * cell_w, top + (i // cols) * cell_h
        d.text((x, y), frame.name, fill=(255, 220, 120), font=font)
        for j, line in enumerate(captions[frame.name]):
            d.text((x, y + 24 + 18 * j), line, fill=(170, 170, 170), font=small)
        shot = Image.open(taken.shots[frame.name]).convert("RGB")
        card.paste(shot.resize((TILE, TILE), Image.LANCZOS), (x, y + caption_h))
        s = shot.width / CANVAS
        for view, vx, vy, w, h in placed:
            vx, vy = x + vx, y + caption_h + TILE + 6 + vy
            crop = shot.crop(tuple(round(v * s) for v in view.box)).resize((w, h), Image.LANCZOS)
            d.text((vx, vy), view.name, fill=(170, 170, 170), font=small)
            card.paste(crop, (vx, vy + 18))
            d.rectangle((vx - 1, vy + 17, vx + w, vy + 18 + h), outline=(80, 80, 80))

    y = top + rows * cell_h + 8
    d.text((PAD, y), "Expected:", fill="white", font=font)
    y += 24
    last = None
    for i, line in statements:
        if i != last:
            d.text((PAD, y), f"{i}.", fill=(255, 220, 120), font=font)
            last = i
        d.text((PAD + 30, y), line, fill="white", font=font)
        y += 22
    card.save(path)
    return path


# ---------------------------------------------------------------------------- the record

def _load(path):
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def record(taken, defined):
    """Write a run's looks into the manifest (looks not taken this time keep their last entry; looks
    no longer `defined` are dropped)."""
    manifest = {name: entry for name, entry in _load(MANIFEST).items() if name in defined}
    for t in taken:
        manifest[t.look.name] = {"card": t.card, "shots": t.shots, "times": t.times, "expect": list(t.look.expect),
                                 "errors": t.errors, "digest": t.digest()}
    _save(MANIFEST, {name: manifest[name] for name in defined if name in manifest})


def status(name, entry, verdicts):
    """(Status, note) of a look in the manifest."""
    if entry["errors"]:
        return Status.BROKEN, "; ".join(entry["errors"])
    v = verdicts.get(name)
    if not v or v["digest"] != entry["digest"]:
        return Status.PENDING, ""
    return Status(v["verdict"]), v.get("note", "")


def set_verdict(name, verdict, note=""):
    manifest = _load(MANIFEST)
    if name not in manifest:
        raise SystemExit(f"no look {name!r} in the last run ({', '.join(manifest) or 'none'})")
    if manifest[name]["errors"]:
        raise SystemExit(f"{name}: its screenshots couldn't be taken, nothing to judge: {manifest[name]['errors']}")
    verdicts = _load(VERDICTS)
    verdicts[name] = {"digest": manifest[name]["digest"], "verdict": verdict.value, "note": note}
    _save(VERDICTS, verdicts)


# ---------------------------------------------------------------------------- command line

def main(argv):
    if argv[:1] == ["pass"] and len(argv) > 1:
        for name in argv[1:]:
            set_verdict(name, Status.PASS)
    elif argv[:1] == ["fail"] and len(argv) == 3:
        set_verdict(argv[1], Status.FAIL, argv[2])
    elif argv:
        raise SystemExit(__doc__)
    manifest, verdicts = _load(MANIFEST), _load(VERDICTS)
    if not manifest:
        raise SystemExit("no looks taken yet: python3 tests/emulator/run_scenarios.py")
    counts = {s: 0 for s in Status}
    for name, entry in manifest.items():
        st, note = status(name, entry, verdicts)
        counts[st] += 1
        print(f"{st.value:>12}  {name}  {os.path.relpath(entry['card'] or '-', ROOT) if entry['card'] else '-'}"
              + (f"\n{'':>14}{note}" if note else ""))
    print(", ".join(f"{n} {s.value}" for s, n in counts.items() if n))
    return 1 if counts[Status.FAIL] or counts[Status.BROKEN] else 2 if counts[Status.PENDING] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
