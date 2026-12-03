package dev.lennard.calendial

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * Arc positions depend on local time, so refresh on time zone / clock changes; and when the next
 * alarm changes (set, snoozed, rung), for its dot.
 */
class TimeChangeReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        Complications.requestUpdateAll(context)
    }
}
