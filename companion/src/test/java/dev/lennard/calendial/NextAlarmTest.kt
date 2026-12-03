package dev.lennard.calendial

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

class NextAlarmTest {

    private val zone = ZoneId.of("Europe/Berlin")

    private fun at(hour: Int, minute: Int = 0, days: Long = 0) =
        LocalDateTime.of(2026, 11, 11, hour, minute).plusDays(days).atZone(zone).toInstant()

    @Test
    fun tomorrowMorning_isShownAtItsMinute() {
        assertEquals(6 * 60 + 45, NextAlarm.minute(at(6, 45, days = 1), at(22), zone))
    }

    @Test
    fun shownOnlyWithin24h_andUntilItRings() {
        val alarm = at(7, days = 2)
        assertNull("more than 24h ahead", NextAlarm.minute(alarm, at(6, 59, days = 1), zone))
        assertEquals(7 * 60, NextAlarm.minute(alarm, at(7, days = 1), zone))
        assertEquals(7 * 60, NextAlarm.minute(alarm, at(6, 59, days = 2), zone))
        assertNull("rang", NextAlarm.minute(alarm, at(7, days = 2), zone))
    }

    @Test
    fun noAlarm() {
        assertNull(NextAlarm.minute(null, at(12), zone))
        assertEquals(emptyList<Any>(), NextAlarm.breakpoints(null, at(12)))
    }

    @Test
    fun breakpoints_appearAndGo_onlyAfterNow() {
        val alarm = at(7, days = 2)
        assertEquals(listOf(at(7, days = 1), alarm), NextAlarm.breakpoints(alarm, at(12)))
        assertEquals(listOf(alarm), NextAlarm.breakpoints(alarm, at(12, days = 1)))
    }
}
