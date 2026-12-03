package dev.lennard.calendial

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.provider.CalendarContract

/** Refreshes the complications whenever the calendar database changes (e.g. phone sync). */
class CalendarChangeJob : JobService() {

    override fun onStartJob(params: JobParameters): Boolean {
        Complications.requestUpdateAll(this)
        // Content-trigger jobs fire once; register again for the next change.
        schedule(this)
        return false
    }

    override fun onStopJob(params: JobParameters): Boolean = false

    companion object {
        private const val JOB_ID = 2424

        fun ensureScheduled(context: Context) {
            val scheduler = context.getSystemService(JobScheduler::class.java)
            if (scheduler.getPendingJob(JOB_ID) == null) schedule(context)
        }

        private fun schedule(context: Context) {
            val flags = JobInfo.TriggerContentUri.FLAG_NOTIFY_FOR_DESCENDANTS
            val job = JobInfo.Builder(JOB_ID, ComponentName(context, CalendarChangeJob::class.java))
                .addTriggerContentUri(JobInfo.TriggerContentUri(CalendarContract.CONTENT_URI, flags))
                // Root URI: the phone sync doesn't notify on the instances path itself.
                .addTriggerContentUri(
                    JobInfo.TriggerContentUri(CalendarRepository.WEARABLE_CALENDAR_URI, flags),
                )
                .setTriggerContentUpdateDelay(2_000)
                .setTriggerContentMaxDelay(15_000)
                .build()
            context.getSystemService(JobScheduler::class.java).schedule(job)
        }
    }
}
