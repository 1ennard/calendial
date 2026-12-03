package dev.lennard.calendial

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.os.CancellationSignal
import android.util.Log
import kotlinx.coroutines.flow.channelFlow
import kotlinx.coroutines.flow.firstOrNull
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume

/**
 * The watch's coarse location, for "Daylight". Asked for only while the settings are open: in the
 * background it would need "Allow all the time". The settings keep the place (see [Settings.place]),
 * and a kilometre or a few don't change sunrise by a minute.
 */
object Locator {
    const val PERMISSION = Manifest.permission.ACCESS_COARSE_LOCATION
    private const val TIMEOUT_MS = 20_000L
    private val PROVIDERS = listOf(LocationManager.FUSED_PROVIDER, LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER)

    fun hasPermission(context: Context) = context.checkSelfPermission(PERMISSION) == PackageManager.PERMISSION_GRANTED

    /**
     * A fresh location from whichever provider answers first within [TIMEOUT_MS] (the others are
     * cancelled), else the most recent known one, else null.
     */
    suspend fun current(context: Context): Place? {
        if (!hasPermission(context)) return null
        val manager = context.getSystemService(LocationManager::class.java)
        val providers = PROVIDERS.filter { manager.isProviderEnabled(it) }
        val fresh = withTimeoutOrNull(TIMEOUT_MS) {
            channelFlow { providers.forEach { launch { request(context, manager, it)?.let { send(it) } } } }.firstOrNull()
        }
        val location = fresh ?: providers.mapNotNull { lastKnown(manager, it) }.maxByOrNull { it.time }
        return location?.let { Place.coarse(it.latitude, it.longitude) }
    }

    private suspend fun request(context: Context, manager: LocationManager, provider: String): Location? =
        suspendCancellableCoroutine { continuation ->
            val cancel = CancellationSignal()
            continuation.invokeOnCancellation { cancel.cancel() }
            try {
                manager.getCurrentLocation(provider, cancel, context.mainExecutor) { continuation.resume(it) }
            } catch (e: SecurityException) {
                Log.w(Complications.TAG, "No location from $provider", e)
                continuation.resume(null)
            }
        }

    private fun lastKnown(manager: LocationManager, provider: String): Location? = try {
        manager.getLastKnownLocation(provider)
    } catch (e: SecurityException) {
        null
    }
}
