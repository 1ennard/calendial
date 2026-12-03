package dev.lennard.calendial

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Duration
import java.time.Instant
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId

class EventScheduleTest {

    private val zone = ZoneId.of("Europe/Berlin")

    /** Local time on Wed 11 Nov 2026 (+ [days]). */
    private fun at(hour: Int, minute: Int = 0, days: Long = 0): Instant =
        LocalDateTime.of(2026, 11, 11, hour, minute).plusDays(days).atZone(zone).toInstant()

    private fun event(title: String, begin: Instant, end: Instant) = CalendarEvent(title, begin, end)

    private fun slot(
        events: List<CalendarEvent>,
        slot: Int,
        time: Instant,
        hideLong: Boolean = false,
        options: LabelOptions = LabelOptions(),
    ) = EventSchedule.slot(events, slot, time, zone, hideLong, options)

    private fun titles(events: List<CalendarEvent>, time: Instant, hideLong: Boolean = false) =
        (0 until EventSchedule.SLOT_COUNT).mapNotNull { slot(events, it, time, hideLong)?.event?.title }

    private fun time(h: Int, m: Int = 0) = LocalTime.of(h, m)

    // ---- labels -------------------------------------------------------------------------------

    @Test
    fun noEvents_allSlotsEmpty() {
        (0 until EventSchedule.SLOT_COUNT).forEach { assertNull(slot(emptyList(), it, at(12))) }
    }

    @Test
    fun laterEvent_showsItsTimeRange() {
        val s = slot(listOf(event("Lunch", at(13, 15), at(14, 15))), 0, at(10))!!
        assertEquals(Label.Time(time(13, 15), time(14, 15)), s.label)
        assertEquals(13 * 60 + 15, s.startMinute)
        assertEquals(60, s.durationMinutes)
    }

    @Test
    fun tomorrowsEvent_timeRangeWithPlusOne() {
        val s = slot(listOf(event("Wohnung", at(13, 15, days = 1), at(14, 15, days = 1))), 0, at(21, 45))!!
        assertEquals(Label.Time(time(13, 15), time(14, 15), nextDay = true), s.label)
    }

    @Test
    fun plusOneGoesAtMidnight() {
        val events = listOf(event("Early", at(6, days = 1), at(7, days = 1)))
        assertEquals(Label.Time(time(6), time(7), nextDay = true), slot(events, 0, at(23, 59))!!.label)
        assertEquals(Label.Time(time(6), time(7)), slot(events, 0, at(0, days = 1))!!.label)
        assertTrue(at(0, days = 1) in EventSchedule.breakpoints(events, at(20), zone))
    }

    @Test
    fun tomorrowWithinTheHour_justCountsDown() {
        val events = listOf(event("Night", at(0, 10, days = 1), at(1, days = 1)))
        assertEquals(Label.StartsIn(40, time(0, 10)), slot(events, 0, at(23, 30))!!.label)
    }

    @Test
    fun withinTheHour_countsDownInMinutes() {
        val events = listOf(event("Dentist", at(10), at(11)))
        assertEquals(Label.Time(time(10), time(11)), slot(events, 0, at(8, 59))!!.label)
        assertEquals(Label.StartsIn(60, time(10)), slot(events, 0, at(9))!!.label)
        assertEquals(Label.StartsIn(59, time(10)), slot(events, 0, at(9, 1))!!.label)
        assertEquals(Label.StartsIn(1, time(10)), slot(events, 0, at(9, 59).plusSeconds(30))!!.label)
        assertEquals(Label.Now, slot(events, 0, at(10))!!.label)
    }

    @Test
    fun runningEvent_isNow() {
        val s = slot(listOf(event("Call", at(9), at(10))), 0, at(9, 30))!!
        assertEquals(Label.Now, s.label)
    }

    @Test
    fun runningEvent_noPlusOneForTomorrowsNext() {
        val events = listOf(event("Evening", at(22), at(23, 30)), event("Early", at(6, days = 1), at(7, days = 1)))
        val s = slot(events, 0, at(22, 30))!!
        assertEquals("Evening" to Label.Now, s.event.title to s.label)
    }

    @Test
    fun countdown_takesFocusFromTheRunningOne_overlappingOrNot() {
        val overlapping = listOf(event("Breakfast", at(7), at(10)), event("Standup", at(9), at(10)))
        val s = slot(overlapping, 0, at(8, 46))!!
        assertEquals("Standup", s.event.title)
        assertEquals(Label.StartsIn(14, time(9)), s.label)
        assertEquals(listOf("Standup", "Breakfast"), titles(overlapping, at(8, 46)))
        // Starts after the running one ends, but within the hour -> same.
        val after = listOf(event("A", at(9), at(9, 30)), event("B", at(10), at(11)))
        assertEquals("B", slot(after, 0, at(9, 20))!!.event.title)
        assertEquals(Label.StartsIn(40, time(10)), slot(after, 0, at(9, 20))!!.label)
    }

    @Test
    fun nextEventMoreThanAnHourAway_focusStaysOnTheRunningOne() {
        val events = listOf(event("Workshop", at(9), at(13)), event("Lunch", at(12), at(13)))
        assertEquals("Workshop", slot(events, 0, at(10, 30))!!.event.title)
        assertEquals(Label.Now, slot(events, 0, at(10, 59))!!.label)
        val handover = slot(events, 0, at(11))!!
        assertEquals("Lunch", handover.event.title)
        assertEquals(Label.StartsIn(60, time(12)), handover.label)
    }

    @Test
    fun backToBack_focusMovesToTheNextOneWhenTheFirstStarts() {
        val events = listOf(event("A", at(10), at(10, 30)), event("B", at(10, 30), at(11)))
        val before = slot(events, 0, at(9, 59))!!
        assertEquals("A" to Label.StartsIn(1, time(10)), before.event.title to before.label)
        val during = slot(events, 0, at(10))!!
        assertEquals("B" to Label.StartsIn(30, time(10, 30)), during.event.title to during.label)
        assertEquals(listOf("B", "A"), titles(events, at(10)))
        val second = slot(events, 0, at(10, 30))!!
        assertEquals("B" to Label.Now, second.event.title to second.label)
    }

    @Test
    fun countdownWhileTwoRun() {
        val events = listOf(event("A", at(9), at(12)), event("B", at(9, 30), at(12)), event("C", at(10, 30), at(11)))
        val s = slot(events, 0, at(10))!!
        assertEquals("C" to Label.StartsIn(30, time(10, 30)), s.event.title to s.label)
    }

    @Test
    fun grayRunningSlot_isPlainNow() {
        val events = listOf(event("A", at(9), at(11)), event("B", at(10), at(11)))
        val gray = slot(events, 1, at(9, 30))!!
        assertEquals("A" to Label.Now, gray.event.title to gray.label)
    }

    @Test
    fun noneRunning_nextEventIsHighlighted() {
        val events = listOf(event("Later", at(15), at(16)), event("Soon", at(11), at(12)))
        assertEquals(listOf("Soon", "Later"), titles(events, at(10)))
    }

    @Test
    fun secondEventStarts_keepsFocus_firstStaysGrayUntilItEnds() {
        val events = listOf(event("Breakfast", at(7), at(10)), event("Standup", at(9), at(9, 30)))
        assertEquals("Breakfast", slot(events, 0, at(7, 59))!!.event.title) // Standup > 1h away
        assertEquals(listOf("Standup", "Breakfast"), titles(events, at(8, 59)))

        val during = slot(events, 0, at(9, 15))!!
        assertEquals("Standup", during.event.title)
        assertEquals(Label.Now, during.label)

        // Standup ends -> Breakfast is focused again.
        assertEquals("Breakfast", slot(events, 0, at(9, 30))!!.event.title)
    }

    @Test
    fun threeRunning_mostRecentlyStartedIsFocused() {
        val events = listOf(
            event("A", at(8), at(12)),
            event("B", at(9), at(11)),
            event("C", at(9, 50), at(10, 30)),
            event("Later", at(14), at(15)),
        )
        val s = slot(events, 0, at(10))!!
        assertEquals("C" to Label.Now, s.event.title to s.label)
        assertEquals(listOf("C", "A", "B", "Later"), titles(events, at(10)))
    }

    @Test
    fun sameStart_shorterEventIsHighlighted() {
        val events = listOf(event("Long", at(9), at(11)), event("Short", at(9), at(9, 30)))
        assertEquals("Short", slot(events, 0, at(9, 10))!!.event.title)
        assertEquals("Short", slot(events, 0, at(8))!!.event.title)
    }

    @Test
    fun endedAndFarFutureEventsAreNotShown() {
        val events = listOf(
            event("Ended", at(7), at(8)),
            event("Valid", at(12), at(13)),
            event("TooFar", at(11, days = 1), at(12, days = 1)), // 25h ahead
        )
        assertEquals(listOf("Valid"), titles(events, at(10)))
    }

    @Test
    fun onlySixSlots() {
        val events = (0 until 8).map { event("E$it", at(11 + it), at(11 + it, 30)) }
        assertEquals(listOf("E0", "E1", "E2", "E3", "E4", "E5"), titles(events, at(10)))
    }

    // ---- arc geometry -------------------------------------------------------------------------

    @Test
    fun eventCrossingMidnight_startsLateAndExceeds1440() {
        val s = slot(listOf(event("Party", at(23, 30), at(0, 30, days = 1))), 0, at(20))!!
        assertEquals(23 * 60 + 30, s.startMinute)
        assertTrue(s.startMinute + s.durationMinutes > 1440)
        assertEquals("starts today: no +1", Label.Time(time(23, 30), time(0, 30)), s.label)
    }

    @Test
    fun ongoingEventFromYesterday_keepsRealStart() {
        val s = slot(listOf(event("Night", at(23, days = -1), at(1))), 0, at(0, 30))!!
        assertEquals(23 * 60, s.startMinute)
        assertEquals(120, s.durationMinutes)
    }

    @Test
    fun multiDayEvent_isClampedBelowAFullCircle() {
        val s = slot(listOf(event("Trip", at(8, days = -2), at(18, days = 2))), 0, at(12))!!
        assertEquals(24 * 60 - 1, s.durationMinutes)
    }

    @Test
    fun upcomingUntilItStarts() {
        val events = listOf(event("Lunch", at(13), at(14)))
        assertEquals(true, slot(events, 0, at(10))!!.upcoming)
        assertEquals(true, slot(events, 0, at(12, 59))!!.upcoming)
        assertEquals(false, slot(events, 0, at(13))!!.upcoming)
    }

    @Test
    fun eventRunningPastTheWindow_keepsItsStartAndLength() {
        // 23h ahead, 2h long: the face ends its arc at the hour hand.
        val s = slot(listOf(event("Night", at(9, days = 1), at(11, days = 1))), 0, at(10))!!
        assertEquals(9 * 60, s.startMinute)
        assertEquals(120, s.durationMinutes)
        assertEquals(true, s.upcoming)
    }

    @Test
    fun upcomingMultiDayEvent_keepsItsRealStart() {
        val s = slot(listOf(event("Trip", at(12), at(18, days = 2))), 0, at(10))!!
        assertEquals(12 * 60, s.startMinute)
        assertEquals(24 * 60 - 1, s.durationMinutes)
    }

    @Test
    fun zeroLengthEvent_hasAOneMinuteArcUntilItStarts() {
        val events = listOf(event("Reminder", at(12), at(12)))
        assertEquals(1, slot(events, 0, at(11))!!.durationMinutes)
        assertNull(slot(events, 0, at(12)))
    }

    // ---- hide long events --------------------------------------------------------------------

    @Test
    fun hiddenLongEvent_leavesAllSlotsEmpty() {
        val events = listOf(event("Trip", at(8, days = -1), at(18, days = 2)))
        (0 until EventSchedule.SLOT_COUNT).forEach { assertNull(slot(events, it, at(12), hideLong = true)) }
        assertEquals("Trip", slot(events, 0, at(12))!!.event.title)
    }

    @Test
    fun hideLongEvents_exactly24hIsHidden_shorterIsNot() {
        assertNull(slot(listOf(event("Day", at(9), at(9, days = 1))), 0, at(8), hideLong = true))
        assertEquals("Almost", slot(listOf(event("Almost", at(9), at(8, 59, days = 1))), 0, at(8), hideLong = true)!!.event.title)
    }

    @Test
    fun hiddenLongEvents_takeNoSlotOrHighlight() {
        val events = listOf(
            event("Vacation", at(8, days = -1), at(18, days = 3)),
            event("Meeting", at(10), at(11)),
            event("Later", at(14), at(15)),
        )
        assertEquals(listOf("Meeting", "Later"), titles(events, at(8), hideLong = true))
        assertEquals(listOf("Vacation", "Meeting", "Later"), titles(events, at(8)))

        assertEquals("Meeting", slot(events, 0, at(10, 30), hideLong = true)!!.event.title)
        assertEquals(listOf("Meeting", "Vacation", "Later"), titles(events, at(10, 30)))
    }

    // ---- timeline breakpoints -----------------------------------------------------------------

    @Test
    fun breakpointsCoverStartsEndsWindowEntryAndCountdownMinutes() {
        val now = at(8)
        val events = listOf(
            event("Soon", at(11), at(12)),
            event("Later", at(10, 30, days = 1), at(11, days = 1)), // in the window from 10:31
        )
        val points = EventSchedule.breakpoints(events, now, zone)
        assertTrue(at(11) in points)
        assertTrue(at(12) in points)
        assertTrue(at(10, 31) in points)
        assertNull(slot(events.drop(1), 0, at(10, 30)))
        assertEquals("Later", slot(events.drop(1), 0, at(10, 31))!!.event.title)
        (0..59).forEach { assertTrue("minute $it before start", at(10, it) in points) }
        assertTrue(points.all { it > now && it < now + EventSchedule.WINDOW })
        assertEquals(points.sorted(), points)
    }

    @Test
    fun everyBreakpointMinuteChangesTheCountdown() {
        val events = listOf(event("Dentist", at(10), at(11)))
        val labels = EventSchedule.breakpoints(events, at(8), zone)
            .filter { it < at(10) }
            .map { slot(events, 0, it)!!.label }
        assertEquals((60 downTo 1).map { Label.StartsIn(it, time(10)) }, labels)
    }

    // ---- "Event countdown", "Exact time of ongoing event" ----------------------------------------

    private fun countdown(minutes: Long, exactOngoing: Boolean = false) =
        LabelOptions(Duration.ofMinutes(minutes), exactOngoing)

    @Test
    fun shorterCountdown_startsLaterAndTakesTheFocusLater() {
        val events = listOf(event("Workshop", at(9), at(13)), event("Lunch", at(12), at(13)))
        val options = countdown(15)
        assertEquals("Workshop" to Label.Now, slot(events, 0, at(11, 44), options = options)!!.let { it.event.title to it.label })
        assertEquals("Lunch" to Label.StartsIn(15, time(12)), slot(events, 0, at(11, 45), options = options)!!.let { it.event.title to it.label })
        val alone = listOf(event("Dentist", at(10), at(11)))
        assertEquals(Label.Time(time(10), time(11)), slot(alone, 0, at(9, 44), options = options)!!.label)
        val labels = EventSchedule.breakpoints(alone, at(8), zone, options.countdown)
            .filter { it < at(10) }
            .map { slot(alone, 0, it, options = options)!!.label }
        assertEquals((15 downTo 1).map { Label.StartsIn(it, time(10)) }, labels)
    }

    @Test
    fun countdownOff_timeRangeUntilTheStart_focusStaysOnTheRunningOne() {
        val off = countdown(0)
        val alone = listOf(event("Dentist", at(10), at(11)))
        assertEquals(Label.Time(time(10), time(11)), slot(alone, 0, at(9, 59).plusSeconds(30), options = off)!!.label)
        assertEquals(Label.Now, slot(alone, 0, at(10), options = off)!!.label)
        assertTrue(EventSchedule.breakpoints(alone, at(8), zone, off.countdown).none { it > at(8) && it < at(10) })

        val events = listOf(event("Workshop", at(9), at(13)), event("Lunch", at(12), at(13)))
        assertEquals(listOf("Workshop", "Lunch"), (0..1).map { slot(events, it, at(11, 59), options = off)!!.event.title })
        val lunch = slot(events, 1, at(11, 59), options = off)!!
        assertEquals(Label.Time(time(12), time(13)), lunch.label)
        assertEquals("Lunch", slot(events, 0, at(12), options = off)!!.event.title) // started most recently
    }

    @Test
    fun exactOngoingTime_runningEventShowsItsTimeRange() {
        val events = listOf(event("Night shift", at(22), at(6, days = 1)), event("Later", at(8, days = 1), at(9, days = 1)))
        val options = countdown(60, exactOngoing = true)
        assertEquals(Label.Time(time(22), time(6)), slot(events, 0, at(23), options = options)!!.label)
        // After midnight too: no "+1" for a running event.
        assertEquals(Label.Time(time(22), time(6)), slot(events, 0, at(1, days = 1), options = options)!!.label)
        assertEquals(Label.StartsIn(60, time(8)), slot(events, 0, at(7, days = 1), options = options)!!.label)
    }
}
