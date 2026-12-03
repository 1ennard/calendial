# Developing Calendial

The README says what Calendial is and how to use it. This is how it works, in full detail: the behaviour, the
data format between the app and the face, building, the tests and the pitfalls.

## Layout
| Path              | What it is |
|-------------------|------------|
| `watchface/`      | The watch face, `dev.lennard.calendial.watchface`: a resource-only Watch Face Format v4 package (Wear OS 6+). Its `res/raw/watchface.xml` is generated. |
| `companion/`      | The companion app, `dev.lennard.calendial`: reads the calendar, publishes the events, the date and the settings as complications, and has the settings screens (Compose for Wear OS). |
| `tools/`          | `gen_watchface.py` writes `watchface.xml` (and the app's `face_geometry.xml`), `hands.py` is the hands' geometry, `gen_shadows.py` renders their shadow bitmaps. |
| `tests/emulator/` | The end-to-end suite on a Wear OS emulator (see "Tests"). |
| `assets/`         | Design sources: the app icon, the Quicksand fonts. |
| `install.sh`      | Builds both apps and installs them. |

A WFF face can't run code: it draws what its XML says, from the time, its configuration (the accent color) and
complication data. So the companion app is a set of complication data sources, one per slot of the face
(`EventSlot0..5Service`, `DateSlotService`), that publish the next 24 hours as timelines; the app's settings
travel inside the same data. Every slot of the face is fixed to its data source, but the user's complication.

## Behaviour in detail
- 24h dial (24 at the bottom), hour hand rotates once per day, minute hand normal. Both move on the full
  minute (13:16:00), so the face is redrawn once a minute, also while the screen is on.
- Date: day number centered on the face, day + month in the accent color, weekday in white
  (`Fri 13 Nov`, or `Nov 13 Fri` with the alt. date format). Tap it to open the calendar.
- Focused event (see "Overlapping events" for which one): arc and name below in the accent color, the time
  string above it in one color, white but for the countdown:
  - starts within the countdown (*Countdown* under *Event time*, 60 min by default): **in 60 min** in the accent color,
    counting down every minute, also while something else is running; with *Display event start time*
    **in 60 min (13:15)**
  - else running: **Now**, or its time range **17:00–18:00** with *Exact time of ongoing event*
  - else (nothing running): **17:00–18:00**, and **17:00–18:00 +1** if it starts tomorrow (after
    midnight). The time range stays centered, the +1 hangs to its right.
- All other events within the next 24h as translucent gray arcs.
- The accent color (the face editor's *Accent color*: lavender by default, or yellow, red, pink, green, pastel
  mint, pastel blue, pastel peach) is the hour hand's, the focused event's (arc, title, countdown) and the
  date's day and month.
- Daylight (optional): the day, sunrise to sunset, as a very faint dark-gray track under the event ring; the night
  stays black. It fades in over the 40 min before sunrise and out over the 40 min after sunset (dawn and dusk),
  so it is at full strength from sunrise to sunset and both can be read off the dial.
  Not in AOD.
- Upcoming alarm (optional): a gray dot on the event ring at the time of the next alarm of the watch's clock app,
  in the gray events' color and 4 px smaller than the ring is wide; drawn on top of the event arcs, no text. Only
  while the alarm is at most 24h ahead (further ahead it would stand where a time of the next 24h is). Not in AOD.
- An arc's round tips end where the hour hand points at the event's start and end. Only a running event's arc
  reaches in front of the hour hand: one that runs past the next 24h ends at the hand (its tip touches it).
  An event too short for its two round tips is a dot.
- A complication of your choice below the centre (heart rate, steps, battery, world clock ...), picked in the
  watch's face editor: the value in white, its icon or title in gray, a thin gauge for ranges. Empty by default.
  Its gauge is as tall as the text above the centre (date to event title).

### Settings (the Calendial app on the watch)
The main screen is a menu: a screen per part of the face, from the outside in, then always-on. Each row sums up
what differs from the default (*Default* if nothing does; *Text & date* shows today's date the way the face shows
it right now). A setting with a few steps is a row that opens a page of its own: a preview of the face, the step's
name and a slider (the crown moves it too; the slider's bar is never empty: one part filled at the first step, all
of it at the last). A pick from a list opens the list.

- **Dial** (with a preview of the face): what stands at each hour.
  - *Even hours* **numbers** / dashes / dots / none and *Odd hours* numbers / **dashes** / dots / none, in gray;
    each a list with the preview.
  - *Size* smaller / **regular** / larger / largest (slider): the radius of the circle the numbers and ticks sit
    on, 204 / 206 / 208 / 210 px, so they move closer to the edge of the screen; their size stays. The event ring
    moves with them (outer edge 180 / 182 / 184 / 186 px).
  - *Highlight current hour* and *Highlight upcoming hour* (both off by default): the number of the hour the hour
    hand is in, and of the one it moves towards, in white instead of the mark there; they move on the hour. So
    dashes / dashes + current hour is a dial with one number, none / none + both just the two numbers around
    the hour hand.
  - *Upright numbers* (off by default) stands every number upright instead of following the ring. How heavy and how
    large they are is the *Font* (under "Text & date").
  - The hour at the bottom is **24**, and **0** while it is the current hour (00:00 - 00:59).
- **Ring** (with a preview of the face): the event ring and everything on it.
  - *Width* thinner / **regular** / thicker (slider; 12 / 15 / 18 px; the ring grows inward, so the gap to the
    dial numbers stays the same).
  - *Hide long events* (on by default): events of 24h or more are not shown at all, neither as an arc nor by name.
  - *Upcoming alarm* (off by default): the dot at the next alarm. The alarm comes from the system
    (`AlarmManager.getNextAlarmClock()`, no permission); the app refreshes when it changes (set, snoozed, rung).
  - *Daylight* (a section, off by default): *Daylight on the ring* switches the daylight track on and shows today's
    sunrise and sunset (switched on while no place is known, it looks the place up); the *Update location* button
    looks the watch's coarse location up again (its first press asks for location access); with *Automatically
    update location* (on by default) it is also looked up each time the settings open. The location is looked
    up only while the settings are open (no background location access) and kept rounded to two decimals (about a
    kilometre); sunrise and sunset are computed for that place every day.
- **Hands** (with a preview of the face): *Width* thin / **regular** / thick (stroke of both hands) and *Hour hand
  length* short / **regular** / long, both sliders.
- **Text & date**:
  - *System font* (off by default): date, time string, event title and the 24h numbers on the dial in the
    watch's own font instead of Quicksand.
  - *Font* (a screen with two lists; the row says "Semi bold, Regular"), for every text on the face (date, time
    string, event title, the complication's texts) and the dial numbers alike:
    - *Weight* regular / **semi bold** / bold: Quicksand Regular / SemiBold / Bold, or the system font's weight
      400 / 500 / 700.
    - *Size* **regular** / large: large is 2 px larger (date and title 36 instead of 34, time string 26, the dial
      numbers 36, the complication's value 30 and title 22); each text box grows as much, 1 px up and 1 px down,
      so every line keeps its place.
  - *Date*: the format, `Fri 13 Nov` (default) or `Nov 13 Fri`, each shown with today's date; *Date language*:
    *System* (default) or a fixed language for the weekday / month names, always without dots (`Fr 13 Nov`, not
    `Fr. 13 Nov.`), and for the time string's words (`Jetzt`, `in 25 Min`, `En cours`, `dans 25 min`). A system
    language without words of its own (none but the fixed ones have them) gets the English ones.
  - *Event time* (a section): *Countdown* opens a page with *Display event start time* on top (off by default:
    **in 15 min (13:15)**; grayed out while the countdown is off), then the pick **60 min** / 30 min / 15 min / off:
    how long before its start the next event is counted down and takes the focus from a running one (off: never, an
    upcoming event shows its time range until it starts). *Exact time of ongoing event* (off by default) shows a running event's time range in
    place of **Now**. These three only change what the app publishes; the face doesn't need to know them.
- **Always-on display**, in the order the parts sit on the face: switches for *Hour hand*, *Minute hand* (both on
  by default), *Current hour* and *Upcoming hour* (the numbers around the hour hand, like "Highlight current /
  upcoming hour" on the dial), *Ring* (the focused event's colored arc only), then *Date*: off / day only (the
  number) / full date, then *Event time*, *Event title* and *Complication*. The date's pick is stored as two
  switches, *Day* and *Date* (the face shows the whole date while *Date* is on, whatever *Day* says).

The settings screens are English only, built with Compose for Wear OS (Material 3, in the system's colors).
The face can't read the app's settings directly; they travel inside the complication data (see "How the calendar
data is encoded"). Texts from the app are drawn inside their complication; the hands and the dial numbers are
drawn in the scene (on top of / under every slot). All of them read the settings from slots 1 and 2 through a
WFF `Reference`.
Without the companion's data the face falls back to its defaults: the system's weekday / month names,
default hands, hands-only AOD.

### Overlapping events
- Focus order: (1) the next event if it starts within the countdown, even while others run (**in 25 min**; never
  with the countdown off);
  (2) else the running event that **started most recently** (**Now**); (3) else the next event. Everything else
  stays gray until it ends.
- The accent color marks the focused event: its arc and its name below.
- Gray arcs are drawn translucent on top of the colored one, so overlaps stay visible: gray over the color
  shows as a muted band, overlapping grays look brighter.
- With "Hide long events", multi-day events take no slot and never get the highlight.

## How the calendar data is encoded
Every slot is a `RANGED_VALUE` complication (one data source service per slot: `EventSlot0..5Service` and
`DateSlotService` for the date, `slotId 6`). Its three numbers are whole numbers, so they are exact as floats:

| Field   | Content |
|---------|---------|
| `min`   | 10000 + the slot's head (below) |
| `value` | `min` + start of the event as minute of day, + 2048 while it hasn't started (*upcoming*); date slot: sunrise |
| `max`   | `value` + duration in minutes (0 = no arc); date slot: minutes of daylight (0 = none, 1440 = the sun doesn't set) |
| `title` | event slots: the time string (its words in the date language), white or accent-colored as the head says; date slot: weekday |
| `text`  | event slots: the event title (accent-colored); date slot: month (both names in the date language) |

The head depends on the slot, so each piece of data travels exactly once:

| Slot | head (`min` - 10000) |
|------|----------------------|
| 0 (focused event) | 1 (*event*: something to show) + 2 × *next day* (a white " +1" after the time string) + 4 × *accent* (the time string in the accent color: the countdown; else white) |
| 1 (gray event) | the **switches**: one bit each, bit 0 first: system font, alt. date format, AOD hour hand, AOD minute hand, AOD day, AOD date, AOD ring, AOD event title, AOD event time, AOD current hour, AOD upcoming hour, AOD complication, current hour, upcoming hour, upright numbers, font size (a choice of two steps as one bit, 1 = large: the choices are full) (room for 23) |
| 2 (gray event) | the **choices**: one octal digit (3 bits, up to 8 steps: the step's index) each, the first in the lowest digit: hand width, hour hand length, ring width, major ticks, minor ticks, dial scaling, font weight (room for 7) |
| 3-5 (gray) | 0 |
| 6 (date) | the upcoming alarm's minute of day + 1 (0 = none), handed to the face as `[REFERENCE.alarm]` |

Slots 1 and 2 send their word with or without an event. Each hands its `min` to the whole face: an invisible
1 px `PartDraw` in its complication has `angle = min` and a `Reference name="switches"` / `"choices"`, and every part
of the face (the scene and the other slots alike) reads `[REFERENCE.switches]` / `[REFERENCE.choices]` (0, their
default, while the slot has no data: default settings). That part stays visible in AOD, only the gray arc next
to it is hidden there, because a Reference falls back to its default while its element isn't shown. A word stays
below 2^23, so `max` (word + start + duration) stays below 2^24, where floats stop being exact. The two lists exist
twice and must stay in the same order: `Complications.SWITCHES` / `CHOICES` in the app and `SWITCHES` / `CHOICES`
in `tools/gen_watchface.py` (the emulator tests decode with the latter). Nothing about text positions travels:
the face lays out every text itself (see "The date row" below). The time string comes as one string in one
color: white for `Now` and `17:00–18:00`, accent for `in 25 min` (`in 25 min (13:15)`). The " +1" is the face's
own text.
The face draws an arc from `(value - min) % 2048 / 4 + 180`° over `(max - value) % 2048 / 4`°: its round caps end exactly there, where the hour hand points at the event's
start and end. A cap is a disc of half the ring width around the stroke's end, so each end of the stroke moves
inward by `asin(width / 2 / r)` (r = radius of the stroke's centre line; 1.95° / 2.46° / 2.98° per ring
width, `CAP_INSET`). The stroke is never shorter than 0.25°: an event shorter than its two caps shows as a dot
that starts on time. An upcoming event's end tip goes no further than the hour hand (now + 24h, the end of the
window), so an event that runs past the window ends at the hand, and a dot that would pass it ends there instead
(for an upcoming event the app sends its real start, also when it lasts 24h or more). `min < 10000` is the
system placeholder on the lock screen: nothing but the hands, in their default look.
The date slot's numbers carry the day's daylight (0 minutes while "Daylight" is off or no place is known), handed to
the whole face as `[REFERENCE.sunrise]` / `[REFERENCE.daylight]` like the settings words; the day number of the date
comes from the face; the date slot's tap area is the date row, so a tap there opens the calendar. A timeline entry
per day switches the names and the daylight at midnight; two more switch the alarm's dot on 24h before it rings and
off when it rings (`NextAlarm.kt`, unit tested). Sunrise and sunset come from the sunrise equation in
`Sun.kt` (pure Kotlin, unit tested against published times; about a minute off).
Slot assignment and time strings live in `EventSchedule.kt` (pure Kotlin, unit tested).
Data is sent as a timeline, so arcs and texts switch exactly when events start or end (and the +1 goes at
midnight); calendar changes trigger a refresh via a JobScheduler content trigger.

## Build & install
```sh
./install.sh                # debug builds of both apps, installed on the only connected watch; activates the face
./install.sh emulator-5554  # on this device (see `adb devices`)
./install.sh --reset        # also reinstalls the face from scratch (after reordering slots; resets the accent color)
./install.sh --release      # the R8-shrunk release builds: the companion ~2.5 MB instead of ~34 MB (Compose),
                            # quicker over wireless debugging; the emulator tests need the debug build
```
Connecting the watch: see the README. Release builds are signed with the debug key, which is fine for
sideloading; for the Play Store, both `build.gradle.kts` need a signing config with an upload key.

## Tests
Three layers, from fast to slow:

| Layer          | Run                                       | What it checks |
|----------------|-------------------------------------------|----------------|
| Unit tests     | `./gradlew :companion:testDebugUnitTest`  | The rules, in pure Kotlin: which event goes into which slot and has the focus, the time strings, the 24h window, midnight, the countdown (`EventScheduleTest`); the date language's words (`DateLanguageTest`); sunrise and sunset (`SunTest`); the alarm's dot (`NextAlarmTest`). |
| Generator      | `python3 tools/gen_watchface.py`          | The settings' wire format: `SWITCHES` / `CHOICES` match `Complications.kt` and `Settings.kt` (order, preference keys, defaults, steps). The shadow bitmaps match the hands. It fails with the difference. |
| Emulator suite | `python3 tests/emulator/run_scenarios.py` | End to end on a Wear OS emulator: that the face draws what the app publishes, and what only a device shows (the timeline switching on time, the settings screens, permissions, AOD). |

A rule belongs in a unit test; the emulator suite doesn't test it again, it checks that the face shows it.

```sh
python3 tests/emulator/run_scenarios.py                  # looks, then scenarios
python3 tests/emulator/run_scenarios.py --only 10_ look_dial
python3 tests/emulator/looks.py                          # the looks of the last run: pending / pass / fail, their cards
python3 tests/emulator/looks.py pass look_aod_modes look_dial_numbers
python3 tests/emulator/looks.py fail look_font_weight "the title runs under the 20"
```
The suite (needs Pillow; no OCR, anywhere) is four files: `run_scenarios.py` holds the scenarios, the looks
and the run; `looks.py` the `Look` type, its review cards and the verdicts; `device.py` drives the emulator
(adb, the test calendar, the clock, the settings, the settings screens, screenshots, the runtime's slots);
`pixels.py` measures screenshots (the face's geometry and colors, the hands, lengths and arcs). There are two
kinds of tests:

- **Scenarios** (`SCENARIOS`) check themselves, where that is exact: the published slot data (the companion's
  debug log) and pixels at known places: colors on the event ring, sizes and positions measured on the face
  (ring width, arc tips, hands, dial radius, the day number in the middle of the date row). They create events
  in a local test calendar relative to the emulator clock, make the app republish, and take screenshots
  (+ `contact_sheet.png`, in `build/emulator-tests/`). The first one (`00_slot_bindings`) checks the runtime's
  dump: every slot on its own data source, only the user's slot customizable.
- **Looks** (`LOOKS`) are visual tests, judged by eye: whatever is only fuzzy in pixels (bold or not, an
  ellipsis, which way a number is turned, what an AOD mode shows). A `Look` defines how to get its screenshots,
  one `Frame` each (the look's events and settings, plus the frame's own settings, a clock time `at` to jump
  forward to, AOD or not, a data source in the user's slot), `View`s of parts of the face to show enlarged, and
  `expect`: statements, each true or false on the card, naming the frames they are about. The run takes the
  looks first and draws a review card per look into `build/emulator-tests/looks/` (every frame with its time
  and settings, the views, the numbered statements). What goes wrong while taking them (a setting not
  published, a data source not set, AOD not reached) is a setup failure and fails the run. The verdict is the
  reviewer's: the developer, or Claude reading the card images, records it with `looks.py pass` / `fail`. A
  verdict belongs to the exact images and statements (a digest of both), so every new run makes its looks
  pending again. `looks.py` exits 0 once every look passed, 1 if one failed, 2 while some are pending.

Scenarios and looks are not a collection that only grows: when a check is fuzzy in pixels, turn it into a
statement of a look; when two cover the same, keep one; when a unit test covers a rule, the emulator only
checks how it looks.

### Testing strategy (what works best)
1. **Build first**: after editing `tools/gen_watchface.py` run it, then
   `./gradlew :companion:testDebugUnitTest assembleDebug`. If Gradle complains about `JAVA_HOME`, use
   `export JAVA_HOME=$(/usr/libexec/java_home -v 17)` (`install.sh` does this itself).
2. **Emulator, not the watch**: AVD `Wear_OS_7_Round` (Wear OS 7: the watch's face runtime; an older one
   draws things the watch doesn't, like a bold outline on a shortened text). Image `android-37.0`
   (`android-wear-signed`, arm64), device `wearos_large_round`, 2 GB RAM. In `Wear_OS_7_Round.ini` the target must
   be `android-37`: avdmanager writes `android-0` for "37.0", and the emulator then crashes at start.
   `~/Library/Android/sdk/emulator/emulator -avd Wear_OS_7_Round -no-snapshot-save -no-audio -no-boot-anim &`,
   wait until `adb -s emulator-5554 shell getprop sys.boot_completed` is `1`, then `./install.sh emulator-5554`.
   A plain update keeps the slot bindings (new slots appended at the end get their default provider too);
   `--reset` only after reordering slots.
3. **Check the face parsed**: there is no WFF validator in the build. A broken expression or element usually
   shows as a blank/default face; look at `adb logcat` (DeclarativeWatchFace / WFF errors) and take one
   screenshot (`adb exec-out screencap -p > face.png`) before running the suite.
4. **Targeted scenarios and looks first** (`--only 14_ look_date`), the full suite once at the end (11 looks
   and 22 scenarios, ~16 min, 6 of them `21_settings_ui`); run it in the background. The looks come first, so their cards can be
   reviewed while the scenarios still run.
5. **Review the looks**: open every pending card (`looks.py` lists them), check each statement, record the
   verdict. For new UI / layout, add a look (or a statement to one) rather than a pixel count; keep pixel checks
   for what is exact. Don't add OCR checks; they were flaky and slow and have been removed.
6. Harness tricks that keep it fast and deterministic (in `device.py` and `run_scenarios.py`):
   - Settings are written through `DebugSettingsReceiver` (debug builds only, adb shell only:
     `am broadcast -n dev.lennard.calendial/.DebugSettingsReceiver --es font_weight BOLD --es date_language de`;
     `--el alarm_at <epoch ms>` sets the system's next alarm clock, `0` removes it: the Wear OS 7 emulator has no
     clock app); only `21_settings_ui` goes through the real settings screens. They are Compose screens, so it
     finds the rows by their text (or content description, like a slider's *Increase*) in a uiautomator dump
     (~2 s each), scrolls until the row is well inside the round screen and taps it; a slider page is set with
     its *Increase* button. The run also switches the emulator's animations off.
   - The emulator clock is controlled with `cmd alarm set-time` (automatic time off):
     `keep_hands_off_date()` moves it so no hand covers the date row and the next hours' arcs stay off the ends
     of the text rows, `Scenario.keep_hands_apart()` so the hands don't meet (about once an hour) where a
     scenario measures next to one of them, `advance_to()` jumps to just before a timeline switch instead of
     waiting for it in real time. **Only ever forward**: after the clock goes back (also by switching
     automatic time on again) the system holds complication updates until the clock has caught up, and
     nothing gets published. So the emulator clock stays ahead of real time after a run; if it ever was set
     back, jump it forward past the latest time it had (or cold-boot the emulator).
   - AOD screenshots: taken once two in a row are identical and every hour of the dial is either black or a lit
     number (`ambient_settled`): now and then the fade into AOD stalls halfway, with a faint ghost of the dial
     (brightness ~3), until an ambient minute tick, so the wait is up to 130 s (two ticks). The emulator dims
     and color-reduces AOD, and sometimes draws it dithered (every other pixel): on a card that looks darker,
     it isn't a fade.
   - A look's `at` jumps the clock forward to the next such time (up to a day): a full run moves the emulator
     clock a few days ahead.
   - `refresh()` republishes through a broadcast to that receiver: Android freezes the companion's cached
     process, and a forced job run (`cmd jobscheduler run`) doesn't wake it, so nothing would be published.
7. **Known noise**: date layout checks are skipped if a hand still crosses the date; rerun just those
   scenarios. The real watch (`./install.sh`, see "Build & install") is the last step, for what the emulator can't show
   (real AOD colors, the watch's system font, Google Calendar opening on tap).

## Notes / pitfalls
- `watchface.xml` is generated: edit `tools/gen_watchface.py` and run `python3 tools/gen_watchface.py`.
  Fonts and text content can't be switched by an expression in WFF, so the slots hold every text in each
  font × weight × size (× date format) combination, and again for AOD; only the matching copy is visible.
- The date row is one centered `PartText` of differently colored `Font` parts (a `Text` may hold any number of
  them), mirrored with transparent copies of the names: `[Nov] Thu 19 Nov [Thu]`. Both sides of the day are then
  equally wide whatever the names, the language and the font, so the day sits in the middle without anything
  being measured. It is centered by advance, not by ink: the letters' side bearings make the gaps differ by a
  pixel or two ("Thu 19 Nov": 14 / 16 px). Measuring that away needed the app to lay out text exactly like the
  face (and to guess the watch's system font); the face's own centering rounds to whole pixels anyway. The time
  string above the event title is a line of the same kind; the next day's
  " +1" has a transparent copy in front (`[ +1]17:00–18:00 +1`), so the time range stays centered. Spaces inside a
  `Template` are kept only in `CDATA`.
- Nothing on the face may change every second (`[SECOND]`, `[SECONDS_IN_DAY]`, a smooth minute hand): the
  runtime then redraws the whole face every second while the screen is on, and with all its copies a
  frame of this face costs ~4x the CPU of one of a face with just two hands (measured on the emulator: 60
  frames and ~2.5 s CPU per minute, against 1 frame and ~0.5 s with the hands on the full minute). A new
  complication value redraws the face too, so a data source that updates every second brings it back.
  A timeline entry switching doesn't redraw it: the switch shows with the next redraw. Calendar events start
  and end on full minutes, where the hands move anyway, so it shows right away (the emulator tests put
  their timeline switches on full minutes for that reason).
- Hand geometry (length, width, stroke, corner) lives in `tools/hands.py`, with the steps of the "Hands"
  settings: 9 hour hands (3 strokes × 3 lengths, the capsule's hole stays 10 px) and 3 minute hands. The XML and
  the blurred shadow bitmaps are derived from it: after changing it run `python3 tools/gen_shadows.py`
  (`tools/gen_watchface.py` only checks the bitmap sizes and fails with that hint). Every hand variant is its own
  `PartDraw` and only the chosen one is visible. WFF can't blur or switch a bitmap by an expression, so the
  shadows are bitmaps too, but only one per hour hand length plus one for the minute hand (from the default
  stroke): a shadow is black on a black face and only shows over lit parts, where ±2 px of stroke under a 5 px
  blur don't show. They are rendered at the hand's final pixel size plus 3 sigma of transparent margin and used 1:1, so
  the blur stays round and covers the hand exactly. The ring width is a `Transform` on the arcs' stroke and size.
- `tools/gen_watchface.py` also writes `companion/src/main/res/values/face_geometry.xml` (generated: the hand,
  ring, tick and dial number sizes for the app's preview), so the app works with the face's own numbers. The app
  has its own copy of the Quicksand fonts for the preview's dial numbers.
- The dial is drawn in code, not from an image: the numbers are `PartText` (Quicksand, size 34 like the date),
  each in a `Group` rotated around the center, and the ticks are `RoundRectangle`s. Both sit on one circle
  (`DIAL_RADIUS`) between the event ring and the edge of the screen. Per tick style there is a tick at each
  hour, shown as the major / minor setting of that hour says unless a white number stands there.
- Every dial number exists once per font × weight × size ("System font", "Font"), in white, and its alpha
  does the rest: 255 as the current / upcoming hour, 129 where the hour's mark is "numbers" (on the black face
  a translucent white is exactly the dial's gray `#818181`), else 0. In AOD a `Variant` gives it another alpha
  (the current / upcoming hour's number, if switched on): a `Variant`'s value may be an expression, and in ambient mode it
  replaces a `Transform` on the same attribute, so nothing needs a second copy for AOD. Only the bottom has
  two numbers: the 24 (gray or upcoming) and the 0 (current). Without the companion's data (lock screen,
  another provider) the dial falls back to Quicksand, numbers / dashes. The text box is computed per font from
  its ascent / cap height, so the digits' visual center lies on that circle in both fonts (the system font is
  assumed to have Roboto's metrics).
- The numbers follow the ring like a bezel, heads outward, but in the lower half (19-5) heads inward, so
  none of them is upside down. The 6 and the 18 lie between the halves (`BETWEEN_HALVES`): from 6:00 to 18:00
  they turn like the upper half, else like the lower one, so they follow the half the hour hand is in. That
  inner turn rotates the
  `PartText` around `pivotY` = the digits' visual center, so the label stays exactly where it was. With
  "Upright numbers" a `Transform` sets the inner turn to minus the group's angle instead.
- The dial's "Size" is a `Transform` on the `y` of each number's `PartText` and each tick's `PartDraw` (whole
  pixels) inside its rotated `Group`.
- The preview image in the watch's face picker (`watchface/src/main/res/drawable/preview.png`) is a screenshot
  of the face at 08:10 (like `PREVIEW_TIME` and the app's preview), round-masked, 450 px.
- The daylight track is three arcs: dawn (the fade in), the day, dusk (the fade out). A `SweepGradient`'s angles take an
  expression (and are the `Arc`'s: 0 at 12 o'clock, also beyond 360), its color `positions` don't, so a fade of a
  fixed length is an arc of its own with the gradient `0 1` along it.
- Font weights are real font files: `quicksand_regular` / `_semibold` / `_bold` in `res/font` (the static fonts
  Google Fonts serves, version 3.006, OFL; also in `assets/Quicksand/static`), and `weight="NORMAL"` / `"MEDIUM"` /
  `"BOLD"` for the system font. No `Outline`: the runtime 3.5 (Wear OS 7, the Pixel Watch 3) drops one from a text
  it shortens with an ellipsis, so a long event title stayed thin (it was faked with four copies 1 px apart).
- A font's `size` can't be an expression either (a `Transform` on it is ignored), so the large size is one more set
  of copies (`Style` in the generator): with it `watchface.xml` is about 1.1 MB.
- `x` / `y` of a part must be integers in WFF (float values are silently ignored, which puts the part at 0).
  That is why the dial numbers' box top is rounded.
- Complication content is clipped to the slot's bounding shape. The highlighted slot uses a full-dial oval;
  the gray slots use a ring (`BoundingArc`, whose band reaches *inward* from width/2, wide enough for the
  thickest ring) so taps on the text still reach the highlighted slot. The band runs 0°…359.999°: 0…360 counts
  as empty, and the 0.1° gap of 359.9 showed as a dark hairline across gray arcs at noon.
- The runtime stores data source choices per slot **position** in `watchface.xml`. After reordering slots,
  remove and re-add the face (or reinstall it) to reset them.
- A face can have at most **8** `ComplicationSlot`s, and this one has 8: the focused event, 5 gray events, the
  date and the user's complication (slot 7, last in the file). All but the user's slot are
  `isCustomizable="FALSE"`: they only ever show this app's data (slots 1 and 2 carry the settings), and
  the face editor offers only the user's slot. A customizable slot 0 once got the date's data source in the
  editor and stayed blank (the runtime keeps a slot's choice, also across a reload of the face). A fixed slot
  gets its default policy back (slot 0's fallback to the system's next event included) when the face is
  installed again, even the same APK; adb's `set-complication` can still rebind it until then. The user's slot supports short text
  (icon or title + value), ranged value and goal progress (with a gauge), icon and small image; texts shrink
  to fit (`isAutoSize`) before an ellipsis, layouts are picked with `[COMPLICATION.X] != null` conditions (as in
  Google's WFF Complications sample). Its content uses slot-local coordinates.
- Filling the user's slot from adb (as the face editor would), e.g. the emulator's heart rate:
  `adb shell am broadcast -a com.google.android.wearable.app.DEBUG_SURFACE --es operation set-complication
  --ecn component <data source> --es watchFaceId dev.lennard.calendial.watchface --ei slot 18 --ei type 3`
  (`unset-complication` empties it). `slot` is the runtime's number: the slot's position in the file + 11, not
  its `slotId`; `type` 3 = short text, 5 = ranged value, 6 = icon, 7 = small image, 13 = goal progress.
- The calendar on the watch is the Wear OS synced copy (`com.google.android.wearable.provider.calendar`),
  the platform calendar provider is usually empty there. The watch's Google Calendar app keeps its own data,
  so a new event shows there first and reaches the synced copy only with the phone → watch sync (~10 min on a
  Pixel Watch 3). Then the change job waits while the watch dozes, until a maintenance window or the next time
  the screen wakes up. Events the face already knows switch on time anyway: they come as a timeline.
- Assets in `assets/` are the design sources; the copies used by the build are in `watchface/src/main/res`
  (the hand shadows there are generated by `tools/gen_shadows.py`, not copied). `assets/icon.svg` is the
  companion's app icon: three events on the ring (`ic_launcher_foreground.xml` is its hand-converted vector drawable).
