"""
Driving the Wear OS emulator for the emulator tests (run_scenarios.py): adb, the test calendar, the
clock, the companion app's settings (written through its debug receiver, or tapped through its real
screens), screenshots and the watch face runtime's slots.

Every command goes to `serial`, the emulator the tests run on (set by run_scenarios.py).
"""

import html
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from gen_watchface import CARRIERS, LAYOUT, decode  # noqa: E402

ADB = os.path.expanduser("~/Library/Android/sdk/platform-tools/adb")
PKG = "dev.lennard.calendial"
FACE = "dev.lennard.calendial.watchface"
LOG_TAG = "Calendial"
SLOTS = 6  # event slots; the date slot comes on top
RECEIVER = f"{PKG}/.DebugSettingsReceiver"

ACCOUNT = "test"
CAL = "content://com.android.calendar"
SYNC = f"caller_is_syncadapter=true&account_name={ACCOUNT}&account_type=LOCAL"

serial = None


# ---------------------------------------------------------------------------- adb

def adb(*args, check=True):
    cmd = [ADB] + (["-s", serial] if serial else []) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout}{r.stderr}")
    return r.stdout


def sh(command):
    return adb("shell", command)


def screencap():
    """The screen as PNG bytes."""
    return subprocess.run([ADB, "-s", serial, "exec-out", "screencap", "-p"], capture_output=True).stdout


def device_now():
    """Emulator clock as an aware datetime in the emulator's local zone."""
    out = sh("date +%s%z").strip()
    epoch, offset = int(out[:-5]), out[-5:]
    sign = 1 if offset[0] == "+" else -1
    tz = timezone(sign * timedelta(hours=int(offset[1:3]), minutes=int(offset[3:5])))
    return datetime.fromtimestamp(epoch, tz)


def ms(dt):
    return int(dt.timestamp() * 1000)


# ---------------------------------------------------------------------------- the test calendar

def calendar_id():
    q = sh(f"content query --uri {CAL}/calendars --projection _id:account_name")
    for line in q.splitlines():
        m = re.search(r"_id=(\d+), account_name=(\S+)", line)
        if m and m.group(2) == ACCOUNT:
            return m.group(1)
    sh(
        f"content insert --uri {shlex.quote(CAL + '/calendars?' + SYNC)} "
        f"--bind account_name:s:{ACCOUNT} --bind account_type:s:LOCAL --bind name:s:Test "
        f"--bind calendar_displayName:s:Test --bind calendar_access_level:i:700 "
        f"--bind ownerAccount:s:{ACCOUNT} --bind visible:i:1 --bind sync_events:i:1"
    )
    return calendar_id()


def clear_events(cal):
    sh(f"content delete --uri {shlex.quote(CAL + '/events?' + SYNC)} --where {shlex.quote(f'calendar_id={cal}')}")


def add_event(cal, title, begin, end, all_day=False):
    tz = "UTC" if all_day else "Europe/Berlin"
    sh(
        f"content insert --uri {CAL}/events --bind calendar_id:i:{cal} "
        f"--bind title:s:{shlex.quote(title)} --bind dtstart:l:{ms(begin)} --bind dtend:l:{ms(end)} "
        f"--bind eventTimezone:s:{tz} --bind allDay:i:{1 if all_day else 0}"
    )


# ---------------------------------------------------------------------------- the face and the data it is given

def wake():
    """Show the watch face. KEYCODE_WAKEUP on an awake Wear device opens the launcher, so only
    wake when asleep and back out of anything covering the face."""
    if "mWakefulness=Awake" not in sh("dumpsys power | grep mWakefulness="):
        sh("input keyevent KEYCODE_WAKEUP")
        time.sleep(1)
    for _ in range(4):
        if "SysUiActivity" in top_activity():
            return
        sh("input keyevent KEYCODE_BACK")
        time.sleep(0.5)


def top_activity():
    # Not "dumpsys activity top": that always lists the system UI first.
    # "|| true": while one activity replaces another there is none for a moment.
    return sh("dumpsys activity activities | grep -m1 topResumedActivity || true")


def set_face():
    sh(f"am broadcast -a com.google.android.wearable.app.DEBUG_SURFACE --es operation set-watchface --es watchFaceId {FACE}")
    time.sleep(5)


def refresh():
    """Make every slot republish; returns {slot: log dict} from the companion's debug log."""
    adb("logcat", "-c")
    # A broadcast, not a forced run of CalendarChangeJob: the system freezes the companion's cached
    # process, and a forced job run doesn't wake it up (nothing gets published), a broadcast does.
    # Update requests that come in quick succession are sometimes dropped: ask again if a slot is missing.
    state = {}
    for _ in range(2):
        sh(f"am broadcast -n {RECEIVER}")
        deadline = time.time() + 8
        while time.time() < deadline:
            state = read_slot_logs()
            if len(state) == SLOTS + 1:  # event slots + date
                break
            time.sleep(0.5)
        if len(state) == SLOTS + 1:
            break
    if len(state) < SLOTS + 1:
        set_face()  # e.g. after a restart: re-applying the face makes every slot republish
        time.sleep(3)
    time.sleep(1.5)  # let the face render the new data
    return read_slot_logs()


def wait_for_republish(timeout=10):
    """After something made the companion republish by itself (clock jump, settings broadcast)."""
    deadline = time.time() + timeout
    while time.time() < deadline and len(read_slot_logs()) < SLOTS + 1:
        time.sleep(0.5)


WORDS = {}  # slot -> the settings word it published last (slots 1 and 2)


def read_slot_logs():
    state = {}
    for line in adb("logcat", "-d", "-s", f"{LOG_TAG}:D").splitlines():
        m = re.search(r"slot=(\d|date) (.*)$", line)
        if not m:
            continue
        slot, rest = (m.group(1) if m.group(1) == "date" else int(m.group(1))), m.group(2)
        word = re.search(r"\bword=(\d+)", rest)
        if word and slot in CARRIERS.values():
            WORDS[slot] = int(word.group(1))
        if rest.startswith("empty"):
            state[slot] = None  # (its flags don't matter: nothing is drawn)
        elif rest.startswith("no-permission"):
            state[slot] = {"no_permission": True}
        else:
            d = dict(re.findall(r'(\w+)="([^"]*)"', rest))
            d.update(re.findall(r"(\w+)=([\w.]+)(?=\s|$)", rest))
            state[slot] = d
    return state


def published(key):
    """A setting (by preference key) as its carrier slot published it last: True / False, or the step
    ("thin", ...); None if that slot published nothing yet."""
    slot = CARRIERS[LAYOUT[key][0]]
    return decode(WORDS[slot], key) if slot in WORDS else None


# ---------------------------------------------------------------------------- the clock: only ever forward

def set_clock(t):
    """Set the emulator clock. Only use it to go forward (see keep_hands_off_date); automatic time
    stays off, so the emulator clock runs ahead of real time after a test run."""
    assert t >= device_now() - timedelta(seconds=5), "the clock must not go back"
    sh("settings put global auto_time 0")
    sh(f"cmd alarm set-time {int(t.timestamp() * 1000)}")


def advance_to(t, after=4):
    """Let device time t pass: jump the clock to just before t (instead of waiting), let the
    republish that a clock change causes settle, then clear the log and wait `after` seconds
    past t, so a timeline switch at t is the only thing that can change the face."""
    if (t - device_now()).total_seconds() > 10:
        adb("logcat", "-c")
        set_clock(t - timedelta(seconds=6))
        wait_for_republish()
        time.sleep(1)
    adb("logcat", "-c")
    time.sleep(max(0, (t - device_now()).total_seconds() + after))


def next_time(hhmm):
    """The next device time HH:MM (at least a few seconds ahead)."""
    now = device_now()
    t = now.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0)
    return t if t > now + timedelta(seconds=10) else t + timedelta(days=1)


# ---------------------------------------------------------------------------- settings, written directly (debug builds)

# The always-on display's switches by their labels on the "Always-on display" screen (the date's pick is
# stored as two switches, "Day" and "Date").
AOD_KEYS = {
    "Hour hand": "aod_hour_hand", "Minute hand": "aod_minute_hand", "Current hour": "aod_current_hour",
    "Upcoming hour": "aod_upcoming_hour", "Ring": "aod_ring", "Day": "aod_day", "Date": "aod_date",
    "Event time": "aod_time", "Event title": "aod_title", "Complication": "aod_complication",
}
AOD_PARTS = list(AOD_KEYS)


def put_settings(**values):
    """Write settings directly (debug builds only: DebugSettingsReceiver) - much faster than the UI."""
    args = " ".join(f"--ez {k} {str(v).lower()}" if isinstance(v, bool) else f"--es {k} {shlex.quote(v) or chr(34) * 2}"
                    for k, v in values.items())
    sh(f"am broadcast -n {RECEIVER} {args}")


def aod(*on):
    """The AOD switches as put_settings takes them: these labels (AOD_PARTS) on, the rest off."""
    return {AOD_KEYS[part]: part in on for part in AOD_PARTS}


def set_alarm(t):
    """The system's next alarm clock at device time t (as a clock app sets it; the emulator has none), None: none."""
    sh(f"am broadcast -n {RECEIVER} --el alarm_at {int(t.timestamp() * 1000) if t else 0}")


def stored_prefs():
    """The companion's settings as stored (debug build: run-as), {key: value as text}."""
    xml = adb("exec-out", "run-as", PKG, "cat", "shared_prefs/settings.xml")
    return {k: v1 or v2 for k, v1, v2 in re.findall(r'name="(\w+)"(?: value="([^"]*)"\s*/>|>([^<]*)<)', xml)}


# ---------------------------------------------------------------------------- the settings screens (Compose: found by their texts in a uiautomator dump)

SETTINGS_ACTIVITY = f"{PKG}/{PKG}.SettingsActivity"


def ui_texts():
    """Texts (and content descriptions, e.g. "Increase") on the screen with their center, from a
    uiautomator dump (~2 s): {text: (x, y)}, plus the screen height. The settings are Compose
    screens, so there is no view hierarchy to read."""
    xml = adb("exec-out", "uiautomator", "dump", "/dev/tty")
    texts, height = {}, 0
    for node in re.findall(r"<node [^>]*>", xml):
        x1, y1, x2, y2 = map(int, re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node).groups())
        height = max(height, y2)
        for attr in ("text", "content-desc"):
            label = html.unescape(re.search(f'{attr}="([^"]*)"', node).group(1))
            if label:
                texts[label] = ((x1 + x2) // 2, (y1 + y2) // 2)
    return texts, height


def ui_tap(text):
    """Tap the row with this text, scrolling down the list until it is well inside the round screen.
    Also waits for the screen that has it."""
    x, y = ui_scroll_to(text)
    sh(f"input tap {x} {y}")


def ui_scroll_to(text):
    """Scroll the list until the row with this text is well inside the round screen: its center. A row out of
    sight is looked for further down, then (once a swipe changes nothing: the end of the list) further up."""
    down, before = True, None
    for _ in range(14):
        texts, height = ui_texts()
        if text in texts and 0.25 * height < texts[text][1] < 0.75 * height:
            return texts[text]
        if not texts:
            time.sleep(0.5)  # screen not there yet
            continue
        if text in texts:
            down = texts[text][1] > height // 2
        elif texts == before:
            down = not down
        before = texts
        mid = height // 2
        sh(f"input swipe {mid} {mid} {mid} {mid - height // 4 if down else mid + height // 4} 300")
        time.sleep(0.5)
    raise RuntimeError(f"could not scroll to {text!r}")


def ui_press(label):
    """Tap the view with this text / content description where it is (no scrolling: e.g. a slider's
    "Increase" button at the bottom of the screen)."""
    x, y = ui_texts()[0][label]
    sh(f"input tap {x} {y}")


def ui_wait(*texts, timeout=15):
    """Wait until one of these texts is on the screen (a dump takes ~3 s, so this is a few tries)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if any(text in ui_texts()[0] for text in texts):
            return
    raise RuntimeError(f"{' / '.join(texts)!r} not shown")


def ui_back(*texts):
    """Back one screen; waits until one of these texts is shown (texts of the screen it goes back to that
    the screen it leaves doesn't have: a screen's title is often its row on the screen before)."""
    sh("input keyevent KEYCODE_BACK")
    ui_wait(*texts)


def ui_enabled(text):
    """Whether the row with this text is enabled (a grayed-out switch is not); None if it isn't on the screen.
    The row is the clickable node around the text (the text node itself always says enabled)."""
    xml = adb("exec-out", "uiautomator", "dump", "/dev/tty")
    nodes = re.findall(r"<node [^>]*>", xml)
    for i, node in enumerate(nodes):
        if f'text="{text}"' in node:
            row = next((n for n in reversed(nodes[:i + 1]) if 'clickable="true"' in n), node)
            return 'enabled="true"' in row
    return None


def wait_activity(name, timeout=5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if name in top_activity():
            return
        time.sleep(0.2)
    raise RuntimeError(f"{name} not shown")


def open_settings():
    sh(f"am start -W -n {SETTINGS_ACTIVITY}")
    wait_activity("SettingsActivity")


def close_settings():
    """Back out of the settings, from whichever of its screens is open."""
    for _ in range(6):
        if "SettingsActivity" not in top_activity():
            break
        sh("input keyevent KEYCODE_BACK")
        time.sleep(0.7)
    wake()


# ---------------------------------------------------------------------------- screenshots

def screenshot(path):
    """Writes a screenshot to path, returns the device time it shows. The hands move on the full minute, so it is
    taken again if the minute changed during the capture."""
    wake()
    time.sleep(1)
    for _ in range(3):
        t = device_now()
        png = screencap()
        if device_now().minute == t.minute:
            break
    with open(path, "wb") as f:
        f.write(png)
    return t


# ---------------------------------------------------------------------------- the user's complication slot, the runtime's slot bindings

USER_SLOT = 18  # the runtime's number for slot 7: its position in watchface.xml (the 8th) + 11
HEART_RATE = ("com.google.android.clockwork.emulator.complication.datasource/"
              "com.google.android.clockwork.emulator.complication.datasource.PlaceholderHeartRateProviderService")
BATTERY = ("com.google.android.clockwork.sysui/"
           "com.google.android.clockwork.sysui.experiences.complications.providers.BatteryProviderService")
SHORT_TEXT, RANGED_VALUE = 3, 5


def set_complication(component, type_, operation="set-complication", slot=USER_SLOT):
    """Put a data source into the user's slot (as the face editor would), or take it out again."""
    out = sh(f"am broadcast -a com.google.android.wearable.app.DEBUG_SURFACE --es operation {operation}"
             f" --ecn component {component} --es watchFaceId {FACE} --ei slot {slot} --ei type {type_}")
    time.sleep(4)
    return "Favorite Id" in out


def slot_bindings(timeout=10):
    """{runtime slot number: (data source class of its current data, fixed)} from the watch face
    runtime's dump, once every slot of ours has data."""
    deadline = time.time() + timeout
    while True:
        out = sh("dumpsys activity service com.google.wear.watchface.runtime")
        got = {}
        for m in re.finditer(r"ComplicationSlot (\d+):(.*?)(?=ComplicationSlot \d+:|\Z)", out, re.S):
            n, block = int(m.group(1)), m.group(2)
            if n in got:  # the dump lists the slots twice
                continue
            fixed = re.search(r"fixedComplicationDataSource=(\w+)", block)
            data = re.search(r"^\s*data=.*$", block, re.M)
            source = data and re.search(r"dataSource=ComponentInfo\{[^/}]+/[^}]*?(\w+)\}", data.group(0))
            got[n] = (source.group(1) if source else None, bool(fixed) and fixed.group(1) == "true")
        if all(got.get(n, (None,))[0] for n in range(11, USER_SLOT)) or time.time() > deadline:
            return got
        time.sleep(1)
