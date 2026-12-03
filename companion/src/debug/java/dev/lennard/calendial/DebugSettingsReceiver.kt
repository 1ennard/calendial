package dev.lennard.calendial

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * Debug builds only. Writes settings straight into the preferences and republishes:
 *   adb shell am broadcast -n dev.lennard.calendial/.DebugSettingsReceiver --es font_weight BOLD --es date_language de
 * Without extras it only republishes. Unlike a forced job run, a broadcast also wakes the app when the
 * system has frozen its (cached) process.
 *
 * `--el alarm_at <epoch ms>` sets the system's next alarm clock (as a clock app does; the Wear OS 7
 * emulator has none), `--el alarm_at 0` removes it.
 */
class DebugSettingsReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val extras = intent.extras
        if (extras != null) {
            val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE).edit()
            for (key in extras.keySet()) {
                when (val value = extras.get(key)) {
                    is Boolean -> prefs.putBoolean(key, value)
                    is String -> prefs.putString(key, value)
                }
            }
            prefs.commit()
            if (extras.containsKey("alarm_at")) setAlarm(context, extras.getLong("alarm_at"))
        }
        Complications.requestUpdateAll(context)
    }

    private fun setAlarm(context: Context, at: Long) {
        val alarms = context.getSystemService(AlarmManager::class.java)
        val operation = PendingIntent.getBroadcast(
            context, 0, Intent(context, DebugSettingsReceiver::class.java), PendingIntent.FLAG_IMMUTABLE)
        if (at > 0) alarms.setAlarmClock(AlarmManager.AlarmClockInfo(at, operation), operation)
        else alarms.cancel(operation)
    }
}
