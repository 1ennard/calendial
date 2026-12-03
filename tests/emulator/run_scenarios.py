#!/usr/bin/env python3
"""
End-to-end tests of the Calendial watch face, run on a Wear OS emulator. Two kinds:

Looks (LOOKS, the type is in tests/emulator/looks.py): visual tests, judged by eye. Each defines how
to get its screenshots (events, settings, clock, AOD, the user's complication per frame) and what
must be seen on them. The run takes them first and draws a review card per look into
build/emulator-tests/looks/; the verdicts are recorded with `python3 tests/emulator/looks.py`.

Scenarios (SCENARIOS): checked by the script itself, where that is exact. For every scenario it
  1. replaces the events of a local test calendar (times relative to the emulator clock),
  2. makes the companion app republish its complications,
  3. checks the data each slot published (debug log of the companion app),
  4. takes screenshots and checks their pixels where pixels are exact (colors at given points,
     sizes and positions measured on the face).

The scheduling rules themselves (which event has the focus, the time strings, the 24h window) are the
companion's unit tests (./gradlew :companion:testDebugUnitTest). A scenario checks that the face draws
what the app publishes, and what only the device shows: the timeline, the settings screens, permissions.

Requirements: both debug APKs installed on the emulator and the watch face active, Pillow on the
host. No OCR: texts are checked in the published data, anything else visual is a look.

    python3 tests/emulator/run_scenarios.py [--serial emulator-5554] [--only name ...]

--only picks scenarios and looks whose names contain one of the words (`--only look_` runs every look).
Screenshots and a contact sheet of the scenarios go to build/emulator-tests/. Driving the emulator is
in device.py, measuring the screenshots in pixels.py.
"""

import argparse
import io
import math
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import timedelta, timezone

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import device  # noqa: E402
from device import (AOD_PARTS, BATTERY, HEART_RATE, LOG_TAG, PKG, RANGED_VALUE, SHORT_TEXT, SLOTS, WORDS,  # noqa: E402
                    adb, add_event, advance_to, aod, calendar_id, clear_events, close_settings, device_now, next_time,
                    open_settings, published, put_settings, read_slot_logs, refresh, screencap, screenshot, set_alarm,
                    set_clock, set_complication, set_face, sh, slot_bindings, stored_prefs, ui_back, ui_enabled,
                    ui_press, ui_scroll_to, ui_tap, ui_texts, ui_wait, wake)
from gen_watchface import (ALARM_INSET, COMP_SIZE, COMP_X, COMP_Y, DEFAULT_WEIGHT, DIAL_RADII, DIAL_SCALES,  # noqa: E402
                           LAYOUT, MIN_SWEEP, RING_OUTER, RING_OUTERS, RING_WIDTH_DEFAULT, RING_WIDTH_PX,
                           RING_WIDTHS, TICK_SIZE, WEIGHTS, cap_inset, hour_angle)
from hands import HOUR_HOLE, HOUR_LENGTH, HOUR_STROKE, MINUTE_STROKE  # noqa: E402
from looks import DIR as LOOKS_DIR, Frame, Look, Taken, View, record, render_card  # noqa: E402
from pixels import (CANVAS, LABEL_BOX, TEXT_BOX, THEME, TITLE_LOWER_BOX,  # noqa: E402
                    across, ambient_settled, apart, arc_ends, box, classify, date_runs, dial_mark, hand_angles,
                    hands_cross_date, lit_along, lit_hours, mask_hands, masked_columns, radial, ring_point, run_through,
                    sample, themed)

OUT = os.path.join(ROOT, "build", "emulator-tests")
HANDS = ("Hour hand", "Minute hand")  # the AOD switches that are on by default


# ---------------------------------------------------------------------------- scenarios: the frame

@dataclass
class Result:
    name: str
    checks: list = field(default_factory=list)
    shots: list = field(default_factory=list)

    def check(self, ok, what):
        self.checks.append((bool(ok), what))

    @property
    def ok(self):
        return all(ok for ok, _ in self.checks)


def keep_hands_off_date():
    """Move the emulator clock so neither hand crosses the date and label rows for the next ~25
    minutes (otherwise the date / label centering checks are skipped), and the arcs of the next 3 hours'
    events stay off the ends of those rows (the ring's upper part). Only ever forward: after the clock goes
    back, the system holds complication updates until it has caught up again (nothing gets published)."""
    t = device_now()
    target = t
    # From :13 on, the minute hand (also masked where it was a minute before) clears the ends of a label
    # as wide as "dans 15 min (13:15)".
    if target.minute >= 35:  # minute hand would reach the top soon: :13 of the next hour
        target = (target + timedelta(hours=1)).replace(minute=13, second=0, microsecond=0)
    elif target.minute <= 12:
        target = target.replace(minute=13, second=0, microsecond=0)
    if 4 <= target.hour <= 16:  # hour hand within 75 degrees of the top, or arcs up there soon: 20:xx
        target = target.replace(hour=20)
    if target != t:
        set_clock(target)
        time.sleep(2)


class Scenario:
    def __init__(self, cal, res):
        self.cal, self.r = cal, res
        clear_events(cal)
        keep_hands_off_date()
        self.now = device_now()

    def at(self, minutes):
        return self.now + timedelta(minutes=minutes)

    def keep_hands_apart(self, degrees=40, minutes=3):
        """Move the clock (forward, before adding events) so the hands stay at least `degrees` apart for
        the next few minutes: measurements next to one hand are skipped where the other one is, and on
        this dial they meet about once an hour. The first such minute that keeps what keep_hands_off_date
        promises (no hand over the text rows, no arcs at their ends)."""
        def apart_from(t):
            return all(apart(*hand_angles(t + timedelta(minutes=m)), degrees) for m in range(minutes + 1))

        t = device_now()
        if not apart_from(t):
            t = t.replace(second=0, microsecond=0)
            while not (apart_from(t) and 12 <= t.minute <= 30 and not 4 <= t.hour <= 16):
                t += timedelta(minutes=1)
            set_clock(t)
            time.sleep(2)
        self.now = device_now()

    def full_minute(self, after):
        """Offset (in minutes) of the first full minute at least `after` minutes from now. Calendar
        events start and end on full minutes, where the hands move too: a timeline switch between
        them would only show at the next minute, as the face isn't redrawn in between."""
        t = self.at(after)
        t = t.replace(second=0, microsecond=0) + (timedelta(minutes=1) if t.second or t.microsecond else timedelta())
        return (t - self.now).total_seconds() / 60

    def add(self, title, begin_min, end_min):
        add_event(self.cal, title, self.at(begin_min), self.at(end_min))

    def minute_of_day(self, minutes):
        t = self.at(minutes)
        return t.hour * 60 + t.minute + t.second / 60

    def expect_slots(self, state, expected):
        """expected: list of (title, label regex or None) per slot; missing slots must be empty. The label
        as the face shows it: with " +1" for an event on the next day."""
        for slot in range(SLOTS):
            want = expected[slot] if slot < len(expected) else None
            got = state.get(slot, "missing")
            if want is None:
                self.r.check(got is None, f"slot {slot} empty (got {got})")
                continue
            title, label = want
            full = got.get("label", "") + (" +1" if got.get("nextDay") == "true" else "") if isinstance(got, dict) else ""
            ok = isinstance(got, dict) and got.get("title") == title and \
                (label is None or re.fullmatch(label, full))
            self.r.check(ok, f"slot {slot} = {title!r} / {label or '*'} (got {got})")

    def expect_ring(self, img, points, minute_hand_minutes):
        """points: list of (offset minutes from now, expected color class)."""
        hand = (minute_hand_minutes * 6) % 360
        for offset, want in points:
            mod = self.minute_of_day(offset)
            angle = (mod / 4 + 180) % 360
            if min(abs(angle - hand), 360 - abs(angle - hand)) < 7:
                self.r.check(True, f"ring @{offset:+}min skipped (under minute hand)")
                continue
            got = classify(sample(img, *ring_point(img, mod)))
            self.r.check(got == want, f"ring @{offset:+}min ({fmt_mod(mod)}) is {want} (got {got})")

    def shot(self, suffix=""):
        """A screenshot (named after the scenario), and the minute it shows."""
        path = os.path.join(OUT, f"{self.r.name}{suffix}.png")
        self.shot_time = screenshot(path)
        self.r.shots.append(path)
        return Image.open(path).convert("RGB"), self.shot_time.minute


def fmt_mod(m):
    m %= 1440
    return f"{int(m // 60):02d}:{int(m % 60):02d}"


def time_range(sc, begin, end):
    """The time string of an event between these offsets (min) as the face shows it: with " +1" after
    midnight. A regex, for expect_slots."""
    b, e = sc.at(begin), sc.at(end)
    return re.escape(f"{b:%H:%M}–{e:%H:%M}" + (" +1" if b.date() > sc.now.date() else ""))


# ---------------------------------------------------------------------------- checks shared by scenarios

def label_colors(sc, img, want):
    """The label's color, one for the whole line: "accent" ('in X min') or "white" ('Now', '17:00–18:00'),
    and the line centered. The title below is accent-colored in every case."""
    masked = mask_hands(img, sc.shot_time)
    crop = box(masked, LABEL_BOX)
    theme, white, ink = [], [], []
    for i, p in enumerate(crop.getdata()):
        x = i % crop.width
        if math.dist(p[:3], THEME) < 45 and p[2] - p[1] > 30:  # bluish: not a white letter's gray edge
            theme.append(x)
        elif min(p[:3]) > 215:
            white.append(x)
        if min(p[:3]) > 150:  # the ends: a thin (regular) stroke may have no fully white pixel
            ink.append(x)
    title = themed(masked, TITLE_LOWER_BOX)
    sc.r.check(title > 100, f"title accent-colored ({title} accent px)")
    ok = len(theme if want == "accent" else white) > 40 and len(white if want == "accent" else theme) < 10
    sc.r.check(ok, f"label {want} ({len(white)} white px, {len(theme)} accent px)")
    # Centered, unless a (masked) hand covers an end.
    if ok:
        s = crop.width / (LABEL_BOX[2] - LABEL_BOX[0])
        left, right = LABEL_BOX[0] + min(theme + ink) / s, LABEL_BOX[0] + (max(theme + ink) + 1) / s
        cover = masked_columns(sc.shot_time, LABEL_BOX)
        if any(min(abs(x - left), abs(x - right)) < 4 for x in cover):
            sc.r.check(True, "label centering skipped (a hand covers an end of the label)")
        else:
            centre = (left + right) / 2
            sc.r.check(abs(centre - CANVAS / 2) <= 1.5, f"label centered ({centre:.1f}, want {CANVAS / 2:g})")


def check_date(sc, img, alt, label, colors=True):
    """Colors per format and the day number in the middle. The face centers the day by mirroring the
    line (by advance, nothing is measured), so the ink may sit a little off; a broken mirror moves the
    day by half the names' difference ("Do" / "Nov": 12 px). The gaps follow the letters' side
    bearings, so they are judged by eye (look_date_formats)."""
    if hands_cross_date(sc.shot_time):
        sc.r.check(True, f"{label}: date checks skipped (a hand crosses the date)")
        return
    runs = date_runs(img, sc.shot_time, colors)
    got = [c for c, _, _ in runs]
    want = (["theme", "theme", "white"] if alt else ["white", "theme", "theme"]) if colors else ["theme"] * 3
    if got != want:
        sc.r.check(False, f"{label}: date runs {want} (got {[(c, round(a), round(b)) for c, a, b in runs]})")
        return
    if colors:  # the geometry by one ink threshold: white and lavender edges would count differently
        lo, hi = runs[0][1] - 6, runs[-1][2] + 6  # only the colored words' ink
        runs = [r for r in date_runs(img, sc.shot_time, colors=False) if r[2] >= lo and r[1] <= hi]
        if len(runs) != 3:
            sc.r.check(False, f"{label}: 3 words by ink (got {[(round(a), round(b)) for _, a, b in runs]})")
            return
    day = runs[1]
    center = (day[1] + day[2]) / 2
    sc.r.check(abs(center - 225) <= 2, f"{label}: day number centered ({center:.1f}, want 225)")


def check_dial(sc, img, name, major, minor, current=False, upcoming=False):
    """Every hour has what the settings say: the current / upcoming hour's number in white, else
    the mark of the even (major) or odd (minor) hours in gray: a number, a tick or nothing."""
    hour, minute = sc.shot_time.hour, hand_angles(sc.shot_time)[1]
    wrong, areas = [], {}
    for h in range(24):
        if not apart(hour_angle(h), minute, 8):
            continue  # under the minute hand
        area, brightest = dial_mark(img, h)
        areas[h] = area
        mark = minor if h % 2 else major
        tick_area = TICK_SIZE[mark][0] * TICK_SIZE[mark][1] if mark in TICK_SIZE else 0
        if current and h == hour or upcoming and h == (hour + 1) % 24:
            ok = area > 60 and brightest > 230  # white
        elif mark == "numbers":
            ok = area > NUMBER_INK and 100 < brightest < 160  # gray
        elif tick_area:
            ok = 0.6 * tick_area <= area <= 1.15 * tick_area and 100 < brightest < 160
        else:
            ok = area == 0
        if not ok:
            wrong.append(f"{h}: {area:.0f} px^2 / {brightest}")
    lit = " + ".join(what for what, on in (("current", current), ("upcoming", upcoming)) if on) or "no"
    sc.r.check(not wrong, f"{name}: {major} / {minor}, {lit} hour at {hour}:xx "
                          f"({24 - len(areas)} under the minute hand; wrong: {wrong})")


NUMBER_INK = 80  # px^2: every number has more ink than this (the 1 about as much as a dash), a dot less


def ambient_shot(sc, suffix=""):
    sh("svc power stayon false")  # otherwise the device ignores the sleep key
    sh("input keyevent KEYCODE_SLEEP")
    # Wait for the ambient face: settled (ambient_settled) and two screenshots in a row identical. Before
    # that the system shows the interactive face dimmed for a moment, and now and then a fade into AOD
    # stalls halfway until an ambient minute tick: wait up to 130 s, two of them.
    # The Wear OS 7 emulator now and then ignores the sleep key and keeps the interactive face (dimmed,
    # the dial at ~64): pressed again then, every 20 s. Not during a stalled fade (its ghost is ~3):
    # in AOD the key would turn the screen off.
    start, last, png, reached, dial_gone, pressed = time.time(), None, b"", False, False, time.time()
    while time.time() - start < 130:
        time.sleep(1)
        t = device_now()
        png = screencap()
        img = Image.open(io.BytesIO(png)).convert("RGB")
        dial_gone = ambient_settled(img, t)
        if time.time() - pressed > 20 and lit_hours(img, t, threshold=32) > 2:
            sh("input keyevent KEYCODE_SLEEP")
            pressed = time.time()
        if png == last and dial_gone:
            reached = True
            break
        last = png
    path = os.path.join(OUT, f"{sc.r.name}{suffix}.png")
    with open(path, "wb") as f:
        f.write(png)
    sc.r.shots.append(path)
    if not reached:  # checks on the dimmed interactive face would pass for the wrong reason
        raise RuntimeError(f"ambient face not reached within 130 s ({'no two identical frames' if dial_gone else 'the dial still shows'}, see {path})")
    sc.shot_time = t  # the second of two identical frames: the minute didn't change in between
    return Image.open(path).convert("RGB")


def leave_ambient():
    sh("svc power stayon true")
    wake()
    time.sleep(2)


# ---------------------------------------------------------------------------- scenarios: the slots, the ring, the timeline

FACE_XML = os.path.join(ROOT, "watchface", "src", "main", "res", "raw", "watchface.xml")


def expected_bindings():
    """{runtime slot number: (data source class, fixed)} as the face defines it: the runtime numbers the
    slots by their position in watchface.xml, from 11. The user's slot (7) is free, with no default."""
    ids = [int(i) for i in re.findall(r'<ComplicationSlot slotId="(\d+)"', open(FACE_XML).read())]
    return {11 + pos: ((f"EventSlot{i}Service" if i < 6 else "DateSlotService") if i != 7 else None, i != 7)
            for pos, i in enumerate(ids)}


def s_slot_bindings(sc):
    """Every slot of the face on its own data source, and only the user's slot customizable (any other
    one could be given another data source in the face editor, and then stays blank)."""
    got = slot_bindings()
    for n, (source, fixed) in expected_bindings().items():
        have, have_fixed = got.get(n, (None, None))
        if source:
            sc.r.check(have == source, f"slot {n}: {source} (got {have})")
        sc.r.check(have_fixed == fixed, f"slot {n}: {'fixed' if fixed else 'customizable'} (fixed={have_fixed})")


def s_empty(sc):
    """No events: nothing on the ring, no time string or title, the date in the middle. Slot 0 has no tap
    action then, so a tap on the date opens the calendar through the date slot."""
    state = refresh()
    sc.expect_slots(state, [])
    img, mh = sc.shot()
    sc.expect_ring(img, [(60, "black"), (300, "black"), (720, "black")], mh)
    masked = mask_hands(img, sc.shot_time)
    lit = sum(1 for p in box(masked, (70, 140, 380, 204)).getdata() if max(p[:3]) > 90)
    sc.r.check(lit < 20, f"no label/title drawn ({lit} lit px)")
    check_date(sc, img, False, "date")
    adb("logcat", "-c")
    sh("input tap 225 112")
    time.sleep(3)
    started = [line for line in adb("logcat", "-d").splitlines() if "START u0" in line and "com.android.calendar" in line]
    sc.r.check(bool(started), f"tap on the date opens the calendar ({started[:1]})")
    sh("input keyevent KEYCODE_BACK")
    time.sleep(1)
    wake()


def s_ongoing(sc):
    sc.add("Call", -30, 30)
    state = refresh()
    sc.expect_slots(state, [("Call", "Now")])
    img, mh = sc.shot()
    sc.expect_ring(img, [(-15, "theme"), (15, "theme"), (60, "black")], mh)
    label_colors(sc, img, "white")


def s_overlap_countdown(sc):
    """An event starting within the hour takes the focus from the running one."""
    sc.add("Breakfast", -30, 90)
    sc.add("Standup", 14, 44)
    state = refresh()
    sc.expect_slots(state, [("Standup", r"in 1[34] min"), ("Breakfast", None)])
    img, mh = sc.shot()
    sc.expect_ring(img, [(-15, "gray"), (29, "gray_on_theme"), (70, "gray"), (120, "black")], mh)
    label_colors(sc, img, "accent")


def s_gray_overlap(sc):
    sc.add("Next", 30, 60)
    sc.add("Gym", 180, 300)
    sc.add("Dinner", 240, 360)
    state = refresh()
    sc.expect_slots(state, [("Next", None), ("Gym", None), ("Dinner", None)])
    img, mh = sc.shot()
    sc.expect_ring(img, [(45, "theme"), (210, "gray"), (270, "double_gray"), (330, "gray"), (120, "black")], mh)


def s_more_than_six(sc):
    titles = [f"E{i}" for i in range(8)]
    for i, t in enumerate(titles):
        sc.add(t, 60 + i * 90, 90 + i * 90)
    state = refresh()
    sc.expect_slots(state, [(t, None) for t in titles[:SLOTS]])
    img, mh = sc.shot()
    points = [(75 + i * 90, "theme" if i == 0 else "gray" if i < SLOTS else "black") for i in range(8)]
    sc.expect_ring(img, points, mh)


def s_filtered(sc):
    today = sc.now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    add_event(sc.cal, "Holiday", today, today + timedelta(days=1), all_day=True)
    sc.add("Ended", -120, -60)
    sc.add("TooFar", 25 * 60, 25 * 60 + 60)  # same clock position as +60..+120
    sc.add("Valid", 180, 240)
    state = refresh()
    sc.expect_slots(state, [("Valid", None)])
    img, mh = sc.shot()
    sc.expect_ring(img, [(-90, "black"), (90, "black"), (210, "theme")], mh)


def s_ring_wrap(sc):
    """Gray arcs across the bottom and the top of the dial: across midnight (the arc's angles pass 360)
    and across noon (where the gray slots' bounds have a 0.1 degree gap)."""
    if sc.now.hour in (22, 23, 0):  # midnight too close for an arc across it: 01:13
        set_clock(next_time("01:13"))
        time.sleep(2)
        sc.now = device_now()
    sc.add("Soon", 20, 40)  # takes the focus: the other two are gray
    middles = []
    for title, hour in (("Party", 0), ("Lunch", 12)):
        t = sc.now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if t - timedelta(minutes=30) <= sc.now + timedelta(minutes=60):
            t += timedelta(days=1)
        middle = (t - sc.now).total_seconds() / 60
        sc.add(title, middle - 30, middle + 30)
        middles.append((middle, title))
    state = refresh()
    sc.expect_slots(state, [("Soon", None)] + [(title, None) for _, title in sorted(middles)])
    img, mh = sc.shot()
    sc.expect_ring(img, [(m + d, "gray") for m, _ in middles for d in (-15, 0, 15)]
                   + [(m + 45, "black") for m, _ in middles], mh)


def s_past_window(sc):
    """An upcoming event that runs past the 24h window ends at the hour hand (its round tip touches
    the hand's ray), nothing of it in front of the hand; while its part in the window is shorter than
    a dot, it is a dot that ends at the hand."""
    t = RING_WIDTH_DEFAULT
    r = RING_OUTER - t / 2
    sc.keep_hands_apart()  # the tips are at the hour hand
    for title, begin, end in (("Night", 23 * 60, 25 * 60), ("Entering", 24 * 60 - 4, 25 * 60)):
        clear_events(sc.cal)
        sc.add(title, begin, end)
        state = refresh()
        sc.expect_slots(state, [(title, None)])
        got = state.get(0) or {}
        sc.r.check(got.get("upcoming") == "true", f"{title}: published as upcoming (got {got.get('upcoming')})")
        img, mh = sc.shot(f"_{title.lower()}")
        sc.expect_ring(img, [(24 * 60 + 30, "black")], mh)  # in front of the hand: the event beyond the window
        hour, minute = hand_angles(sc.shot_time)
        start = math.floor(sc.minute_of_day(begin)) / 4 + 180
        to_hand = (hour - start) % 360
        tip_start = start + to_hand - max(min((end - begin) / 4, to_hand), 2 * cap_inset(t) + MIN_SWEEP)
        tip_end = start + to_hand
        if not apart(tip_start, minute, 8) or not apart(tip_end, minute, 8):
            sc.r.check(True, f"{title}: tips skipped (minute hand near them)")
            continue
        a, s = math.radians((tip_start + tip_end) / 2), img.width / CANVAS
        peak = max(sample(img, (CANVAS / 2 + r * math.sin(a)) * s, (CANVAS / 2 - r * math.cos(a)) * s))
        ends = arc_ends(img, tip_start, tip_end, r, peak / 2)
        off = [None if g is None else math.radians(g - want) * r for g, want in zip(ends, (tip_start, tip_end))]
        sc.r.check(all(o is not None and abs(o) <= 1 for o in off), f"{title}: tips at {tip_start % 360:.2f}° / the hour"
                   f" hand {tip_end % 360:.2f}° (off by {', '.join('-' if o is None else f'{o:+.1f}' for o in off)} px)")


def s_hide_long_events(sc):
    """An event running for days: with "Hide long events" off, its arc (almost the whole ring) and "Now";
    on (the default), nothing at all."""
    start = -26 * 60  # started 26h ago, ongoing for days
    sc.add("Vacation", start, 3 * 24 * 60)
    try:
        put_settings(hide_long_events=False)
        state = refresh()
        sc.expect_slots(state, [("Vacation", r"Now")])
        ring, mh = sc.shot("_1_shown")
        sc.expect_ring(ring, [(start + 60 * 6, "theme"), (start + 60 * 12, "theme")], mh)
        put_settings(hide_long_events=True)
        state = refresh()
        sc.expect_slots(state, [])
        hidden, mh = sc.shot("_2_hidden")
        sc.expect_ring(hidden, [(start, "black"), (start + 60 * 6, "black"), (start + 60 * 12, "black")], mh)
    finally:
        put_settings(hide_long_events=True)


def s_timeline(sc):
    """The timeline, without a republish in between: at one full minute "Ending" ends (its arc goes),
    "First" starts, and "Second", now within the countdown, takes the focus from it (color and name)."""
    switch = sc.full_minute(1)
    sc.add("Ending", -30, switch)
    sc.add("First", switch, switch + 20)
    sc.add("Second", switch + 20, switch + 40)
    state = refresh()
    sc.expect_slots(state, [("First", r"in [12] min"), ("Ending", None), ("Second", None)])
    img, mh = sc.shot("_1_before")
    sc.expect_ring(img, [(-15, "gray"), (switch + 10, "theme"), (switch + 30, "gray")], mh)
    advance_to(sc.at(switch))
    img, mh = sc.shot("_2_after")
    sc.expect_ring(img, [(-15, "black"), (switch + 10, "gray"), (switch + 30, "theme")], mh)
    label_colors(sc, img, "accent")
    sc.r.check(not read_slot_logs(), "the switch came from the timeline (no republish in between)")


def s_no_permission(sc):
    sc.add("Secret", 60, 120)
    sh(f"pm revoke {PKG} android.permission.READ_CALENDAR")
    try:
        state = refresh()
        sc.r.check(state.get(0) == {"no_permission": True}, f"slot 0 reports no permission (got {state.get(0)})")
        img, mh = sc.shot()
        sc.expect_ring(img, [(90, "black")], mh)
        s = img.width / CANVAS
        sh(f"input tap {round(225 * s)} {round(182 * s)}")
        time.sleep(3)
        top = sh("dumpsys activity activities | grep -E 'topResumedActivity|ResumedActivity:' | head -2")
        sc.r.check("SettingsActivity" in top or "permissioncontroller" in top,
                   f"tap on the text opens the permission flow (top: {top.strip()[:120]})")
    finally:
        sh("input keyevent KEYCODE_BACK")
        time.sleep(1)
        sh("input keyevent KEYCODE_BACK")
        sh(f"pm grant {PKG} android.permission.READ_CALENDAR")
        wake()


# ---------------------------------------------------------------------------- scenarios: text and date

def s_label_colors(sc):
    """An upcoming event: its arc in the accent color, a white time range over the accent-colored title, in
    every font weight and in the large size (with the day still in the middle of the date row). The
    countdown's color: s_overlap_countdown, s_timeline, s_system_font."""
    sc.add("Color check", 90, 150)
    try:
        for weight, size in [(w, "regular") for w in WEIGHTS] + [(DEFAULT_WEIGHT, "large")]:
            put_settings(font_weight=weight.upper(), font_size=size.upper())
            state = refresh()
            sc.r.check(published("font_size") == size, f"{weight}, {size}: size published (words {WORDS})")
            sc.expect_slots(state, [("Color check", time_range(sc, 90, 150))])
            name = weight if size == "regular" else f"{weight}_{size}"
            img, mh = sc.shot(f"_{name}")
            if weight == WEIGHTS[0]:
                sc.expect_ring(img, [(120, "theme"), (60, "black"), (180, "black")], mh)
            label_colors(sc, img, "white")
            if size != "regular":
                check_date(sc, img, False, f"{name} date")
    finally:
        put_settings(font_weight=DEFAULT_WEIGHT.upper(), font_size="REGULAR")


def s_system_font(sc):
    """The system font: the date row (its colors, the day in the middle) and the countdown above the title
    (accent-colored, centred), measured in that font. look_system_font compares the fonts by eye."""
    sc.add("Gym", 40, 100)
    try:
        put_settings(system_font=True)
        state = refresh()
        sc.r.check(published("system_font") is True, f"system font on published (words {WORDS})")
        sc.expect_slots(state, [("Gym", r"in (39|40) min")])
        img, _ = sc.shot()
        check_date(sc, img, False, "system font date")
        label_colors(sc, img, "accent")
    finally:
        put_settings(system_font=False)


def s_date_format(sc):
    try:
        for alt in (False, True):
            put_settings(alt_date_format=alt)
            refresh()
            sc.r.check(published("alt_date_format") == alt, f"alt date {alt} published (words {WORDS})")
            img, _ = sc.shot(f"_{'alt' if alt else 'normal'}")
            check_date(sc, img, alt, "alt" if alt else "normal")
    finally:
        put_settings(alt_date_format=False)


def s_date_language(sc):
    """The date and the time string ('in 20 Min', 'Jetzt') in the date language: an event starting within the
    hour, then the running one alone."""
    sc.add("Running", -30, 60)
    sc.add("Soon", 20, 50)
    try:
        names = {  # weekday names Mon..Sun, month names Jan..Dec (short standalone, without dots, capitalized),
            # the time string's "now" (white) and countdown (accent; minutes as \d+), by language tag
            "Deutsch": ("de", "Mo Di Mi Do Fr Sa So", "Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez",
                        "Jetzt", "in % Min"),
            "Français": ("fr", "Lun Mar Mer Jeu Ven Sam Dim", "Janv Févr Mars Avr Mai Juin Juil Août Sept Oct Nov Déc",
                         "En cours", "dans % min"),
            "English": ("en", "Mon Tue Wed Thu Fri Sat Sun", "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec",
                        "Now", "in % min"),
        }
        for name, (tag, weekdays, months, now, countdown) in names.items():
            today = device_now()
            weekday, month = weekdays.split()[today.weekday()], months.split()[today.month - 1]
            put_settings(date_language=tag)
            state = refresh()
            d = state.get("date") or {}
            sc.r.check((d.get("weekday"), d.get("month")) == (weekday, month),
                       f"{name}: published {weekday!r} / {month!r}, no dots (got {d})")
            sc.expect_slots(state, [("Soon", re.escape(countdown).replace("%", r"\d+")), ("Running", None)])
            got = state.get(0) or {}
            sc.r.check(got.get("accent") == "true", f"{name}: the countdown accent-colored (got {got.get('accent')})")
            img, _ = sc.shot(f"_{name[:2].lower()}")
            check_date(sc, img, False, name)
            label_colors(sc, img, "accent")
            put_settings(countdown="OFF")  # the running one keeps the focus: its "now"
            state = refresh()
            sc.expect_slots(state, [("Running", re.escape(now)), ("Soon", None)])
            sc.r.check((state.get(0) or {}).get("accent") == "false", f"{name}: {now!r} white")
            put_settings(countdown="MIN_60")
    finally:
        put_settings(date_language="", countdown="MIN_60")


def s_event_time(sc):
    """"Event time" (app settings, not in the published words): a 15 min countdown with the start time, the exact
    time of the running event (white), then the countdown off: the running one keeps the focus."""
    sc.add("Running", -30, 60)
    start = sc.full_minute(20)
    sc.add("Soon", start, start + 30)
    try:
        put_settings(countdown="MIN_15", countdown_start_time=True, exact_ongoing_time=True)
        state = refresh()
        sc.expect_slots(state, [("Running", time_range(sc, -30, 60)), ("Soon", None)])
        sc.r.check((state.get(0) or {}).get("accent") == "false", "running: its time range white")
        img, mh = sc.shot("_1_running")
        sc.expect_ring(img, [(-15, "theme"), (start + 15, "gray_on_theme")], mh)
        label_colors(sc, img, "white")
        advance_to(sc.at(start - 15))
        img, mh = sc.shot("_2_countdown")
        sc.expect_ring(img, [(-15, "gray"), (start + 15, "gray_on_theme")], mh)
        label_colors(sc, img, "accent")
        state = refresh()
        sc.expect_slots(state, [("Soon", rf"in 1[45] min \({sc.at(start):%H:%M}\)"), ("Running", None)])
        put_settings(countdown="OFF")
        state = refresh()
        sc.expect_slots(state, [("Running", time_range(sc, -30, 60)), ("Soon", None)])
        img, _ = sc.shot("_3_off")
        label_colors(sc, img, "white")
    finally:
        put_settings(**EVENT_TIME_DEFAULT)


EVENT_TIME_DEFAULT = dict(countdown="MIN_60", countdown_start_time=False, exact_ongoing_time=False)


# ---------------------------------------------------------------------------- scenarios: hands, ring and dial measured

HANDS_DEFAULT = dict(hand_width="DEFAULT", hour_hand_length="DEFAULT", ring_width="DEFAULT")


def s_hands_and_ring(sc):
    """The slider settings of "Hands" and "Ring": every published step draws the hand / ring width it stands for."""
    sc.keep_hands_apart()
    sc.add("Ring", 120, 240)  # focused (accent)
    sc.add("Later", 360, 480)  # gray
    sc.add("Short", 600, 605)  # gray, shorter than its two caps: a dot
    cases = [("thin", "short", "thinner"), ("default", "default", "default"), ("thick", "long", "thicker")]
    try:
        for width, length, ring in cases:
            name = f"{width}_{length}_{ring}"
            put_settings(hand_width=width.upper(), hour_hand_length=length.upper(), ring_width=ring.upper())
            refresh()
            got = [published(k) for k in ("hand_width", "hour_hand_length", "ring_width")]
            sc.r.check(got == [width, length, ring], f"{name}: published (got {got})")
            img, _ = sc.shot(f"_{name}")
            hour, minute = hand_angles(sc.shot_time)
            t = RING_WIDTH_PX[RING_WIDTHS.index(ring)]
            for offset, what in ((180, "accent arc"), (420, "gray arc")):
                angle = (sc.minute_of_day(offset) / 4 + 180) % 360
                if apart(angle, hour, 6) and apart(angle, minute, 6):
                    got_t = run_through(img, angle, RING_OUTER - t / 2, threshold=48)  # gray arc: ~96
                    sc.r.check(abs(got_t - t) <= 1.5, f"{name}: {what} {t} px thick (got {got_t:g})")
            # The round caps end where the hour hand points at the event's start / end (whole minutes,
            # as the app sends them), measured on the stroke's centre line, at half the arc's brightness.
            # An event shorter than its caps is a dot that starts on time.
            r = RING_OUTER - t / 2
            for (begin, finish), what in (((120, 240), "accent arc"), ((360, 480), "gray arc"), ((600, 605), "dot")):
                start = math.floor(sc.minute_of_day(begin)) / 4 + 180
                end = start + max((finish - begin) / 4, 2 * cap_inset(t) + MIN_SWEEP)
                if not all(apart(a, h, 8) for a in (start, end) for h in (hour, minute)):
                    sc.r.check(True, f"{name}: {what} ends skipped (a hand near them)")
                    continue
                a, s = math.radians((start + end) / 2), img.width / CANVAS
                peak = max(sample(img, (CANVAS / 2 + r * math.sin(a)) * s, (CANVAS / 2 - r * math.cos(a)) * s))
                got = arc_ends(img, start, end, r, peak / 2)
                off = [None if g is None else math.radians(g - want) * r for g, want in zip(got, (start, end))]
                sc.r.check(all(o is not None and abs(o) <= 1 for o in off), f"{name}: {what} starts / ends on its minutes"
                           f" (off by {', '.join('-' if o is None else f'{o:+.1f}' for o in off)} px)")
            if apart(hour, minute, 20):
                lit, _ = across(img, minute, 140)
                want = MINUTE_STROKE[width]
                sc.r.check(abs(lit - want) <= 1.5, f"{name}: minute hand {want} px wide (got {lit:g})")
                lit, extent = across(img, hour, 0.6 * HOUR_LENGTH[length])
                want_w, want_lit = HOUR_HOLE + 2 * HOUR_STROKE[width], 2 * HOUR_STROKE[width]
                sc.r.check(abs(extent - want_w) <= 2 and abs(lit - want_lit) <= 2,
                           f"{name}: hour hand {want_w} px wide, strokes {want_lit} px (got {extent:g} / {lit:g})")
                # Outer edge of the stroke on the hand's axis (the hole is unlit there).
                _, tip = radial(img, hour, HOUR_LENGTH[length] - HOUR_STROKE[width] / 2, 200)
                sc.r.check(abs(tip - HOUR_LENGTH[length]) <= 2, f"{name}: hour hand {HOUR_LENGTH[length]} px long (got {tip:g})")
            else:
                sc.r.check(True, f"{name}: hand checks skipped (hands on top of each other)")
    finally:
        put_settings(**HANDS_DEFAULT)


DIAL_DEFAULT = {"dial_major": "NUMBERS", "dial_minor": "DASHES", "dial_current_hour": False,
                "dial_upcoming_hour": False, "dial_upright": False, "dial_scale": "DEFAULT"}


def s_dial(sc):
    """The "Dial" settings: the marks of the major and the minor hours and the current / upcoming
    hour's white numbers, with upright numbers and every font weight too; the dial circle's radius. How the numbers
    are turned, how heavy they are and the 24 / 0 at midnight: look_dial_numbers, look_dial_midnight."""
    cases = [  # major, minor, current, upcoming, upright, font weight (a lone regular 1 has about as little ink as a dash)
        ("numbers", "dashes", False, False, False, "regular"),
        ("numbers", "dots", False, False, False, "bold"),
        ("numbers", "numbers", False, False, True, "semibold"),
        ("dashes", "dashes", True, False, False, "semibold"),
        ("dots", "none", True, True, True, "semibold"),
        ("none", "none", True, True, False, "bold"),
        ("dashes", "numbers", False, True, False, "semibold"),
    ]
    keys = ("dial_major", "dial_minor", "dial_current_hour", "dial_upcoming_hour", "dial_upright", "font_weight")
    try:
        for case in cases:
            major, minor, current, upcoming, upright, weight = case
            name = "_".join([major, minor] + [k[5:] for k, on in zip(keys[2:5], case[2:5]) if on]
                            + ([weight] if weight != DEFAULT_WEIGHT else []))
            put_settings(**{k: v.upper() if isinstance(v, str) else v for k, v in zip(keys, case)})
            refresh()
            got = tuple(published(k) for k in keys)
            sc.r.check(got == case, f"{name}: published (got {got})")
            img, _ = sc.shot(f"_{name}")
            check_dial(sc, img, name, major, minor, current, upcoming)

        # The dial's "Size": the dial circle's radius, measured at a dash (same size at every step), and
        # the event ring's outer edge, which moves with it.
        sc.keep_hands_apart()
        sc.add("Ring", 120, 240)
        for scale, radius, ring_outer in zip(DIAL_SCALES, DIAL_RADII, RING_OUTERS):
            put_settings(**{**DIAL_DEFAULT, "dial_scale": scale.upper()})
            refresh()
            sc.r.check(published("dial_scale") == scale, f"scale {scale}: published (got {published('dial_scale')})")
            img, _ = sc.shot(f"_scale_{scale}")
            minute = hand_angles(sc.shot_time)[1]
            angle = next(hour_angle(h) for h in (9, 15, 3, 21) if apart(hour_angle(h), minute, 20))
            lit = [r / 4 for r in range(4 * (radius - 14), 4 * (radius + 14)) if lit_along(img, angle, r / 4, 0)] or [0]
            inner, outer = lit[0], lit[-1]
            sc.r.check(abs((inner + outer) / 2 - radius) <= 1 and abs(outer - inner - TICK_SIZE["dashes"][1]) <= 2,
                       f"scale {scale}: dash at radius {radius} ({inner:.1f} ... {outer:.1f} px)")
            angle = (sc.minute_of_day(180) / 4 + 180) % 360
            hour, minute = hand_angles(sc.shot_time)
            if apart(angle, hour, 6) and apart(angle, minute, 6):
                edge = radial(img, angle, ring_outer - RING_WIDTH_DEFAULT / 2, ring_outer + 10)[1]
                sc.r.check(abs(edge - ring_outer) <= 1, f"scale {scale}: ring's outer edge at {ring_outer} (got {edge:g})")
    finally:
        put_settings(**DIAL_DEFAULT, font_weight=DEFAULT_WEIGHT.upper())


# ---------------------------------------------------------------------------- scenarios: daylight and the alarm

BERLIN = "52.52,13.40"
DAY_COLOR = 0x1C  # the day's track on the ring (DAY_COLOR in tools/gen_watchface.py)


def s_daylight(sc):
    """'Daylight' for Berlin: the date slot publishes sunrise and length, the ring shows the day between them."""
    try:
        put_settings(daylight=True, place=BERLIN)
        d = refresh().get("date") or {}
        rise, length = int(d.get("sunrise", -1)), int(d.get("daylight", -1))
        # Its middle is solar noon: 12:00 local mean time at 13.4 deg east, +-16 min (equation of time).
        offset = sc.now.utcoffset().total_seconds() / 60
        noon = 720 + offset - 4 * 13.40
        sc.r.check(300 < length < 1200 and abs(rise + length / 2 - noon) < 20,
                   f"published sunrise {fmt_mod(rise)}, {length} min of daylight around solar noon {fmt_mod(noon)} (got {d})")
        img, _ = sc.shot("_1_on")
        hour_hand, minute_hand = hand_angles(sc.shot_time)
        for minute, want, what in ((720, (DAY_COLOR - 6, DAY_COLOR + 6), "noon: the day's gray"),
                                   (0, (0, 3), "midnight: black"),
                                   (rise - 45, (0, 4), "before dawn: black"),
                                   (rise - 20, (DAY_COLOR / 2 - 6, DAY_COLOR / 2 + 6), "dawn: half faded in"),
                                   (rise + 5, (DAY_COLOR - 6, DAY_COLOR + 6), "just after sunrise: the day's full gray")):
            angle = (minute / 4 + 180) % 360
            if not (apart(angle, hour_hand, 8) and apart(angle, minute_hand, 8)):
                sc.r.check(True, f"ring {fmt_mod(minute)} skipped (under a hand)")
                continue
            got = max(sample(img, *ring_point(img, minute)))
            sc.r.check(want[0] <= got <= want[1], f"ring {fmt_mod(minute)}, {what} (got {got:.0f}, want {want})")
        put_settings(daylight=False)
        d = refresh().get("date") or {}
        sc.r.check(d.get("daylight") == "0", f"off: no daylight published (got {d})")
        img, _ = sc.shot("_2_off")
        angle = 0  # noon
        if apart(angle, hour_hand, 8) and apart(angle, minute_hand, 8):
            got = max(sample(img, *ring_point(img, 720)))
            sc.r.check(got <= 3, f"off: the ring is black at noon (got {got:.0f})")
    finally:
        put_settings(daylight=False, place="")


def s_alarm(sc):
    """'Upcoming alarm': a real alarm (the system's next alarm clock, set by the debug receiver), published by the date slot and drawn as a gray
    dot on the ring, 4 px smaller than the ring is wide; nothing when switched off."""
    t = sc.at(150).replace(second=0, microsecond=0)  # 2.5 h ahead: never under the hands at the shot
    minute = t.hour * 60 + t.minute
    try:
        set_alarm(t)
        time.sleep(2)
        put_settings(show_alarm=True)
        d = refresh().get("date") or {}
        sc.r.check(d.get("alarm") == str(minute), f"published alarm {fmt_mod(minute)} (got {d})")
        img, _ = sc.shot("_1_on")
        got = classify(sample(img, *ring_point(img, minute)))
        sc.r.check(got == "gray", f"ring {fmt_mod(minute)}: the gray dot (got {got})")
        s, a = img.width / CANVAS, math.radians((minute / 4 + 180) % 360)
        radial = [r for r in range(RING_OUTER - max(RING_WIDTH_PX) - 4, RING_OUTER + 5)  # the ring only, not the dial
                  if max(img.getpixel((int((CANVAS / 2 + r * math.sin(a)) * s), int((CANVAS / 2 - r * math.cos(a)) * s)))) > 48]
        want = RING_WIDTH_DEFAULT - ALARM_INSET
        sc.r.check(abs(len(radial) - want) <= 1, f"dot {len(radial)} px wide (want {want} +-1, whole pixels)")
        put_settings(show_alarm=False)
        d = refresh().get("date") or {}
        sc.r.check(d.get("alarm") == "none", f"off: no alarm published (got {d})")
        img, _ = sc.shot("_2_off")
        got = classify(sample(img, *ring_point(img, minute)))
        sc.r.check(got == "black", f"off: ring {fmt_mod(minute)} black (got {got})")
    finally:
        put_settings(show_alarm=False)
        set_alarm(None)  # must not ring later


# ---------------------------------------------------------------------------- scenarios: the real settings screens

def s_settings_ui(sc):
    """The real settings screens: the Font screen (weight and size), the AOD screen with its date pick, the date language list, "Event
    time", the slider pages of "Hands" and "Ring", "Dial" and the daylight on "Ring"."""
    sc.add("UI check", 60, 120)
    try:
        set_font_ui("Bold", "Large")
        state = refresh()
        got = [published(k) for k in ("font_weight", "font_size")]
        sc.r.check(got == ["bold", "large"], f"Font screen: bold, large published (got {got})")
        set_aod_ui({"Hour hand", "Minute hand", "Day"})
        state = refresh()
        sc.r.check(published("aod_day") and not published("aod_date"),
                   f"AOD screen: Day switch published (words {WORDS})")
        set_date_language_ui("Deutsch")
        state = refresh()
        d = state.get("date") or {}
        sc.r.check(d.get("weekday", "").lower() in {"mo", "di", "mi", "do", "fr", "sa", "so"},
                   f"language list: German weekday published (got {d})")
        grayed = set_event_time_ui()
        sc.r.check(grayed, "Countdown screen: \"Display event start time\" grayed out while the countdown is off")
        prefs = stored_prefs()
        got = [prefs.get(k) for k in ("countdown", "countdown_start_time", "exact_ongoing_time")]
        sc.r.check(got == ["MIN_15", "true", "true"], f"Event time: 15 min, start time, exact time stored (got {got})")
        state = refresh()
        sc.expect_slots(state, [("UI check", time_range(sc, 60, 120))])  # 60 min away: no countdown
        set_hands_ui()
        state = refresh()
        got = [published(k) for k in ("hand_width", "hour_hand_length", "ring_width")]
        sc.r.check(got == ["thick", "default", "thicker"], f"slider pages: thick hands, thicker ring published (got {got})")
        set_dial_ui()
        state = refresh()
        got = [published(k) for k in ("dial_major", "dial_minor", "dial_current_hour")]
        sc.r.check(got == ["dots", "dashes", True], f"Dial screens: dots at the even hours, current hour published (got {got})")
        set_daylight_ui()
        d = refresh().get("date") or {}
        sc.r.check(int(d.get("daylight", 0)) > 0, f"Ring screen: daylight switched on, place found, daylight published (got {d})")
        sc.shot()
    finally:
        put_settings(font_weight=DEFAULT_WEIGHT.upper(), font_size="REGULAR", date_language="", daylight=False, place="", **HANDS_DEFAULT, **DIAL_DEFAULT,
                     **EVENT_TIME_DEFAULT)
        put_settings(**aod(*HANDS))


def set_font_ui(weight, size):
    """Text & date -> Font: pick a weight and a size (labels that are on the screen once: not "Regular"), back."""
    open_settings()
    try:
        ui_tap("Text & date")
        ui_tap("Font")
        ui_tap(weight)
        ui_tap(size)
        ui_back("System font", "Date language")
    finally:
        close_settings()


def set_aod_ui(on):
    """Set the AOD switches (labels in `on` on, the rest off) through the real UI: all off first,
    then switch on the ones in `on` on the AOD screen. "Day" and "Date" are one pick there (Date wins)."""
    put_settings(**aod())
    open_settings()
    try:
        ui_tap("Always-on display")
        ui_wait("Hour hand")
        for part in AOD_PARTS:
            if part in on and part not in ("Day", "Date"):
                ui_tap(part)
        if on & {"Day", "Date"}:
            ui_tap("Date")
            ui_tap("Full date" if "Date" in on else "Day only")  # picks it and closes the list
            ui_wait("Minute hand", "Event time")
    finally:
        close_settings()


def set_date_language_ui(name):
    open_settings()
    try:
        ui_tap("Text & date")
        ui_tap("Date language")
        ui_tap(name)  # picks the language and closes the list
        ui_wait("Font", "System font", "Date", "Event time", "Countdown")
    finally:
        close_settings()


def set_event_time_ui():
    """Text & date -> Countdown: 15 min with "Display event start time" (which Off grays out: returns whether it
    did), then "Exact time of ongoing event"."""
    open_settings()
    try:
        ui_tap("Text & date")
        ui_tap("Countdown")
        ui_tap("15 min")
        ui_tap("Display event start time")
        ui_tap("Off")  # last in the list: the switch may scroll out of sight
        time.sleep(0.5)
        ui_scroll_to("Display event start time")
        grayed = ui_enabled("Display event start time") is False
        ui_tap("15 min")
        ui_back("Exact time of ongoing event", "Date language", "Font")
        ui_tap("Exact time of ongoing event")
        return grayed
    finally:
        close_settings()


def set_hands_ui():
    """Through the slider pages: hands one step thicker ("Hands"), the ring one step ("Ring")."""
    put_settings(**HANDS_DEFAULT)
    open_settings()
    try:
        ui_tap("Hands")
        ui_tap("Width")
        ui_wait("Hand width")
        ui_press("Increase")
        ui_back("Hour hand length")
        ui_back("Ring")
        ui_tap("Ring")
        ui_tap("Width")
        ui_wait("Ring width")
        ui_press("Increase")
    finally:
        close_settings()


def set_dial_ui():
    """Through the "Dial" screen: dots at the even hours (its own list), current hour."""
    put_settings(**DIAL_DEFAULT)
    open_settings()
    try:
        ui_tap("Dial")
        ui_tap("Even hours")
        ui_tap("Dots")
        ui_back("Odd hours")
        ui_tap("Highlight current hour")
    finally:
        close_settings()


def set_daylight_ui():
    """Through the "Ring" screen: switch "Daylight on the ring" on (without a place yet, that looks it up), the
    location fed to the emulator's GPS while the screen looks it up (an app with coarse access only gets it from
    there); the "Update location" button shows it."""
    put_settings(daylight=False, place="")
    sh(f"pm grant {PKG} android.permission.ACCESS_COARSE_LOCATION")
    open_settings()
    try:
        ui_tap("Ring")
        ui_tap("Daylight on the ring")
        for _ in range(12):
            adb("emu", "geo", "fix", "13.405", "52.52")
            time.sleep(1.5)
            if any("°" in text for text in ui_texts()[0]):
                break
    finally:
        close_settings()


SCENARIOS = [
    ("00_slot_bindings", s_slot_bindings),
    ("01_empty", s_empty),
    ("02_ongoing", s_ongoing),
    ("03_overlap_countdown", s_overlap_countdown),
    ("04_gray_overlap", s_gray_overlap),
    ("05_more_than_six", s_more_than_six),
    ("06_filtered", s_filtered),
    ("07_ring_wrap", s_ring_wrap),
    ("08_past_window", s_past_window),
    ("09_hide_long_events", s_hide_long_events),
    ("10_timeline", s_timeline),
    ("11_no_permission", s_no_permission),
    ("12_label_colors", s_label_colors),
    ("13_system_font", s_system_font),
    ("14_date_format", s_date_format),
    ("15_date_language", s_date_language),
    ("16_event_time", s_event_time),
    ("17_hands_and_ring", s_hands_and_ring),
    ("18_dial", s_dial),
    ("19_daylight", s_daylight),
    ("20_alarm", s_alarm),
    ("21_settings_ui", s_settings_ui),
]


# ---------------------------------------------------------------------------- looks

# Every setting at its default, as put_settings takes it: a look's touched settings go back to these.
DEFAULT_SETTINGS = {**{key: default.upper() if isinstance(default, str) else default
                       for key, (*_, default) in LAYOUT.items()},
                    "date_language": "", "hide_long_events": True, "daylight": False, "place": "", "show_alarm": False,
                    **EVENT_TIME_DEFAULT}
DATE = View("date", (105, 88, 345, 138))
COMPLICATION = View("complication", (COMP_X - 12, COMP_Y - 12, COMP_X + COMP_SIZE + 12, COMP_Y + COMP_SIZE + 12))
SIX = View("the 6 (5, 7)", (0, 150, 75, 300))
EIGHTEEN = View("the 18 (17, 19)", (375, 150, 450, 300))


LOOKS = [
    Look("look_next_day",
         events=(("Night", 180, 240),),
         frames=(Frame("today", at="20:20"), Frame("tomorrow", at="22:20")),
         views=(View("label + title", TEXT_BOX),),
         expect=("'today' (20:20): above the title 'Night' the time range 23:20 to 00:20 (the two times joined by a dash without spaces), centred on the face, in"
                 " white, nothing after the time range.",
                 "'tomorrow' (22:20): the time range 01:20 to 02:20 (written the same way) in white, centred on the face just like 'today' (its"
                 " middle over the middle of the title), and a white '+1' after it, one space apart.",
                 "In both: the title 'Night' and the event's arc on the ring are lavender, the time string has no lavender.")),
    Look("look_countdown_start_time",
         events=(("Soon", 10, 40),),
         settings={"countdown": "MIN_15", "countdown_start_time": True},
         frames=(Frame("english"), Frame("french", {"date_language": "fr"}),
                 Frame("french_bold", {"date_language": "fr", "font_weight": "BOLD"})),
         views=(View("label + title", TEXT_BOX),),
         expect=("Above the lavender title 'Soon' one line, all of it lavender (no white), centred on the face: the"
                 " countdown and, one space after it, the event's start time in brackets: 'in 10 min (14:05)' or so in"
                 " 'english', 'dans 10 min (14:05)' in 'french' and 'french_bold'.",
                 "The whole line is there in every frame (no ellipsis), well inside the event ring.",
                 "'french_bold': the line and the title clearly heavier than in 'french'.")),
    Look("look_daylight",
         events=(("Dinner", 120, 180), ("Run", 660, 720)),
         settings={"daylight": True, "place": BERLIN},
         frames=(Frame("evening", at="20:30"), Frame("morning", at="09:15")),
         views=(View("ring, left", (0, 60, 160, 390)), View("ring, right", (290, 60, 450, 390))),
         expect=("The day in Berlin is a very faint band on the ring, under the event arcs, the night black; each end"
                 " fades in before sunrise and out after sunset, softly, at full strength from sunrise to sunset (in December"
                 " about 08:15 and 15:55, in June about 04:45 and 21:30).",
                 "It stays in the background: the event arcs, the hands and the dial numbers read as before.")),
    Look("look_font_weight",
         events=(("Weight check with a title too long for one line", 60, 120),),
         frames=tuple(Frame(w, {"font_weight": w.upper()}) for w in WEIGHTS),
         views=(DATE, View("label + title", TEXT_BOX), View("dial", (345, 110, 450, 340))),
         expect=("From 'regular' over 'semibold' to 'bold' the date, the time string ('in 60 min'), the event title and"
                 " the dial numbers get heavier step by step (thicker strokes), all of them together, in the same places"
                 " (the heavier title is wider, so its ellipsis may come a letter earlier).",
                 "In every frame the title is one centred line ending in an ellipsis (...) well inside the event ring"
                 " (no letter touches the ring or runs under the dial numbers), as heavy as the date above it; the"
                 " letters are clean, not doubled or blurred.")),
    Look("look_font_size",
         events=(("Size check with a title too long for one line", 60, 120),),
         frames=(Frame("regular", {"font_size": "REGULAR"}, complication=(BATTERY, RANGED_VALUE)),
                 Frame("large", {"font_size": "LARGE"}, complication=(BATTERY, RANGED_VALUE)),
                 Frame("large_bold", {"font_size": "LARGE", "font_weight": "BOLD"}, complication=(BATTERY, RANGED_VALUE)),
                 Frame("large_system", {"font_size": "LARGE", "system_font": True}, complication=(BATTERY, RANGED_VALUE))),
         views=(DATE, View("label + title", TEXT_BOX), View("dial", (345, 110, 450, 340)), COMPLICATION),
         expect=("'large': the date, the time string ('in 60 min'), the event title, the complication's value and the dial numbers"
                 " are all a little larger than in 'regular' (a few percent, the same for all of them), equally heavy,"
                 " in the same places: each line keeps its middle, the day number stays in the middle of the face.",
                 "In every frame nothing is cut off at the top or bottom, the lines don't touch each other, the title"
                 " is one centred line ending in an ellipsis (...) inside the event ring, and the dial numbers sit on"
                 " the dial circle between the ticks, centred on their hour.",
                 "'large_bold' is 'large', heavier; 'large_system' is 'large' in the watch's system font.")),
    Look("look_system_font",
         events=(("Font check", 60, 120),),
         frames=(Frame("quicksand", {"system_font": False}), Frame("system", {"system_font": True}),
                 Frame("system_regular", {"system_font": True, "font_weight": "REGULAR"}),
                 Frame("system_bold", {"system_font": True, "font_weight": "BOLD"})),
         views=(DATE, View("label + title", TEXT_BOX), View("dial", (345, 110, 450, 340))),
         expect=("'quicksand': date, label, title and dial numbers in Quicksand: rounded, geometric letters.",
                 "'system': all of them in another typeface, the watch's system font (Roboto-like, narrower), complete,"
                 " in the same places and colors as in 'quicksand'.",
                 "'system_regular' is lighter and 'system_bold' heavier than 'system' (all texts and the dial"
                 " numbers), in the same typeface.")),
    Look("look_date_formats",
         frames=(Frame("normal", {"alt_date_format": False}), Frame("alt", {"alt_date_format": True})),
         views=(DATE,),
         expect=("'normal': the weekday in white, then the day and the month in lavender (like 'Tue 1 Dec').",
                 "'alt': the month and the day in lavender, then the weekday in white (like 'Dec 1 Tue').",
                 "In both: one space between the words, about as wide on both sides of the day; the day number"
                 " in the middle of the face.")),
    Look("look_aod_modes",
         events=(("Next", 30, 90), ("Gym", 180, 300)),
         frames=(Frame("hands", aod(*HANDS), ambient=True),
                 Frame("day", aod(*HANDS, "Day"), ambient=True),
                 Frame("date", aod(*HANDS, "Date"), ambient=True),
                 Frame("date_alt", {**aod(*HANDS, "Date"), "alt_date_format": True}, ambient=True),
                 Frame("current_hour", aod(*HANDS, "Current hour"), ambient=True),
                 Frame("upcoming_hour", aod(*HANDS, "Upcoming hour"), ambient=True),
                 Frame("everything", aod(*AOD_PARTS), ambient=True),
                 Frame("nothing", aod(), ambient=True)),
         expect=("Every frame is the AOD face (dimmed on the emulator): no gray dial numbers or ticks, no gray arc"
                 " (the 'Gym' event), only what the frame's AOD switches name.",
                 "'hands': the two hands, nothing else.",
                 "'day': the hands and the day number alone, in the middle of the face where the date row is.",
                 "'date': the hands and the whole date (like 'Tue 1 Dec'); 'date_alt': the date as 'Dec 1 Tue'.",
                 "'current_hour': the hands and one number on the dial, the hour the hour hand is in;"
                 " 'upcoming_hour': the hands and the next hour's number instead.",
                 "'everything': the hands, the date, the event's time ('in 30 min' or so) and title ('Next'), its"
                 " arc in the accent color, the current and the upcoming hour's numbers; nothing below the centre"
                 " (the complication slot is empty).",
                 "'nothing': the screen is completely black.")),
    Look("look_dial_numbers",
         settings={"dial_minor": "NUMBERS"},
         frames=(Frame("night", at="05:30"), Frame("day", at="06:30"), Frame("upright", {"dial_upright": True})),
         views=(SIX, EIGHTEEN),
         expect=("All 24 hours have a gray number (the 24 at the bottom); none is upside down in any frame.",
                 "'night' (05:30): the 6 and the 18 are turned like the lower numbers next to them (the 5, the 19):"
                 " their heads toward the centre.",
                 "'day' (06:30): the 6 and the 18 are turned like the upper numbers next to them (the 7, the 17):"
                 " their heads toward the edge.",
                 "'upright': every number stands upright, the 6 and the 18 too.")),
    Look("look_dial_midnight",
         settings={"dial_major": "DASHES", "dial_current_hour": True, "dial_upcoming_hour": True},
         frames=(Frame("23h", at="23:05"), Frame("midnight", at="00:05")),
         views=(View("bottom", (130, 380, 320, 450)),),
         expect=("Dashes at every hour (one may be under the minute hand) except two, where a white number stands"
                 " instead.",
                 "'23h' (23:05): the two white numbers are the 23 and, at the bottom, the 24.",
                 "'midnight' (00:05): the two white numbers are a 0 at the bottom (not a 24) and the 1.")),
    Look("look_complication",
         frames=(Frame("heart_rate", at="05:45", complication=(HEART_RATE, SHORT_TEXT)),
                 Frame("battery", complication=(BATTERY, RANGED_VALUE)),
                 Frame("aod_off", {"aod_complication": False}, ambient=True, complication=(BATTERY, RANGED_VALUE)),
                 Frame("aod_on", {"aod_complication": True}, ambient=True, complication=(BATTERY, RANGED_VALUE))),
         views=(COMPLICATION,),
         expect=("'heart_rate': below the centre a small gray title (like 'BPM') over a white number, centred in the slot.",
                 "'battery': a battery icon over a white '100' (or the level), inside a thin gray ring that is open"
                 " at the bottom.",
                 "'aod_off': the AOD face shows no complication; 'aod_on': it shows the battery (icon, value and"
                 " its gauge).")),
]


def take(cal, look):
    """A look's screenshots, taken as it defines them (see Frame): what doesn't work out on the way
    (settings not published, a data source not set, AOD not reached) is a setup error, not a verdict."""
    r = Result(f"looks/{look.name}")
    sc = Scenario(cal, r)
    taken = Taken(look)
    touched = set(look.settings).union(*(frame.settings for frame in look.frames))
    slot = None  # the complication in the user's slot
    try:
        for i, frame in enumerate(look.frames):
            if frame.at:
                advance_to(next_time(frame.at), after=1)
            if i == 0 or frame.at:
                clear_events(cal)
                sc.now = device_now()
                for title, begin, end in look.events:
                    sc.add(title, begin, end)
            settings = {**{k: DEFAULT_SETTINGS[k] for k in touched}, **look.settings, **frame.settings}
            if settings:
                put_settings(**settings)
            if frame.complication != slot:
                if slot:
                    set_complication(*slot, "unset-complication")
                if frame.complication and not set_complication(*frame.complication):
                    taken.errors.append(f"{frame.name}: {frame.complication[0]} not set into the user's slot")
                slot = frame.complication
            refresh()
            wrong = {k: published(k) for k, v in settings.items()
                     if k in LAYOUT and published(k) != (v.lower() if isinstance(v, str) else v)}
            if wrong:
                taken.errors.append(f"{frame.name}: settings not published as set (got {wrong})")
            if frame.ambient:
                ambient_shot(sc, f"_{frame.name}")
                leave_ambient()
            else:
                sc.shot(f"_{frame.name}")
            taken.shots[frame.name] = r.shots[-1]
            taken.times[frame.name] = f"{sc.shot_time:%H:%M}"
    except Exception as e:  # report and go on with the next look
        taken.errors.append(f"exception: {e!r}")
    finally:
        leave_ambient()
        if touched:
            put_settings(**{k: DEFAULT_SETTINGS[k] for k in touched})
        if slot:
            set_complication(*slot, "unset-complication")
    taken.card = render_card(taken, os.path.join(LOOKS_DIR, f"{look.name}.png"))
    return taken


def contact_sheet(results):
    shots = [(r.name if len(r.shots) == 1 else os.path.basename(p)[:-4], p, r.ok) for r in results for p in r.shots]
    if not shots:
        return None
    cols, size, pad = 4, 300, 28
    rows = math.ceil(len(shots) / cols)
    sheet = Image.new("RGB", (cols * size, rows * (size + pad)), "white")
    d = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(16)
    for i, (name, path, ok) in enumerate(shots):
        x, y = (i % cols) * size, (i // cols) * (size + pad)
        sheet.paste(Image.open(path).convert("RGB").resize((size, size)), (x, y + pad))
        d.text((x + 6, y + 5), ("PASS " if ok else "FAIL ") + name, fill="green" if ok else "red", font=font)
    path = os.path.join(OUT, "contact_sheet.png")
    sheet.save(path)
    return path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--serial", default="emulator-5554")
    p.add_argument("--only", nargs="*")
    args = p.parse_args()
    device.serial = args.serial
    os.makedirs(LOOKS_DIR, exist_ok=True)  # (inside OUT)

    sh(f"setprop log.tag.{LOG_TAG} DEBUG")
    for scale in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        sh(f"settings put global {scale} 0")  # UI navigation without waiting for animations
    sh("svc power stayon true")
    sh("settings put system screen_off_timeout 1800000")
    sh(f"pm grant {PKG} android.permission.READ_CALENDAR")
    put_settings(**DEFAULT_SETTINGS)  # nothing left over from a manual session
    wake()
    set_face()
    cal = calendar_id()

    # Looks first: their cards can be reviewed while the scenarios run.
    taken = []
    for look in LOOKS:
        if args.only and not any(o in look.name for o in args.only):
            continue
        print(f"== {look.name}", flush=True)
        t0 = time.time()
        taken.append(take(cal, look))
        for error in taken[-1].errors:
            print(f"   FAIL {error}", flush=True)
        print(f"   card: {taken[-1].card} ({time.time() - t0:.0f} s)", flush=True)
    if taken:
        record(taken, [look.name for look in LOOKS])
        print(f"\n{len(taken)} looks to review: python3 tests/emulator/looks.py\n", flush=True)

    results = []
    for name, fn in SCENARIOS:
        if args.only and not any(o in name for o in args.only):
            continue
        r = Result(name)
        print(f"== {name}", flush=True)
        t0 = time.time()
        try:
            fn(Scenario(cal, r))
        except Exception as e:  # report and keep going
            r.check(False, f"exception: {e!r}")
        for ok, what in r.checks:
            print(f"   {'ok  ' if ok else 'FAIL'} {what}", flush=True)
        print(f"   ({time.time() - t0:.0f} s)", flush=True)
        results.append(r)

    clear_events(cal)
    refresh()
    sheet = contact_sheet(results)
    passed = sum(r.ok for r in results)
    broken = [t.look.name for t in taken if t.errors]
    print(f"\n{passed}/{len(results)} scenarios passed. Screenshots: {OUT}" + (f"\nContact sheet: {sheet}" if sheet else ""))
    if taken:
        print(f"{len(taken) - len(broken)}/{len(taken)} looks taken" + (f" (setup failed: {', '.join(broken)})" if broken else "")
              + ": review them with python3 tests/emulator/looks.py")
    return 0 if passed == len(results) and not broken else 1


if __name__ == "__main__":
    sys.exit(main())
