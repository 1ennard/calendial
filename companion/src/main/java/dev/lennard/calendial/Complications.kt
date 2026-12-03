package dev.lennard.calendial

import android.app.PendingIntent
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.provider.CalendarContract
import androidx.wear.watchface.complications.data.ComplicationData
import androidx.wear.watchface.complications.data.ComplicationText
import androidx.wear.watchface.complications.data.PlainComplicationText
import androidx.wear.watchface.complications.data.RangedValueComplicationData
import androidx.wear.watchface.complications.datasource.ComplicationDataSourceUpdateRequester
import java.time.Instant

/**
 * What the slot services share: the wire format between this app and the watch face, and the
 * refresh of all slots.
 *
 * A WFF face can't run code or read this app's settings, so everything travels in the three
 * numbers of a RANGED_VALUE complication. All of them are whole numbers (exact as floats):
 *  - min   = OFFSET + the slot's head (below)
 *  - value = min + start of the event as minute of day (0..1439) + [UPCOMING] while it hasn't started
 *  - max   = value + duration in minutes (0: nothing to draw on the ring)
 *  - title, text = the two texts of the slot (the date slot: weekday, month)
 * The date slot's numbers carry the day's [Daylight] in place of an event: start = sunrise, duration
 * = minutes of daylight (0: nothing on the ring; "Daylight" off, no place, polar night). Its head is
 * the upcoming alarm's minute of day + 1 (0: no dot; see [NextAlarm]).
 * The face lays out every text itself, nothing is measured here.
 *
 * The head:
 *  - slot 0: [event] (1: it has something to show) + 2 * next day (the label gets a "+1") + 4 * accent
 *    (the label in the accent color, else white)
 *  - slot [SWITCHES_SLOT]: the [SWITCHES], one bit each, bit 0 first
 *  - slot [CHOICES_SLOT]: the [CHOICES], one octal digit ([CHOICE_BITS] bits) each, the first in the lowest digit
 *  - the date slot: the alarm (below)
 *  - every other slot: 0
 * The face hands the min of slots 1 and 2 to all of its parts (a WFF Reference), so each setting
 * travels exactly once. The OFFSET tells our data apart from the system's placeholder (0..100) on
 * the lock screen.
 *
 * tools/gen_watchface.py reads the same format: keep SWITCHES and CHOICES there in the same order.
 */
object Complications {
    const val TAG = "Calendial"

    private const val OFFSET = 10_000
    private const val GOOGLE_CALENDAR = "com.google.android.calendar"

    const val SWITCHES_SLOT = 1
    const val CHOICES_SLOT = 2
    private const val CHOICE_BITS = 3

    /** A settings word stays below this, so that max (word + start + duration) stays exact as a float. */
    private const val WORD_LIMIT = 1 shl 23

    /** Added to value - min while the event hasn't started; the face reads the start as (value - min) % 2048. */
    private const val UPCOMING = 2048

    private val SWITCHES: List<(Settings) -> Boolean> = listOf(
        Settings::systemFont,
        Settings::altDateFormat,
        Settings::aodHourHand,
        Settings::aodMinuteHand,
        Settings::aodDay,
        Settings::aodDate,
        Settings::aodRing,
        Settings::aodTitle,
        Settings::aodTime,
        Settings::aodCurrentHour,
        Settings::aodUpcomingHour,
        Settings::aodComplication,
        Settings::currentHour,
        Settings::upcomingHour,
        Settings::uprightNumbers,
        { it.fontSize == FontSize.LARGE }, // a choice of two steps: the choices word is full
    )

    private val CHOICES: List<(Settings) -> Enum<*>> = listOf(
        Settings::handWidth,
        Settings::hourHandLength,
        Settings::ringWidth,
        Settings::majorTicks,
        Settings::minorTicks,
        Settings::dialScale,
        Settings::fontWeight,
    )

    init {
        require(1 shl SWITCHES.size <= WORD_LIMIT && 1 shl (CHOICES.size * CHOICE_BITS) <= WORD_LIMIT) { "a settings word is full" }
    }

    /** What slot [slot] carries in its min besides an event: the switches, the choices or nothing (0). */
    fun word(slot: Int, settings: Settings): Int = when (slot) {
        SWITCHES_SLOT -> SWITCHES.foldIndexed(0) { i, word, isOn -> if (isOn(settings)) word or (1 shl i) else word }
        CHOICES_SLOT -> CHOICES.foldIndexed(0) { i, word, value ->
            val step = value(settings).ordinal
            require(step < 1 shl CHOICE_BITS) { "too many steps for a digit" }
            word or (step shl (i * CHOICE_BITS))
        }
        else -> 0
    }

    /**
     * Slot 0's head: it has something to show, the label in the [accent] color (else white), and a
     * white "+1" after it if the event starts on the [nextDay].
     */
    fun event(accent: Boolean, nextDay: Boolean) = 1 + 2 * (if (nextDay) 1 else 0) + 4 * (if (accent) 1 else 0)

    /** [head]: see above ([word], [event]). */
    fun rangedValue(
        head: Int = 0,
        title: String = "",
        text: String = "",
        startMinute: Int = 0,
        durationMinutes: Int = 0,
        upcoming: Boolean = false,
        tap: PendingIntent? = null,
    ): ComplicationData {
        val min = OFFSET + head
        val value = min + startMinute + if (upcoming) UPCOMING else 0
        val max = value + durationMinutes
        return RangedValueComplicationData.Builder(value.toFloat(), min.toFloat(), max.toFloat(), plain(text))
            .setTitle(plain(title))
            .setText(plain(text))
            .setTapAction(tap)
            .build()
    }

    /** The date slot's data: the names in the date language, the day's daylight, the upcoming [alarm] (minute of day). */
    fun date(weekday: String, month: String, daylight: Daylight, alarm: Int?, tap: PendingIntent) = rangedValue(
        head = alarm?.plus(1) ?: 0,
        title = weekday,
        text = month,
        startMinute = daylight.sunrise,
        durationMinutes = daylight.minutes,
        tap = tap,
    )

    fun plain(text: String): ComplicationText = PlainComplicationText.Builder(text).build()

    private val SERVICES = listOf(
        EventSlot0Service::class.java,
        EventSlot1Service::class.java,
        EventSlot2Service::class.java,
        EventSlot3Service::class.java,
        EventSlot4Service::class.java,
        EventSlot5Service::class.java,
        DateSlotService::class.java,
    )

    /** Ask every active instance of every slot (and the date) to refresh. */
    fun requestUpdateAll(context: Context) {
        SERVICES.forEach {
            ComplicationDataSourceUpdateRequester
                .create(context, ComponentName(context, it))
                .requestUpdateAll()
        }
    }

    /** Opens the calendar at [time] (Google Calendar's start screen if it can't show a time). */
    fun calendarIntent(context: Context, time: Instant, requestCode: Int): PendingIntent {
        val uri = CalendarContract.CONTENT_URI.buildUpon()
            .appendPath("time")
            .appendPath(time.toEpochMilli().toString())
            .build()
        val intent = Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val pm = context.packageManager
        val launch = intent.takeIf { it.resolveActivity(pm) != null }
            ?: pm.getLaunchIntentForPackage(GOOGLE_CALENDAR)
            ?: intent
        return PendingIntent.getActivity(
            context,
            requestCode,
            launch,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
    }
}
