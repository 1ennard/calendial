package dev.lennard.calendial

import android.app.AlarmManager
import android.util.Log
import androidx.wear.watchface.complications.data.ComplicationData
import androidx.wear.watchface.complications.data.ComplicationType
import androidx.wear.watchface.complications.data.NoDataComplicationData
import androidx.wear.watchface.complications.datasource.ComplicationDataTimeline
import androidx.wear.watchface.complications.datasource.ComplicationRequest
import androidx.wear.watchface.complications.datasource.SuspendingTimelineComplicationDataSourceService
import androidx.wear.watchface.complications.datasource.TimeInterval
import androidx.wear.watchface.complications.datasource.TimelineEntry
import dev.lennard.calendial.Complications.TAG
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/**
 * The date slot of the face, in the format described in [Complications]: title = weekday,
 * text = month, both in the chosen date language (the day number comes from the face itself), the
 * day's [Daylight] for the band on the ring ("Daylight" setting) and the upcoming alarm ("Upcoming
 * alarm", see [NextAlarm]). The timeline switches the names and the daylight at midnight,
 * and shows the alarm's dot 24h before it rings, until it rings. Tapping the date opens the calendar.
 */
class DateSlotService : SuspendingTimelineComplicationDataSourceService() {

    override suspend fun onComplicationRequest(request: ComplicationRequest): ComplicationDataTimeline {
        if (request.complicationType != ComplicationType.RANGED_VALUE) {
            return ComplicationDataTimeline(NoDataComplicationData(), emptyList())
        }
        val settings = Settings(this)
        val zone = ZoneId.systemDefault()
        val now = Instant.now()
        val today = LocalDate.now(zone)
        val alarm = if (settings.showAlarm) nextAlarm() else null
        val midnights = (1L..DAYS_AHEAD).map { startOf(today.plusDays(it)) }
        val points = (midnights + NextAlarm.breakpoints(alarm, now)).filter { it < midnights.last() }.distinct().sorted()
        val entries = points.mapIndexed { i, start ->
            TimelineEntry(TimeInterval(start, points.getOrNull(i + 1) ?: midnights.last()), data(start, alarm, settings))
        }
        if (Log.isLoggable(TAG, Log.DEBUG)) {
            val language = settings.dateLanguage
            val sun = daylight(today, settings)
            Log.d(
                TAG,
                "slot=date weekday=\"${language.weekday(today)}\" month=\"${language.month(today)}\" " +
                    "sunrise=${sun.sunrise} daylight=${sun.minutes} alarm=${NextAlarm.minute(alarm, now, zone) ?: "none"}",
            )
        }
        return ComplicationDataTimeline(data(now, alarm, settings), entries)
    }

    override fun getPreviewData(type: ComplicationType): ComplicationData? =
        if (type == ComplicationType.RANGED_VALUE) {
            data(Instant.now(), null, Settings(this))
        } else {
            null
        }

    /** What the slot shows from [time] on: the names and daylight of that day, the alarm if it is due. */
    private fun data(time: Instant, alarm: Instant?, settings: Settings): ComplicationData {
        val zone = ZoneId.systemDefault()
        val day = time.atZone(zone).toLocalDate()
        return Complications.date(
            settings.dateLanguage.weekday(day),
            settings.dateLanguage.month(day),
            daylight(day, settings),
            NextAlarm.minute(alarm, time, zone),
            Complications.calendarIntent(this, startOf(day), requestCode = 2),
        )
    }

    private fun daylight(day: LocalDate, settings: Settings): Daylight {
        val place = settings.place?.takeIf { settings.daylight } ?: return Daylight.NONE
        return Sun.daylight(day, place, ZoneId.systemDefault())
    }

    /** The next alarm of the watch's clock app (no permission needed). */
    private fun nextAlarm(): Instant? =
        getSystemService(AlarmManager::class.java).nextAlarmClock?.let { Instant.ofEpochMilli(it.triggerTime) }

    private fun startOf(day: LocalDate) = day.atStartOfDay(ZoneId.systemDefault()).toInstant()

    private companion object {
        const val DAYS_AHEAD = 7L
    }
}
