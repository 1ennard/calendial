package dev.lennard.calendial

import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.util.Locale
import kotlin.math.PI
import kotlin.math.acos
import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.round
import kotlin.math.sin

/** A place on earth in degrees (north and east positive), kept coarse: two decimals, about a kilometre. */
data class Place(val latitude: Double, val longitude: Double) {
    /** As stored in the preferences: "52.52,13.40". */
    override fun toString() = String.format(Locale.ROOT, "%.2f,%.2f", latitude, longitude)

    companion object {
        /** Rounded to two decimals right away: the app never keeps the precise location. */
        fun coarse(latitude: Double, longitude: Double) = Place(round(latitude * 100) / 100, round(longitude * 100) / 100)

        fun parse(text: String?): Place? {
            val (lat, lon) = text?.split(",")?.mapNotNull { it.trim().toDoubleOrNull() }?.takeIf { it.size == 2 } ?: return null
            return Place(lat, lon).takeIf { lat in -90.0..90.0 && lon in -180.0..180.0 }
        }
    }
}

/**
 * The daylight of one local day on the ring: from [sunrise] (local minute of day) for [minutes].
 * [minutes] is 0 when the sun doesn't rise (polar night) and [FULL_DAY] when it doesn't set.
 */
data class Daylight(val sunrise: Int, val minutes: Int) {
    val sunset get() = (sunrise + minutes) % FULL_DAY

    companion object {
        const val FULL_DAY = 24 * 60
        val NONE = Daylight(0, 0)
    }
}

/**
 * Sunrise and sunset by the sunrise equation (NOAA's simplified solar position, good to about a
 * minute away from the poles). Pure Kotlin, unit tested.
 */
object Sun {
    private const val J2000 = 2451545.0 // Julian day of 2000-01-01 12:00 UTC
    private const val UNIX_EPOCH = 2440587.5 // Julian day of 1970-01-01 00:00 UTC
    private const val EPOCH_DAY_J2000 = 10957L // 2000-01-01 as an epoch day
    private const val TILT = 23.4397 // obliquity of the ecliptic
    private const val HORIZON = -0.833 // the sun's centre at sunrise: refraction and the sun's radius

    fun daylight(day: LocalDate, place: Place, zone: ZoneId): Daylight {
        // Solar noon of that day at the place's longitude (as a Julian day).
        val n = day.toEpochDay() - EPOCH_DAY_J2000 - place.longitude / 360
        val m = deg(357.5291 + 0.98560028 * n)
        val center = 1.9148 * sinD(m) + 0.0200 * sinD(2 * m) + 0.0003 * sinD(3 * m)
        val lambda = deg(m + center + 180 + 102.9372)
        val noon = J2000 + n + 0.0053 * sinD(m) - 0.0069 * sinD(2 * lambda)
        val declination = asinD(sinD(lambda) * sinD(TILT))

        val cosHour = (sinD(HORIZON) - sinD(place.latitude) * sinD(declination)) /
            (cosD(place.latitude) * cosD(declination))
        if (cosHour >= 1) return Daylight.NONE
        if (cosHour <= -1) return Daylight(0, Daylight.FULL_DAY)
        val hour = acosD(cosHour) / 360 // half the day, in days

        val sunrise = instant(noon - hour)
        val sunset = instant(noon + hour)
        val local = sunrise.atZone(zone).toLocalTime()
        return Daylight(local.toSecondOfDay() / 60, Duration.between(sunrise, sunset).toMinutes().toInt())
    }

    private fun instant(julian: Double) = Instant.ofEpochMilli(((julian - UNIX_EPOCH) * 86_400_000).toLong())

    private fun deg(x: Double) = ((x % 360) + 360) % 360
    private fun sinD(x: Double) = sin(x * PI / 180)
    private fun cosD(x: Double) = cos(x * PI / 180)
    private fun asinD(x: Double) = asin(x) * 180 / PI
    private fun acosD(x: Double) = acos(x) * 180 / PI
}
