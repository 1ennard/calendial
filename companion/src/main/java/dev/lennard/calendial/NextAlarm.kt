package dev.lennard.calendial

import java.time.Duration
import java.time.Instant
import java.time.ZoneId

/**
 * The next alarm as a dot on the ring ("Upcoming alarm"): only while it is at most 24h ahead,
 * because on a 24h dial an alarm further away would stand where a time of the next 24h is.
 * Pure Kotlin, unit tested.
 */
object NextAlarm {
    private val WINDOW: Duration = EventSchedule.WINDOW

    /** Local minute of day of the alarm at [trigger], if it is shown at [time]; else null. */
    fun minute(trigger: Instant?, time: Instant, zone: ZoneId): Int? {
        trigger ?: return null
        if (trigger <= time || trigger > time + WINDOW) return null
        return trigger.atZone(zone).toLocalTime().toSecondOfDay() / 60
    }

    /** When the dot appears (24h ahead) and goes (when the alarm rings), as far as after [now]. */
    fun breakpoints(trigger: Instant?, now: Instant): List<Instant> =
        listOfNotNull(trigger?.minus(WINDOW), trigger).filter { it > now }
}
