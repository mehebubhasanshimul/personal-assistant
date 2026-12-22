package com.mehebub.personalassistant

import android.app.*
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.*
import java.net.HttpURLConnection
import java.net.URL

/**
 * Consent-based background service (Android 11-14).
 * Started ONLY by user toggle in the app. Persistent visible notification
 * with Stop action. Pings backend every 10 min + checks for updates.
 * No covert work, no data collection.
 */
class BackgroundService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var job: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL, "Personal Assistant Background",
                NotificationManager.IMPORTANCE_LOW).apply {
                description = "সার্ভার জাগা রাখা ও আপডেট চেক (দৃশ্যমান, Stop করা যায়)"
            })
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) { stopSelf(); return START_NOT_STICKY }
        running = true
        val notif = buildNotification("ব্যাকগ্রাউন্ডে চলছে • প্রতি ১০ মিনিটে ping")
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(NOTIF_ID, notif)
        }
        job?.cancel()
        job = scope.launch {
            while (isActive) {
                val ok = pingBackend()
                val update = checkUpdate()
                val text = when {
                    update -> "নতুন আপডেট আছে! অ্যাপ খুলে Download করো"
                    ok -> "সার্ভার জাগা আছে • শেষ ping ${timeNow()}"
                    else -> "সার্ভার জাগতেছে… আবার চেষ্টা হবে"
                }
                getSystemService(NotificationManager::class.java)
                    .notify(NOTIF_ID, buildNotification(text))
                delay(10 * 60 * 1000L) // 10 minutes
            }
        }
        return START_STICKY // system kills -> restart with notification again
    }

    override fun onDestroy() {
        running = false
        job?.cancel(); scope.cancel()
        super.onDestroy()
    }

    private fun buildNotification(text: String): Notification {
        val open = PendingIntent.getActivity(this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1,
            Intent(this, BackgroundService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("Personal Assistant চলছে")
            .setContentText(text)
            .setOngoing(true).setOnlyAlertOnce(true)
            .setContentIntent(open)
            .addAction(android.R.drawable.ic_menu_close_clear_cancel, "⏹ Stop", stop)
            .build()
    }

    private fun backend(): String = getString(R.string.backend_url).trimEnd('/')

    private fun pingBackend(): Boolean = try {
        val c = URL(backend() + "/ping").openConnection() as HttpURLConnection
        c.connectTimeout = 15000; c.readTimeout = 60000
        c.responseCode == 200
    } catch (e: Exception) { false }

    private fun checkUpdate(): Boolean = try {
        val c = URL(backend() + "/api/version").openConnection() as HttpURLConnection
        c.connectTimeout = 10000; c.readTimeout = 20000
        if (c.responseCode != 200) false else {
            val body = c.inputStream.bufferedReader().readText()
            val m = Regex("\"version\"\\s*:\\s*\"([^\"]+)\"").find(body)
            val remote = m?.groupValues?.get(1) ?: ""
            remote.isNotEmpty() && remote != BuildConfig.VERSION_NAME &&
                compareVersions(remote, BuildConfig.VERSION_NAME) > 0
        }
    } catch (e: Exception) { false }

    private fun compareVersions(a: String, b: String): Int {
        val pa = a.split(".").map { it.toIntOrNull() ?: 0 }
        val pb = b.split(".").map { it.toIntOrNull() ?: 0 }
        for (i in 0 until maxOf(pa.size, pb.size)) {
            val d = (pa.getOrElse(i) { 0 }) - (pb.getOrElse(i) { 0 })
            if (d != 0) return d
        }
        return 0
    }

    private fun timeNow(): String =
        java.text.SimpleDateFormat("hh:mm a", java.util.Locale.getDefault())
            .format(java.util.Date())

    companion object {
        const val CHANNEL = "pa_background"
        const val NOTIF_ID = 3201
        const val ACTION_STOP = "com.mehebub.personalassistant.STOP_BG"
        @JvmField @Volatile var running = false
        @JvmStatic fun start(ctx: Context) {
            val i = Intent(ctx, BackgroundService::class.java)
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i) else ctx.startService(i)
        }
        @JvmStatic fun stop(ctx: Context) { ctx.stopService(Intent(ctx, BackgroundService::class.java)) }
    }
}
