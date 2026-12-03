package dev.lennard.calendial

import java.time.Duration
import java.time.Instant
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Label line above the event title. */
sealed interface Label {
    /** The event is running. */
    data object Now : Label

    /** Starts within the countdown: in [minutes], at [begin] (local time, shown with "Display event start time"). */
    data class StartsIn(val minutes: Int, val begin: LocalTime) : Label {
        /** "13:15". */
        val start: String get() = CLOCK.format(begin)
    }

    /**
     * Its local time range, with a "+1" if it starts on the next day: an event that starts later (or any
     * upcoming one, without a countdown), and a running one with "Exact time of ongoing event".
     */
    data class Time(val begin: LocalTime, val end: LocalTime, val nextDay: Boolean = false) : Label {
        /** "17:00–18:00": an en dash, no spaces (the face adds the "+1"). */
        val range: String get() = "${CLOCK.format(begin)}\u2013${CLOCK.format(end)}"
    }
}

private val CLOCK: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT)

/** Content of one slot at a point in time. */
data class SlotState(
    val event: CalendarEvent,
    val label: Label,
    /** Local minute of day (0..1439). */
    val startMinute: Int,
    /** Arc length. */
    val durationMinutes: Int,
    /**
     * Not started yet: the face ends the arc at the hour hand (now + 24h) at the latest, so an event
     * that runs past the 24h window never reaches in front of the hand, as if it were running.
     */
    val upcoming: Boolean = false,
)

/**
 * How the focused event is labeled: [countdown] before its start (zero: no countdown, an upcoming
 * event never takes the focus from a running one), a running one by its time range with [exactOngoing].
 */
data class LabelOptions(
    val countdown: Duration = Duration.ofHours(1),
    val exactOngoing: Boolean = false,
)

/**
 * Pure scheduling logic (no Android dependencies, unit tested).
 *
 * Slot 0 is the focused event (accent-colored ring, name):
 *  1. the next event, if it starts within the countdown (even while others are running),
 *  2. else the running event that started most recently,
 *  3. else the next event.
 * Slots 1.. are all other events of the next 24 hours in start order, so running events stay
 * visible (gray) until they end.
 *
 * With hideLongEvents, events of 24h or more are left out completely.
 */
object EventSchedule {
    val WINDOW: Duration = Duration.ofHours(24)
    val MAX_ARC: Duration = Duration.ofMinutes(24 * 60 - 1)
    const val SLOT_COUNT = 6
    const val MAX_ENTRIES = 240

    fun slot(
        events: List<CalendarEvent>,
        slot: Int,
        time: Instant,
        zone: ZoneId,
        hideLongEvents: Boolean = false,
        options: LabelOptions = LabelOptions(),
    ): SlotState? {
        val visible = visible(events, time, hideLongEvents)
        val highlight = highlight(visible, time, options.countdown) ?: return null
        val event = (listOf(highlight) + visible.filter { it !== highlight }).getOrNull(slot) ?: return null

        val running = event.begin <= time
        val begin = event.begin.atZone(zone)
        val label = when {
            running && !options.exactOngoing -> Label.Now
            running -> Label.Time(begin.toLocalTime(), event.end.atZone(zone).toLocalTime())
            event.begin - options.countdown <= time -> Label.StartsIn(minutesUntil(event.begin, time), begin.toLocalTime())
            else -> {
                val nextDay = begin.toLocalDate() > time.atZone(zone).toLocalDate()
                Label.Time(begin.toLocalTime(), event.end.atZone(zone).toLocalTime(), nextDay)
            }
        }

        val (start, duration) = arc(event, running)
        return SlotState(event, label, minuteOfDay(start, zone), duration, !running)
    }

    /**
     * Instants after [now] (and before now + 24h) at which slot content can change: event
     * starts/ends, events entering the 24h window (their first minute in it), every minute of the
     * [countdown] before each start ("in 60 min" .. "in 1 min"), and midnight (tomorrow's "+1" goes).
     */
    fun breakpoints(
        events: List<CalendarEvent>,
        now: Instant,
        zone: ZoneId,
        countdown: Duration = LabelOptions().countdown,
    ): List<Instant> {
        val horizon = now + WINDOW
        val points = sortedSetOf<Instant>()
        events.forEach { e ->
            points += listOf(e.begin, e.end, e.begin - WINDOW + Duration.ofMinutes(1))
            for (m in 1..countdown.toMinutes()) points += e.begin - Duration.ofMinutes(m)
        }
        // A day can be shorter than the window (DST), so there may be two midnights in it.
        generateSequence(now.atZone(zone).toLocalDate().plusDays(1)) { it.plusDays(1) }
            .map { it.atStartOfDay(zone).toInstant() }
            .takeWhile { it < horizon }
            .forEach { points += it }
        return points.filter { it > now && it < horizon }
    }

    private fun visible(events: List<CalendarEvent>, time: Instant, hideLongEvents: Boolean) = events
        .filter { it.end > time && it.begin < time + WINDOW }
        .filterNot { hideLongEvents && isLong(it) }
        .sortedWith(compareBy({ it.begin }, { it.end }, { it.title }))

    private fun isLong(e: CalendarEvent) = Duration.between(e.begin, e.end) >= WINDOW

    private fun highlight(visible: List<CalendarEvent>, time: Instant, countdown: Duration): CalendarEvent? {
        // The next event, if it starts within the countdown (visible is in start order; none without one) ...
        return visible.firstOrNull { it.begin > time && it.begin - countdown <= time }
            // ... else the most recently started running event (ties: the one ending first) ...
            ?: visible.filter { it.begin <= time }.maxWithOrNull(compareBy({ it.begin }, { -it.end.toEpochMilli() }))
            // ... else the next one.
            ?: visible.firstOrNull()
    }

    private fun arc(event: CalendarEvent, running: Boolean): Pair<Instant, Int> {
        // Never draw more than (almost) a full circle. An upcoming event keeps its start: the face
        // ends its arc at the hour hand at the latest.
        val start = if (running) maxOf(event.begin, event.end - MAX_ARC) else event.begin
        val duration = Duration.between(start, event.end).toMinutes().coerceIn(1, MAX_ARC.toMinutes())
        return start to duration.toInt()
    }

    /** Whole minutes until [begin], rounded up: 30s before the start is "in 1 min". */
    private fun minutesUntil(begin: Instant, time: Instant): Int {
        val seconds = Duration.between(time, begin).seconds
        return ((seconds + 59) / 60).toInt().coerceAtLeast(1)
    }

    private fun minuteOfDay(instant: Instant, zone: ZoneId): Int =
        instant.atZone(zone).toLocalTime().toSecondOfDay() / 60
}
