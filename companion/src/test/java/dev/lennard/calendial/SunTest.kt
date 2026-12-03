package dev.lennard.calendial

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.ZoneId
import kotlin.math.abs

class SunTest {

    private val berlin = Place(52.52, 13.40)
    private val berlinZone = ZoneId.of("Europe/Berlin")

    private fun minute(h: Int, m: Int) = h * 60 + m

    /** Within 3 minutes of the published time (timeanddate.com). */
    private fun assertNear(want: Int, got: Int, what: String) =
        assertTrue("$what: want ${want / 60}:${want % 60}, got ${got / 60}:${got % 60}", abs(want - got) <= 3)

    @Test
    fun berlin_summerSolstice() {
        val d = Sun.daylight(LocalDate.of(2026, 6, 21), berlin, berlinZone) // CEST
        assertNear(minute(4, 43), d.sunrise, "sunrise")
        assertNear(minute(21, 33), d.sunset, "sunset")
    }

    @Test
    fun berlin_winterSolstice() {
        val d = Sun.daylight(LocalDate.of(2026, 12, 21), berlin, berlinZone)
        assertNear(minute(8, 15), d.sunrise, "sunrise")
        assertNear(minute(15, 54), d.sunset, "sunset")
    }

    @Test
    fun sydney_southernSummer() {
        val d = Sun.daylight(LocalDate.of(2026, 12, 21), Place(-33.87, 151.21), ZoneId.of("Australia/Sydney"))
        assertNear(minute(5, 41), d.sunrise, "sunrise")
        assertNear(minute(20, 5), d.sunset, "sunset")
    }

    @Test
    fun tromso_polarNightAndMidnightSun() {
        val tromso = Place(69.65, 18.96)
        val zone = ZoneId.of("Europe/Oslo")
        assertEquals(Daylight.NONE, Sun.daylight(LocalDate.of(2026, 12, 21), tromso, zone))
        assertEquals(Daylight(0, Daylight.FULL_DAY), Sun.daylight(LocalDate.of(2026, 6, 21), tromso, zone))
    }

    @Test
    fun place_storedCoarse_andParsedBack() {
        assertEquals("52.52,13.40", Place(52.5200066, 13.404954).toString())
        assertEquals(Place(52.52, 13.4), Place.coarse(52.5200066, 13.404954))
        assertEquals(Place(52.52, 13.4), Place.parse("52.52,13.40"))
        assertEquals(Place(-33.87, 151.21), Place.parse(" -33.87 , 151.21 "))
        assertNull(Place.parse(""))
        assertNull(Place.parse(null))
        assertNull(Place.parse("91,0"))
        assertNull(Place.parse("52.5"))
    }
}
