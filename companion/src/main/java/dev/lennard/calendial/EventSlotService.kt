package dev.lennard.calendial

import android.app.PendingIntent
import android.content.Intent
import android.util.Log
import androidx.wear.watchface.complications.data.ComplicationData
import androidx.wear.watchface.complications.data.ComplicationType
import androidx.wear.watchface.complications.data.NoDataComplicationData
import androidx.wear.watchface.complications.data.ShortTextComplicationData
import androidx.wear.watchface.complications.datasource.ComplicationDataTimeline
import androidx.wear.watchface.complications.datasource.ComplicationRequest
import androidx.wear.watchface.complications.datasource.SuspendingTimelineComplicationDataSourceService
import androidx.wear.watchface.complications.datasource.TimeInterval
import androidx.wear.watchface.complications.datasource.TimelineEntry
import dev.lennard.calendial.Complications.TAG
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.time.Duration
import java.time.Instant
import java.time.LocalTime
import java.time.ZoneId

/**
 * Publishes the [slot]-th calendar event (0 = the focused one) of the coming 24 hours, in the
 * format described in [Complications]:
 *  - start / duration = the event's arc (the duration may reach past midnight)
 *  - title = label, one color: "Now" or "17:00–18:00" in white (the face adds a white "+1" for the
 *            next day), the countdown "in 59 min" (or "in 59 min (13:15)" with "Display event start time")
 *            in the accent color. The words are in the date language ([DateLanguage.now],
 *            [DateLanguage.inMinutes]).
 *  - text  = event title (in the accent color)
 * Slots 1 and 2 also carry the settings for the whole face, with or without an event
 * ([Complications.word]).
 *
 * Results are sent as a timeline so the face switches exactly when an event starts or ends and
 * counts down minute by minute, without waiting for the next update request. Which event goes
 * into which slot is decided by [EventSchedule].
 *
 * Debug log (used by the emulator tests): adb shell setprop log.tag.Calendial DEBUG
 */
abstract class EventSlotService(private val slot: Int) :
    SuspendingTimelineComplicationDataSourceService() {

    /**
     * The texts of a slot: the label [line] ("in 25 min", "Now", "17:00–18:00"), in the accent color
     * or white, above the [title], and a white "+1" after the line for an event on the [nextDay].
     */
    private data class Texts(val line: String, val accent: Boolean, val title: String, val nextDay: Boolean = false)

    override fun onComplicationActivated(complicationInstanceId: Int, type: ComplicationType) {
        CalendarChangeJob.ensureScheduled(this)
    }

    override suspend fun onComplicationRequest(request: ComplicationRequest): ComplicationDataTimeline {
        CalendarChangeJob.ensureScheduled(this)
        val type = request.complicationType
        val settings = Settings(this)
        val word = Complications.word(slot, settings)

        if (!CalendarRepository.hasPermission(this)) {
            if (Log.isLoggable(TAG, Log.DEBUG)) Log.d(TAG, "slot=$slot no-permission")
            return ComplicationDataTimeline(if (slot == 0) permissionPrompt(type) else empty(type, word), emptyList())
        }

        val now = Instant.now()
        val window = EventSchedule.WINDOW
        // Look 48h ahead: events starting up to 24h after the horizon enter the window later.
        val events = withContext(Dispatchers.IO) {
            CalendarRepository.query(this@EventSlotService, now, now + window + window)
        }
        val zone = ZoneId.systemDefault()
        val language = settings.dateLanguage
        val startTime = settings.countdownStartTime
        val options = LabelOptions(Duration.ofMinutes(settings.countdown.minutes.toLong()), settings.exactOngoingTime)
        fun stateAt(time: Instant) = EventSchedule.slot(events, slot, time, zone, settings.hideLongEvents, options)

        // State at every breakpoint, without consecutive duplicates (most minutes only change slot 0).
        val states = mutableListOf(now to stateAt(now))
        for (point in EventSchedule.breakpoints(events, now, zone, options.countdown)) {
            val state = stateAt(point)
            if (state != states.last().second) states += point to state
        }
        val kept = states.take(EventSchedule.MAX_ENTRIES + 1)
        val entries = kept.drop(1).mapIndexed { i, (start, state) ->
            // The last kept entry lasts until the horizon; periodic updates refresh before that.
            val end = kept.getOrNull(i + 2)?.first ?: (now + window)
            TimelineEntry(TimeInterval(start, end), data(type, state, word, language, startTime))
        }
        val current = states.first().second
        logState(current, word, language, startTime, entries.size)
        return ComplicationDataTimeline(data(type, current, word, language, startTime), entries)
    }

    override fun getPreviewData(type: ComplicationType): ComplicationData =
        build(
            type,
            Complications.word(slot, Settings(this)),
            Texts(Label.Time(LocalTime.of(13, 15), LocalTime.of(14, 15)).range, false, getString(R.string.preview_title)),
            startMinute = 13 * 60 + 15,
            durationMinutes = 60,
        )

    private fun data(
        type: ComplicationType,
        state: SlotState?,
        word: Int,
        language: DateLanguage,
        startTime: Boolean,
    ): ComplicationData {
        state ?: return empty(type, word)
        val texts = texts(state, language, startTime)
        return build(
            type,
            word,
            texts,
            state.startMinute,
            state.durationMinutes,
            state.upcoming,
            tap = if (slot == 0) Complications.calendarIntent(this, state.event.begin, requestCode = 1) else null,
        )
    }

    private fun permissionPrompt(type: ComplicationType) = build(
        type,
        word = 0,
        Texts(getString(R.string.permission_title), true, getString(R.string.permission_text)),
        tap = PendingIntent.getActivity(
            this,
            0,
            Intent(this, SettingsActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        ),
    )

    /** Nothing to show; slots 1 and 2 still carry their settings word. */
    private fun empty(type: ComplicationType, word: Int): ComplicationData =
        if (type == ComplicationType.RANGED_VALUE) Complications.rangedValue(word) else NoDataComplicationData()

    private fun build(
        type: ComplicationType,
        word: Int,
        texts: Texts,
        startMinute: Int = 0,
        durationMinutes: Int = 0,
        upcoming: Boolean = false,
        tap: PendingIntent? = null,
    ): ComplicationData = when (type) {
        ComplicationType.RANGED_VALUE -> Complications.rangedValue(
            // Slot 0 says what to show; the gray slots only draw their arc (and 1 and 2 carry the settings).
            if (slot == 0) Complications.event(texts.accent, texts.nextDay) else word,
            title = texts.line,
            text = texts.title,
            startMinute = startMinute,
            durationMinutes = durationMinutes,
            upcoming = upcoming,
            tap = tap,
        )

        // For other watch faces.
        ComplicationType.SHORT_TEXT ->
            ShortTextComplicationData.Builder(Complications.plain(texts.title), Complications.plain(texts.title))
                .setTitle(Complications.plain(if (texts.nextDay) "${texts.line} +1" else texts.line))
                .setTapAction(tap)
                .build()

        else -> NoDataComplicationData()
    }

    /**
     * The label (in the date [language]) is white, but for the countdown in the accent color, with the
     * event's start after it with [startTime]: "in 25 min (13:15)".
     */
    private fun texts(state: SlotState, language: DateLanguage, startTime: Boolean): Texts {
        val title = state.event.title.ifEmpty { getString(R.string.no_title) }
        return when (val l = state.label) {
            is Label.StartsIn -> {
                val countdown = language.inMinutes(l.minutes)
                Texts(if (startTime) "$countdown (${l.start})" else countdown, true, title)
            }
            is Label.Time -> Texts(l.range, false, title, l.nextDay)
            Label.Now -> Texts(language.now, false, title)
        }
    }

    private fun logState(state: SlotState?, word: Int, language: DateLanguage, startTime: Boolean, entries: Int) {
        if (!Log.isLoggable(TAG, Log.DEBUG)) return
        if (state == null) {
            Log.d(TAG, "slot=$slot empty word=$word entries=$entries")
            return
        }
        val t = texts(state, language, startTime)
        Log.d(
            TAG,
            "slot=$slot label=\"${t.line}\" accent=${t.accent} nextDay=${t.nextDay} title=\"${t.title}\" " +
                "start=${state.startMinute} duration=${state.durationMinutes} upcoming=${state.upcoming} word=$word entries=$entries",
        )
    }
}

// One service per slot: the data source can't tell which slot of the face it serves.
class EventSlot0Service : EventSlotService(0)
class EventSlot1Service : EventSlotService(1)
class EventSlot2Service : EventSlotService(2)
class EventSlot3Service : EventSlotService(3)
class EventSlot4Service : EventSlotService(4)
class EventSlot5Service : EventSlotService(5)
