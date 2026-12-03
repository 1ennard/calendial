package dev.lennard.calendial

import android.content.Context
import android.content.SharedPreferences
import androidx.annotation.StringRes
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.time.LocalDate
import java.time.format.TextStyle
import java.util.Locale
import kotlin.properties.ReadWriteProperty
import kotlin.reflect.KProperty

/**
 * A language the face's texts can be written in: the date and the time string above the event title;
 * [tag] "" = the system language.
 */
data class DateLanguage(val tag: String, val name: String) {
    private val locale: Locale get() = if (tag.isEmpty()) Locale.getDefault() else Locale.forLanguageTag(tag)

    /** The time string's words: English for a system language that has none here. */
    private val words: Words get() = WORDS[locale.language] ?: WORDS.getValue("en")

    /** A running event: "Now". */
    val now: String get() = words.now

    /** The countdown to an event's start: "in 25 min". */
    fun inMinutes(minutes: Int) = words.inMinutes.replace("%d", "$minutes")

    fun weekday(day: LocalDate) = clean(day.dayOfWeek.getDisplayName(TextStyle.SHORT_STANDALONE, locale))

    fun month(day: LocalDate) = clean(day.month.getDisplayName(TextStyle.SHORT_STANDALONE, locale))

    /** "Fri 13 Nov" in this language, or "Nov 13 Fri" in the alt. date format. */
    fun sample(day: LocalDate, alt: Boolean = false) =
        if (alt) "${month(day)} ${day.dayOfMonth} ${weekday(day)}" else "${weekday(day)} ${day.dayOfMonth} ${month(day)}"

    /** "Fr." -> "Fr", "nov." -> "Nov". */
    private fun clean(name: String) = name.replace(".", "").trim().replaceFirstChar { it.titlecase(locale) }

    /** [inMinutes] holds a %d for the minutes; abbreviations without dots, like the date's names. */
    private class Words(val now: String, val inMinutes: String)

    companion object {
        /** By language code; every fixed language in [ALL] has its words. */
        private val WORDS = mapOf(
            "en" to Words("Now", "in %d min"),
            "de" to Words("Jetzt", "in %d Min"),
            "fr" to Words("En cours", "dans %d min"), // "Maintenant + dans 25 min" is too wide for the face
            "es" to Words("Ahora", "en %d min"),
            "it" to Words("Ora", "tra %d min"),
            "nl" to Words("Nu", "over %d min"),
            "pt" to Words("Agora", "em %d min"),
            "sv" to Words("Nu", "om %d min"),
            "pl" to Words("Teraz", "za %d min"),
        )

        val ALL = listOf(
            DateLanguage("", "System"),
            DateLanguage("en", "English"),
            DateLanguage("de", "Deutsch"),
            DateLanguage("fr", "Français"),
            DateLanguage("es", "Español"),
            DateLanguage("it", "Italiano"),
            DateLanguage("nl", "Nederlands"),
            DateLanguage("pt", "Português"),
            DateLanguage("sv", "Svenska"),
            DateLanguage("pl", "Polski"),
        )
    }
}

/** A setting with a few steps on a slider page (hand width, hour hand length, ring width, dial size); the face has a variant for each of them. */
interface Step {
    /** Name of the step on its settings page. */
    @get:StringRes val label: Int

    /** In the summary on the main settings screen; null for the face's default look. */
    @get:StringRes val summary: Int?
}

enum class HandWidth(override val label: Int, override val summary: Int?) : Step {
    THIN(R.string.hand_width_thin, R.string.summary_thin_hands),
    DEFAULT(R.string.step_default, null),
    THICK(R.string.hand_width_thick, R.string.summary_thick_hands),
}

enum class HourHandLength(override val label: Int, override val summary: Int?) : Step {
    SHORT(R.string.hour_hand_short, R.string.summary_short_hour_hand),
    DEFAULT(R.string.step_default, null),
    LONG(R.string.hour_hand_long, R.string.summary_long_hour_hand),
}

enum class RingWidth(override val label: Int, override val summary: Int?) : Step {
    THINNER(R.string.ring_thinner, R.string.summary_thinner_ring),
    DEFAULT(R.string.step_default, null),
    THICKER(R.string.ring_thicker, R.string.summary_thicker_ring),
}

/** The radius of the circle the dial's numbers and ticks sit on: closer to the ring or to the edge of the screen. */
enum class DialScale(override val label: Int, override val summary: Int?) : Step {
    SMALLER(R.string.scale_smaller, R.string.summary_scale_smaller),
    DEFAULT(R.string.step_default, null),
    LARGER(R.string.scale_larger, R.string.summary_scale_larger),
    LARGEST(R.string.scale_largest, R.string.summary_scale_largest),
}

/** "Font" > "Weight": of every text on the face and the dial numbers; Quicksand's weights, or the system font's. */
enum class FontWeight(@StringRes val label: Int, val systemWeight: Int) {
    REGULAR(R.string.weight_regular, 400),
    SEMIBOLD(R.string.weight_semibold, 500),
    BOLD(R.string.weight_bold, 700),
}

/** "Font" > "Size": [LARGE] draws every text on the face and the dial numbers 2 px larger. */
enum class FontSize(@StringRes val label: Int) {
    REGULAR(R.string.size_regular),
    LARGE(R.string.size_large),
}

/** What stands at an hour on the dial. */
enum class DialMark(@StringRes val label: Int) {
    NUMBERS(R.string.mark_numbers),
    DASHES(R.string.mark_dashes),
    DOTS(R.string.mark_dots),
    NONE(R.string.mark_none),
}

/**
 * How long before its start the next event is counted down ("in 25 min", accent-colored) and takes the
 * focus from a running one; [OFF]: never, an upcoming event always shows its time range.
 */
enum class Countdown(val minutes: Int, @StringRes val label: Int) {
    OFF(0, R.string.countdown_off),
    MIN_15(15, R.string.countdown_15),
    MIN_30(30, R.string.countdown_30),
    MIN_60(60, R.string.countdown_60),
}

/** How much of the date stays in always-on mode; [summary] on the main screen, null for none. */
enum class AodDate(@StringRes val label: Int, @StringRes val summary: Int?) {
    OFF(R.string.aod_date_off, null),
    DAY(R.string.aod_date_day, R.string.aod_day),
    FULL(R.string.aod_date_full, R.string.aod_date),
}

/**
 * Companion app settings, read once from the preferences. They are Compose state, so the screens
 * showing them update when one changes. They reach the watch face inside the complication data
 * (see [Complications]), so changing one saves it and republishes all slots.
 */
class Settings(context: Context) {
    private val context = context.applicationContext
    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    var systemFont by flag("system_font", false)
    var altDateFormat by flag("alt_date_format", false)
    var hideLongEvents by flag("hide_long_events", true)

    // "Daylight": the day on the ring, computed for the stored place (set by the settings screen).
    var daylight by flag("daylight", false)
    var autoLocation by flag("auto_location", true) // look the place up whenever the settings open
    var place by stored(Place.parse(prefs.getString(KEY_PLACE, null))) { putString(KEY_PLACE, it?.toString()) }

    // A small dot on the ring at the next alarm of the watch's clock app.
    var showAlarm by flag("show_alarm", false)

    // What stays visible in always-on mode.
    var aodHourHand by flag("aod_hour_hand", true)
    var aodMinuteHand by flag("aod_minute_hand", true)
    var aodDay by flag("aod_day", false)
    var aodDate by flag("aod_date", false)
    var aodRing by flag("aod_ring", false)
    var aodTitle by flag("aod_title", false)
    var aodTime by flag("aod_time", false)
    var aodCurrentHour by flag("aod_current_hour", false)
    var aodUpcomingHour by flag("aod_upcoming_hour", false)
    var aodComplication by flag("aod_complication", false)

    /** [aodDay] and [aodDate] as one choice: the face shows the whole date while [aodDate] is on, whatever [aodDay] says. */
    var aodDateMode: AodDate
        get() = when {
            aodDate -> AodDate.FULL
            aodDay -> AodDate.DAY
            else -> AodDate.OFF
        }
        set(mode) {
            aodDay = mode == AodDate.DAY
            aodDate = mode == AodDate.FULL
        }

    // "Hands"
    var handWidth by choice("hand_width", HandWidth.DEFAULT)
    var hourHandLength by choice("hour_hand_length", HourHandLength.DEFAULT)

    // "Ring" (with "Hide long events", "Daylight" and the alarm above)
    var ringWidth by choice("ring_width", RingWidth.DEFAULT)

    // "Dial"
    var majorTicks by choice("dial_major", DialMark.NUMBERS)
    var minorTicks by choice("dial_minor", DialMark.DASHES)
    var currentHour by flag("dial_current_hour", false)
    var upcomingHour by flag("dial_upcoming_hour", false)
    var uprightNumbers by flag("dial_upright", false)
    var dialScale by choice("dial_scale", DialScale.DEFAULT)

    // "Text & date"
    var fontWeight by choice("font_weight", FontWeight.SEMIBOLD)
    var fontSize by choice("font_size", FontSize.REGULAR)

    // "Text & date", "Event time" (app only: they change what the slots publish, not the face)
    var countdown by choice("countdown", Countdown.MIN_60)
    var countdownStartTime by flag("countdown_start_time", false) // "in 25 min (13:15)"
    var exactOngoingTime by flag("exact_ongoing_time", false) // "17:00–18:00" in place of "Now"

    var dateLanguage by stored(
        DateLanguage.ALL.firstOrNull { it.tag == prefs.getString(KEY_DATE_LANGUAGE, "") } ?: DateLanguage.ALL[0],
    ) { putString(KEY_DATE_LANGUAGE, it.tag) }

    private fun flag(key: String, default: Boolean) = stored(prefs.getBoolean(key, default)) { putBoolean(key, it) }

    /** Stored by the constant's name. */
    private inline fun <reified E : Enum<E>> choice(key: String, default: E) =
        stored(enumValues<E>().firstOrNull { it.name == prefs.getString(key, null) } ?: default) { putString(key, it.name) }

    private fun <T> stored(initial: T, write: SharedPreferences.Editor.(T) -> Unit) =
        object : ReadWriteProperty<Any?, T> {
            var current by mutableStateOf(initial)

            override fun getValue(thisRef: Any?, property: KProperty<*>) = current

            override fun setValue(thisRef: Any?, property: KProperty<*>, value: T) {
                if (value == current) return // e.g. the selected step picked again: nothing to republish
                current = value
                prefs.edit().apply { write(value) }.apply()
                Complications.requestUpdateAll(context)
            }
        }

    private companion object {
        const val KEY_DATE_LANGUAGE = "date_language"
        const val KEY_PLACE = "place"
    }
}
