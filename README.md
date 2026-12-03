# Calendial

A 24-hour watch face for Wear OS that puts your calendar on the dial. The hour hand turns once a day, so
the next 24 hours of events sit around the dial as arcs, exactly where the hour hand will point when they
start and end.

<img src="watchface/src/main/res/drawable/preview.png" width="225" alt="Calendial at 08:10">

## What it shows
- **A 24h dial**: 24 at the bottom, 12 at the top. The hour hand turns once a day, the minute hand as usual.
- **The next 24 hours** as arcs on a ring inside the dial: the event in focus in the accent color, all
  others in translucent gray, so overlaps stay visible.
- **The focused event** by name, with its time above it: a countdown (**in 25 min**) shortly before it
  starts, **Now** while it runs, else its time (**17:00–18:00**, with **+1** if it is tomorrow).
  In focus is the next event if it starts within the countdown (60 min by default), else the running
  event that started last, else the next one.
- **The date** in the middle (`Fri 13 Nov`). Tap it to open your calendar.
- **Optional**: daylight (sunrise to sunset) as a faint band on the ring, a dot at your next alarm, and
  one complication of your choice below the centre (heart rate, steps, battery, …).

All-day events, declined events and events of hidden calendars are left out.

## Install
Calendial is two apps, and both go on the watch: the **watch face**, and the **Calendial** app, which reads
your calendar and sends the events to the face (a Watch Face Format face can't run code of its own). It
needs Wear OS 6 or later.

To build and install both from this repository (macOS, Android SDK and JDK 17 installed), connect the watch
and run:
```sh
./install.sh            # debug builds; installs both apps and makes Calendial the active face
./install.sh --release  # the R8-shrunk release builds (the app ~2.5 MB instead of ~34 MB)
```
Connecting the watch (once: Settings → System → About → tap *Build number* 7× to enable developer options):
- **Wireless:** Settings → Developer options → *Wireless debugging* on → *Pair new device*, then on the
  computer `adb pair <ip>:<pair-port>` with the shown code, and `adb connect <ip>:<port>` with the port
  shown on the Wireless debugging screen. Watch and computer must be on the same Wi-Fi.
- **USB:** only with a data-capable dock or cable; the normal charger has no data connection.

Check with `adb devices`. On the first start, open the **Calendial** app on the watch once (or tap *Tap to
allow calendar* on the face) and allow calendar access.

Release builds are signed with the debug key: fine for sideloading, not for the Play Store.

## Settings
The **accent color** (8 colors, lavender by default) and the **complication** are picked in the watch's own
face editor: touch and hold the face, then *Customize*.

Everything else is in the **Calendial** app on the watch. Its main screen has a row for each part of the
face, from the outside in, and each row sums up what you changed (*Default* if nothing):

- **Dial**: what stands at the even and the odd hours (numbers, dashes, dots or nothing), the dial's size,
  the current and the upcoming hour highlighted in white, upright numbers.
- **Ring**: its width, whether events of 24 hours or more are hidden (on by default), the dot at the next
  alarm, and *Daylight*: sunrise to sunset as a faint band, for the watch's location.
- **Hands**: their width and the hour hand's length.
- **Text & date**: the watch's system font instead of Quicksand, the font's weight and size, the date
  format (`Fri 13 Nov` or `Nov 13 Fri`) and its language, and the event time: how long before its start
  an event is counted down (60 / 30 / 15 min or off), with its start time or without, and the exact time of
  a running event instead of *Now*.
- **Always-on display**: which parts stay on in always-on mode (the hands by default).

A setting with a few steps opens a page with a preview of the face and a slider; the crown moves it too.

## Privacy
Calendial reads your calendar on the watch only, and the app has no internet access. *Daylight* needs the
watch's coarse location: it is looked up only while the settings are open (never in the background), and
kept rounded to about a kilometre.

## Credits
The font is [Quicksand](https://fonts.google.com/specimen/Quicksand) (SIL Open Font License, see
`assets/Quicksand/OFL.txt`).

## Development
How it works, the data format between app and face, building, the tests and the pitfalls:
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
