package dev.lennard.calendial

import android.Manifest
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.database.Cursor
import android.net.Uri
import android.provider.CalendarContract
import android.util.Log
import java.time.Instant

data class CalendarEvent(
    val title: String,
    val begin: Instant,
    val end: Instant,
)

object CalendarRepository {
    /** Events synced from the phone by Wear OS (used when the platform provider has nothing). */
    val WEARABLE_CALENDAR_URI: Uri = Uri.parse("content://com.google.android.wearable.provider.calendar")
    private val WEARABLE_INSTANCES_URI: Uri =
        WEARABLE_CALENDAR_URI.buildUpon().appendPath("instances").appendPath("when").build()

    fun hasPermission(context: Context): Boolean =
        context.checkSelfPermission(Manifest.permission.READ_CALENDAR) ==
            PackageManager.PERMISSION_GRANTED

    /** Non all-day, non-declined events overlapping [from, to), sorted by start time. */
    fun query(context: Context, from: Instant, to: Instant): List<CalendarEvent> {
        if (!hasPermission(context)) return emptyList()
        val events = queryInstances(context, CalendarContract.Instances.CONTENT_URI, from, to)
            .ifEmpty { queryInstances(context, WEARABLE_INSTANCES_URI, from, to) }
        return events
            .filter { it.end > from && it.begin < to }
            .distinctBy { Triple(it.title, it.begin, it.end) }
            .sortedWith(compareBy({ it.begin }, { it.end }))
    }

    private fun queryInstances(
        context: Context,
        baseUri: Uri,
        from: Instant,
        to: Instant,
    ): List<CalendarEvent> {
        val uri = baseUri.buildUpon().also {
            ContentUris.appendId(it, from.toEpochMilli())
            ContentUris.appendId(it, to.toEpochMilli())
        }.build()
        return try {
            context.contentResolver.query(uri, null, null, null, null)?.use(::readCursor)
                ?: emptyList()
        } catch (e: Exception) {
            // The wearable provider may be missing on some devices.
            Log.w(Complications.TAG, "Query failed for $baseUri", e)
            emptyList()
        }
    }

    private fun readCursor(c: Cursor): List<CalendarEvent> {
        val title = c.getColumnIndex(CalendarContract.Instances.TITLE)
        val begin = c.getColumnIndex(CalendarContract.Instances.BEGIN)
        val end = c.getColumnIndex(CalendarContract.Instances.END)
        val allDay = c.getColumnIndex(CalendarContract.Instances.ALL_DAY)
        val visible = c.getColumnIndex(CalendarContract.Instances.VISIBLE)
        val status = c.getColumnIndex(CalendarContract.Instances.SELF_ATTENDEE_STATUS)
        if (begin < 0 || end < 0) return emptyList()

        val result = mutableListOf<CalendarEvent>()
        while (c.moveToNext()) {
            if (allDay >= 0 && c.getInt(allDay) != 0) continue
            if (visible >= 0 && c.getInt(visible) == 0) continue
            if (status >= 0 &&
                c.getInt(status) == CalendarContract.Attendees.ATTENDEE_STATUS_DECLINED
            ) continue
            val b = c.getLong(begin)
            val e = c.getLong(end)
            if (e < b) continue
            result += CalendarEvent(
                title = if (title >= 0) c.getString(title).orEmpty().trim() else "",
                begin = Instant.ofEpochMilli(b),
                end = Instant.ofEpochMilli(e),
            )
        }
        return result
    }
}
