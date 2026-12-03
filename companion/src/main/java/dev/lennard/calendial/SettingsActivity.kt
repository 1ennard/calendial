package dev.lennard.calendial

import android.Manifest
import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.input.rotary.onRotaryScrollEvent
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.wear.compose.foundation.lazy.TransformingLazyColumn
import androidx.wear.compose.foundation.lazy.TransformingLazyColumnItemScope
import androidx.wear.compose.foundation.lazy.TransformingLazyColumnScope
import androidx.wear.compose.foundation.lazy.rememberTransformingLazyColumnState
import androidx.wear.compose.material3.AppScaffold
import androidx.wear.compose.material3.Button
import androidx.wear.compose.material3.ButtonDefaults
import androidx.wear.compose.material3.ListHeader
import androidx.wear.compose.material3.ListHeaderDefaults
import androidx.wear.compose.material3.ListSubHeader
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.RadioButton
import androidx.wear.compose.material3.ScreenScaffold
import androidx.wear.compose.material3.Slider
import androidx.wear.compose.material3.SurfaceTransformation
import androidx.wear.compose.material3.SwitchButton
import androidx.wear.compose.material3.Text
import androidx.wear.compose.material3.TimeText
import androidx.wear.compose.material3.dynamicColorScheme
import androidx.wear.compose.material3.lazy.rememberTransformationSpec
import androidx.wear.compose.material3.lazy.transformedHeight
import androidx.wear.compose.navigation.SwipeDismissableNavHost
import androidx.wear.compose.navigation.composable
import androidx.wear.compose.navigation.currentBackStackEntryAsState
import androidx.wear.compose.navigation.rememberSwipeDismissableNavController
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.abs
import kotlin.math.sign
import kotlin.reflect.KMutableProperty0

/**
 * Settings for the watch face (Compose for Wear OS, Material 3, in the system's colors), opened
 * from the launcher or by tapping "Tap to allow calendar" on the face. Asks for calendar access
 * while it is missing.
 *
 * The main screen is a menu: a screen per part of the face, from the outside in (dial, ring, hands,
 * text & date), then always-on. Each row there sums up what differs from the default. A setting with
 * a few steps opens a slider page with a preview of the face; a pick from a list opens that list.
 */
class SettingsActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val settings = Settings(this)
        setContent {
            val scope = rememberCoroutineScope()
            val lookup = remember { PlaceLookup(applicationContext, settings, scope) }
            // With "Automatically update location", the place for "Daylight" is looked up whenever the settings open.
            LaunchedEffect(Unit) { if (settings.daylight && settings.autoLocation) lookup.start() }
            val navController = rememberSwipeDismissableNavController()
            val route = navController.currentBackStackEntryAsState().value?.destination?.route
            val open: (String) -> Unit = { navController.navigate(it) }
            val close: () -> Unit = { navController.popBackStack() }
            MaterialTheme(colorScheme = dynamicColorScheme(this) ?: MaterialTheme.colorScheme) {
                // Like the system's slider screens, a slider page shows its title in place of the time.
                AppScaffold(timeText = { if (route !in SLIDERS.keys) TimeText() }) {
                    SwipeDismissableNavHost(navController, startDestination = MAIN) {
                        composable(MAIN) { MainScreen(settings, open) }
                        composable(DIAL) { DialScreen(settings, open) }
                        composable(EVEN_HOURS) { MarkScreen(R.string.dial_even_hours, settings, settings::majorTicks) }
                        composable(ODD_HOURS) { MarkScreen(R.string.dial_odd_hours, settings, settings::minorTicks) }
                        composable(RING) { RingScreen(settings, lookup, open) }
                        composable(HANDS) { HandsScreen(settings, open) }
                        composable(TEXT) { TextScreen(settings, open) }
                        composable(LANGUAGE) { LanguageScreen(settings, close) }
                        composable(FONT) { FontScreen(settings) }
                        composable(COUNTDOWN) { CountdownScreen(settings) }
                        composable(AOD) { AodScreen(settings, open) }
                        composable(AOD_DATE) { AodDateScreen(settings, close) }
                        SLIDERS.forEach { (route, page) -> composable(route) { SliderScreen(settings, page) } }
                    }
                }
            }
        }
    }
}

private const val MAIN = "main"
private const val DIAL = "dial"
private const val EVEN_HOURS = "even_hours"
private const val ODD_HOURS = "odd_hours"
private const val DIAL_SIZE = "dial_size"
private const val RING = "ring"
private const val RING_WIDTH = "ring_width"
private const val HANDS = "hands"
private const val HAND_WIDTH = "hand_width"
private const val HOUR_HAND_LENGTH = "hour_hand_length"
private const val TEXT = "text"
private const val LANGUAGE = "language"
private const val FONT = "font"
private const val COUNTDOWN = "countdown"
private const val AOD = "aod"
private const val AOD_DATE = "aod_date"

/** The slider pages, by route. */
private val SLIDERS: Map<String, (Settings) -> StylePage> = mapOf(
    DIAL_SIZE to { s -> stylePage(R.string.dial_size_title, DialScale.entries, s::dialScale) },
    RING_WIDTH to { s -> stylePage(R.string.ring_width, RingWidth.entries, s::ringWidth) },
    HAND_WIDTH to { s -> stylePage(R.string.hand_width, HandWidth.entries, s::handWidth) },
    HOUR_HAND_LENGTH to { s -> stylePage(R.string.hour_hand_length, HourHandLength.entries, s::hourHandLength) },
)

// ---------------------------------------------------------------------------------- main screen

@Composable
private fun MainScreen(settings: Settings, open: (String) -> Unit) {
    val context = LocalContext.current
    var hasPermission by remember { mutableStateOf(CalendarRepository.hasPermission(context)) }
    val permissionRequest = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        hasPermission = granted
        if (granted) Complications.requestUpdateAll(context)
    }
    var asked by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        if (!hasPermission && !asked) {
            asked = true
            permissionRequest.launch(Manifest.permission.READ_CALENDAR)
        }
    }

    SettingsList(R.string.settings_title) {
        if (!hasPermission) {
            item {
                Button(
                    onClick = { permissionRequest.launch(Manifest.permission.READ_CALENDAR) },
                    modifier = rowModifier(),
                    transformation = rowTransformation(),
                    label = { Text(stringResource(R.string.permission_button)) },
                )
            }
        }
        link(R.string.setting_dial, { dialSummary(settings) }) { open(DIAL) }
        link(R.string.setting_ring, { ringSummary(settings) }) { open(RING) }
        link(R.string.setting_hands, { changes(settings.handWidth.summary, settings.hourHandLength.summary) }) { open(HANDS) }
        link(R.string.setting_text, { textSummary(settings) }) { open(TEXT) }
        link(R.string.setting_aod, { aodSummary(settings) }) { open(AOD) }
    }
}

/** What differs from the default look, "Thin hands, Long hour hand"; "Default" if nothing does. */
@Composable
private fun changes(vararg parts: Int?) = summary(parts.filterNotNull().map { stringResource(it) })

@Composable
private fun summary(parts: List<String>) = parts.joinToString().ifEmpty { stringResource(R.string.default_look) }

/** The marks if they aren't the default ones ("Dots / None": even / odd hours), then the rest. */
@Composable
private fun dialSummary(s: Settings): String {
    val marks = "${stringResource(s.majorTicks.label)} / ${stringResource(s.minorTicks.label)}"
        .takeIf { s.majorTicks != DialMark.NUMBERS || s.minorTicks != DialMark.DASHES }
    val rest = listOfNotNull(
        R.string.summary_current_hour.takeIf { s.currentHour },
        R.string.summary_upcoming_hour.takeIf { s.upcomingHour },
        R.string.dial_upright_numbers.takeIf { s.uprightNumbers },
        s.dialScale.summary,
    ).map { stringResource(it) }
    return summary(listOfNotNull(marks) + rest)
}

@Composable
private fun ringSummary(s: Settings) = changes(
    s.ringWidth.summary,
    R.string.summary_long_events.takeIf { !s.hideLongEvents },
    R.string.summary_daylight.takeIf { s.daylight },
    R.string.summary_alarm.takeIf { s.showAlarm },
)

/**
 * Today's date as the face shows it now, then the font and the event time if not the default ones:
 * "Fri 13 Nov, Bold, Countdown 15 min".
 */
@Composable
private fun textSummary(s: Settings): String {
    val font = listOfNotNull(
        s.fontWeight.label.takeIf { s.fontWeight != FontWeight.SEMIBOLD },
        R.string.summary_large_text.takeIf { s.fontSize == FontSize.LARGE },
        R.string.setting_system_font.takeIf { s.systemFont },
    ).map { stringResource(it) }
    val time = listOfNotNull(
        stringResource(R.string.summary_countdown, stringResource(s.countdown.label)).takeIf { s.countdown != Countdown.MIN_60 },
        stringResource(R.string.summary_exact_ongoing_time).takeIf { s.exactOngoingTime },
    )
    return (listOf(s.dateLanguage.sample(LocalDate.now(), s.altDateFormat)) + font + time).joinToString()
}

@Composable
private fun aodSummary(s: Settings): String {
    val on = aodAboveDate(s).filter { it.second.get() }.map { it.first } +
        listOfNotNull(s.aodDateMode.summary) +
        aodBelowDate(s).filter { it.second.get() }.map { it.first }
    return on.map { stringResource(it) }.joinToString().ifEmpty { stringResource(R.string.aod_nothing) }
}

// ---------------------------------------------------------------------------------- dial

/** What stands at the hours around the face, with a preview of the face on top. */
@Composable
private fun DialScreen(settings: Settings, open: (String) -> Unit) {
    SettingsList(R.string.setting_dial) {
        preview(settings)
        link(R.string.dial_even_hours, { stringResource(settings.majorTicks.label) }) { open(EVEN_HOURS) }
        link(R.string.dial_odd_hours, { stringResource(settings.minorTicks.label) }) { open(ODD_HOURS) }
        link(R.string.dial_size, { stringResource(settings.dialScale.label) }) { open(DIAL_SIZE) }
        switch(R.string.dial_current_hour, settings::currentHour)
        switch(R.string.dial_upcoming_hour, settings::upcomingHour)
        switch(R.string.dial_upright_numbers, settings::uprightNumbers)
    }
}

/** Picks the mark of the even or the odd hours; the preview on top shows it right away. */
@Composable
private fun MarkScreen(title: Int, settings: Settings, setting: KMutableProperty0<DialMark>) {
    SettingsList(title) {
        preview(settings)
        DialMark.entries.forEach { mark ->
            radio(mark == setting.get(), { stringResource(mark.label) }) { setting.set(mark) }
        }
    }
}

// ---------------------------------------------------------------------------------- ring

/** Everything on the event ring: its width, which events, the alarm's dot and the daylight under them. */
@Composable
private fun RingScreen(settings: Settings, lookup: PlaceLookup, open: (String) -> Unit) {
    val context = LocalContext.current
    var hasPermission by remember { mutableStateOf(Locator.hasPermission(context)) }
    val permissionRequest = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        hasPermission = granted
        if (granted) lookup.start()
    }
    // The first time, this asks for location access; once granted, it looks the place up.
    fun locate() = if (hasPermission) lookup.start() else permissionRequest.launch(Locator.PERMISSION)
    val place = settings.place

    SettingsList(R.string.setting_ring) {
        preview(settings)
        link(R.string.width, { stringResource(settings.ringWidth.label) }) { open(RING_WIDTH) }
        switch(R.string.setting_hide_long_events, settings::hideLongEvents) {
            stringResource(R.string.setting_hide_long_events_summary)
        }
        switch(R.string.setting_alarm, settings::showAlarm) { stringResource(R.string.setting_alarm_summary) }
        subHeader(R.string.setting_daylight)
        item {
            SwitchButton(
                checked = settings.daylight,
                onCheckedChange = {
                    settings.daylight = it
                    if (it && place == null) locate() // nothing to show without a place
                },
                modifier = rowModifier(),
                transformation = rowTransformation(),
                label = { Text(stringResource(R.string.daylight_on_ring)) },
                secondaryLabel = {
                    Text(if (place == null) stringResource(R.string.daylight_needs_place) else sunTimes(place))
                },
            )
        }
        switch(R.string.daylight_auto_location, settings::autoLocation)
        item {
            Button(
                onClick = ::locate,
                modifier = rowModifier(),
                transformation = rowTransformation(),
                colors = ButtonDefaults.filledTonalButtonColors(),
                label = { Text(stringResource(R.string.daylight_location)) },
                secondaryLabel = {
                    Text(
                        when {
                            lookup.running -> stringResource(R.string.daylight_locating)
                            !hasPermission -> stringResource(R.string.daylight_allow_location)
                            place == null -> stringResource(R.string.daylight_tap_to_locate)
                            else -> coordinates(place)
                        },
                    )
                },
            )
        }
        item {
            Text(
                stringResource(if (settings.autoLocation) R.string.daylight_hint_auto else R.string.daylight_hint),
                modifier = rowModifier().padding(horizontal = 12.dp),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

/** Looks up the place for "Daylight", only while the settings are open (see [Locator]). */
private class PlaceLookup(private val context: Context, private val settings: Settings, private val scope: CoroutineScope) {
    var running by mutableStateOf(false)
        private set

    fun start() {
        if (running || !Locator.hasPermission(context)) return
        running = true
        scope.launch {
            Locator.current(context)?.let { settings.place = it }
            running = false
        }
    }
}

private val CLOCK: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT)

private fun clock(minute: Int) = CLOCK.format(LocalTime.of(minute / 60, minute % 60))

/** Today's sunrise and sunset at the stored place, or why there are none. */
@Composable
private fun sunTimes(place: Place): String {
    val day = Sun.daylight(LocalDate.now(), place, ZoneId.systemDefault())
    return when (day.minutes) {
        0 -> stringResource(R.string.daylight_polar_night)
        Daylight.FULL_DAY -> stringResource(R.string.daylight_midnight_sun)
        else -> stringResource(R.string.daylight_times, clock(day.sunrise), clock(day.sunset))
    }
}

/** "52.52° N, 13.40° E". */
private fun coordinates(place: Place) = String.format(
    Locale.ROOT, "%.2f° %s, %.2f° %s",
    abs(place.latitude), if (place.latitude >= 0) "N" else "S",
    abs(place.longitude), if (place.longitude >= 0) "E" else "W",
)

// ---------------------------------------------------------------------------------- hands

@Composable
private fun HandsScreen(settings: Settings, open: (String) -> Unit) {
    SettingsList(R.string.setting_hands) {
        preview(settings)
        link(R.string.width, { stringResource(settings.handWidth.label) }) { open(HAND_WIDTH) }
        link(R.string.hour_hand_length, { stringResource(settings.hourHandLength.label) }) { open(HOUR_HAND_LENGTH) }
    }
}

// ---------------------------------------------------------------------------------- text & date

/**
 * The font of the face's texts, the date's format and language (each format shown with today's date), and
 * the time string above the event title.
 */
@Composable
private fun TextScreen(settings: Settings, open: (String) -> Unit) {
    val today = LocalDate.now()
    val language = settings.dateLanguage
    SettingsList(R.string.setting_text) {
        switch(R.string.setting_system_font, settings::systemFont)
        link(R.string.setting_font, { "${stringResource(settings.fontWeight.label)}, ${stringResource(settings.fontSize.label)}" }) {
            open(FONT)
        }
        subHeader(R.string.text_date)
        listOf(false, true).forEach { alt ->
            radio(settings.altDateFormat == alt, { language.sample(today, alt) }) { settings.altDateFormat = alt }
        }
        link(R.string.setting_date_language, { language.name }) { open(LANGUAGE) }
        subHeader(R.string.text_event_time)
        link(R.string.setting_countdown, { countdownSummary(settings) }) { open(COUNTDOWN) }
        switch(R.string.setting_exact_ongoing_time, settings::exactOngoingTime)
    }
}

/** "60 min", "15 min, with start time", "Off". */
@Composable
private fun countdownSummary(s: Settings): String = listOfNotNull(
    stringResource(s.countdown.label),
    stringResource(R.string.summary_countdown_start_time).takeIf { s.countdown != Countdown.OFF && s.countdownStartTime },
).joinToString()

/** How long before its start the next event is counted down, and whether its start time follows ("in 25 min (13:15)"). */
@Composable
private fun CountdownScreen(settings: Settings) {
    SettingsList(R.string.setting_countdown) {
        // Grayed out while there is no countdown to show it with.
        switch(R.string.setting_countdown_start_time, settings::countdownStartTime, enabled = settings.countdown != Countdown.OFF)
        Countdown.entries.reversed().forEach { step -> // 60 min first, as the default; Off last
            radio(step == settings.countdown, { stringResource(step.label) }) { settings.countdown = step }
        }
    }
}

/** The weight and the size of the face's texts and dial numbers: two lists on one screen, so it stays open. */
@Composable
private fun FontScreen(settings: Settings) {
    SettingsList(R.string.setting_font) {
        subHeader(R.string.font_weight)
        FontWeight.entries.forEach { weight ->
            radio(weight == settings.fontWeight, { stringResource(weight.label) }) { settings.fontWeight = weight }
        }
        subHeader(R.string.font_size)
        FontSize.entries.forEach { size ->
            radio(size == settings.fontSize, { stringResource(size.label) }) { settings.fontSize = size }
        }
    }
}

/** Picks the language of the weekday / month on the face. */
@Composable
private fun LanguageScreen(settings: Settings, close: () -> Unit) {
    val today = LocalDate.now()
    val alt = settings.altDateFormat
    val current = settings.dateLanguage
    SettingsList(R.string.setting_date_language) {
        DateLanguage.ALL.forEach { language ->
            radio(language == current, { language.name }, { language.sample(today, alt) }) {
                settings.dateLanguage = language
                close()
            }
        }
    }
}

// ---------------------------------------------------------------------------------- always-on

/** What can stay visible in always-on mode, in the order the parts sit on the face: before the date ... */
private fun aodAboveDate(s: Settings): List<Pair<Int, KMutableProperty0<Boolean>>> = listOf(
    R.string.aod_hour_hand to s::aodHourHand,
    R.string.aod_minute_hand to s::aodMinuteHand,
    R.string.aod_current_hour to s::aodCurrentHour,
    R.string.aod_upcoming_hour to s::aodUpcomingHour,
    R.string.aod_ring to s::aodRing,
)

/** ... and after it. */
private fun aodBelowDate(s: Settings): List<Pair<Int, KMutableProperty0<Boolean>>> = listOf(
    R.string.aod_time to s::aodTime,
    R.string.aod_title to s::aodTitle,
    R.string.aod_complication to s::aodComplication,
)

@Composable
private fun AodScreen(settings: Settings, open: (String) -> Unit) {
    SettingsList(R.string.setting_aod) {
        aodAboveDate(settings).forEach { (label, setting) -> switch(label, setting) }
        link(R.string.aod_date, { stringResource(settings.aodDateMode.label) }) { open(AOD_DATE) }
        aodBelowDate(settings).forEach { (label, setting) -> switch(label, setting) }
    }
}

/** Off, the day only or the whole date in always-on mode. */
@Composable
private fun AodDateScreen(settings: Settings, close: () -> Unit) {
    SettingsList(R.string.aod_date) {
        AodDate.entries.forEach { mode ->
            radio(mode == settings.aodDateMode, { stringResource(mode.label) }) {
                settings.aodDateMode = mode
                close()
            }
        }
    }
}

// ---------------------------------------------------------------------------------- slider pages

/** A setting with a few steps, on a page of its own. */
private class StylePage(val title: Int, val steps: List<Step>, val index: () -> Int, val select: (Int) -> Unit)

private fun <E> stylePage(title: Int, steps: List<E>, setting: KMutableProperty0<E>) where E : Enum<E>, E : Step =
    StylePage(title, steps, { setting.get().ordinal }, { setting.set(steps[it]) })

/** A preview of the face, the step's name and a slider. The crown moves the slider too. */
@Composable
private fun SliderScreen(settings: Settings, newPage: (Settings) -> StylePage) {
    val page = remember(settings) { newPage(settings) }
    val index = page.index()
    val focus = remember { FocusRequester() }
    var rotary by remember { mutableFloatStateOf(0f) }
    LaunchedEffect(Unit) { focus.requestFocus() }
    ScreenScaffold {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .onRotaryScrollEvent { event ->
                    rotary += event.verticalScrollPixels
                    if (abs(rotary) >= ROTARY_STEP) {
                        page.select((index + sign(rotary).toInt()).coerceIn(page.steps.indices))
                        rotary = 0f
                    }
                    true
                }
                .focusRequester(focus)
                .focusable(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text(stringResource(page.title), style = MaterialTheme.typography.titleSmall)
            FacePreview(settings, Modifier.padding(top = 4.dp).size(PREVIEW_SIZE))
            Text(
                stringResource(page.steps[index].label),
                modifier = Modifier.padding(vertical = 2.dp),
                color = MaterialTheme.colorScheme.primary,
                style = MaterialTheme.typography.labelMedium,
            )
            // The bar counts from 1, so the first step shows a filled part too and the last one fills it.
            Slider(
                value = index + 1,
                onValueChange = { page.select((it - 1).coerceIn(page.steps.indices)) },
                valueProgression = 0..page.steps.size,
                modifier = Modifier.width(150.dp),
            )
        }
    }
}

private const val ROTARY_STEP = 60f // px of crown rotation per step
private val PREVIEW_SIZE = 98.dp

// ---------------------------------------------------------------------------------- building blocks

/** A scrolling list of rows under a [title], scaled along the round screen's edge. */
@Composable
private fun SettingsList(title: Int, rows: TransformingLazyColumnScope.() -> Unit) {
    val state = rememberTransformingLazyColumnState()
    ScreenScaffold(scrollState = state) { contentPadding ->
        TransformingLazyColumn(state = state, contentPadding = contentPadding) {
            item {
                ListHeader(
                    modifier = rowModifier(ListHeaderDefaults.minimumTopListContentPadding),
                    transformation = rowTransformation(),
                ) { Text(stringResource(title)) }
            }
            rows()
        }
    }
}

/** A section's title inside a list. */
private fun TransformingLazyColumnScope.subHeader(title: Int) = item {
    ListSubHeader(modifier = rowModifier(), transformation = rowTransformation()) { Text(stringResource(title)) }
}

private fun TransformingLazyColumnScope.preview(settings: Settings) = item {
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        FacePreview(settings, Modifier.size(PREVIEW_SIZE))
    }
}

private fun TransformingLazyColumnScope.switch(
    label: Int,
    setting: KMutableProperty0<Boolean>,
    enabled: Boolean = true,
    secondary: (@Composable () -> String)? = null,
) = item {
    SwitchButton(
        checked = setting.get(),
        onCheckedChange = setting::set,
        enabled = enabled,
        modifier = rowModifier(),
        transformation = rowTransformation(),
        label = { Text(stringResource(label)) },
        secondaryLabel = secondary?.let { { Text(it()) } },
    )
}

/** One of the choices of a pick. */
private fun TransformingLazyColumnScope.radio(
    selected: Boolean,
    label: @Composable () -> String,
    secondary: (@Composable () -> String)? = null,
    onSelect: () -> Unit,
) = item {
    RadioButton(
        selected = selected,
        onSelect = onSelect,
        modifier = rowModifier(),
        transformation = rowTransformation(),
        label = { Text(label()) },
        secondaryLabel = secondary?.let { { Text(it()) } },
    )
}

/** A row that opens another screen and shows that setting's current value. */
private fun TransformingLazyColumnScope.link(label: Int, value: @Composable () -> String, onClick: () -> Unit) = item {
    Button(
        onClick = onClick,
        modifier = rowModifier(),
        transformation = rowTransformation(),
        colors = ButtonDefaults.filledTonalButtonColors(),
        label = { Text(stringResource(label)) },
        secondaryLabel = { Text(value(), maxLines = 2, overflow = TextOverflow.Ellipsis) },
    )
}

@Composable
private fun TransformingLazyColumnItemScope.rowModifier(
    minimumPadding: Dp = ButtonDefaults.minimumVerticalListContentPadding,
) = Modifier
    .fillMaxWidth()
    .transformedHeight(this, rememberTransformationSpec())
    .minimumVerticalContentPadding(minimumPadding)

@Composable
private fun TransformingLazyColumnItemScope.rowTransformation() = SurfaceTransformation(rememberTransformationSpec())
