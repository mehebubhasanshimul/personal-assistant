package com.mehebub.personalassistant

import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import android.view.Gravity
import android.view.MotionEvent
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.Toast

/**
 * Visible floating bubble during consent-based screen sharing.
 * Shown ONLY after user grants SYSTEM_ALERT_WINDOW + MediaProjection consent.
 * Tap bubble = capture screenshot now + open app for AI analysis.
 * Long-press / ✕ button = stop overlay + screen capture. Never covert.
 */
class OverlayService : Service() {
    private var wm: WindowManager? = null
    private var view: LinearLayout? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) { stopSelf(); return START_NOT_STICKY }
        if (view != null) return START_STICKY
        if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "Overlay permission দাও আগে (Settings)", Toast.LENGTH_LONG).show()
            stopSelf(); return START_NOT_STICKY
        }
        wm = getSystemService(WindowManager::class.java)
        val bubble = Button(this).apply {
            text = "🧠 AI"
            textSize = 15f
            setOnClickListener {
                ScreenCaptureService.captureNow()
                val open = Intent(this@OverlayService, MainActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                startActivity(open)
                Toast.makeText(this@OverlayService,
                    "Screenshot নিলাম — অ্যাপে Analyze চাপো, AI বাংলায় বলে দেবে",
                    Toast.LENGTH_LONG).show()
            }
            setOnLongClickListener { stopAll(); true }
        }
        val close = Button(this).apply {
            text = "✕"
            setOnClickListener { stopAll() }
        }
        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            addView(bubble); addView(close)
        }
        view = layout
        @Suppress("DEPRECATION")
        val type = if (Build.VERSION.SDK_INT >= 26)
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        else WindowManager.LayoutParams.TYPE_PHONE
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply { gravity = Gravity.TOP or Gravity.END; x = 16; y = 220 }
        // drag to move
        var dx = 0f; var dy = 0f; var px = 0; var py = 0
        layout.setOnTouchListener { _, e ->
            when (e.action) {
                MotionEvent.ACTION_DOWN -> { dx = e.rawX; dy = e.rawY; px = params.x; py = params.y; false }
                MotionEvent.ACTION_MOVE -> {
                    params.x = px - (e.rawX - dx).toInt()
                    params.y = py + (e.rawY - dy).toInt()
                    try { wm?.updateViewLayout(layout, params) } catch (_: Exception) {}
                    true
                }
                else -> false
            }
        }
        try { wm?.addView(layout, params) } catch (e: Exception) { stopSelf() }
        running = true
        return START_STICKY
    }

    private fun stopAll() {
        ScreenCaptureService.stopSession(this)
        stopSelf()
    }

    override fun onDestroy() {
        running = false
        view?.let { try { wm?.removeView(it) } catch (_: Exception) {} }
        view = null
        super.onDestroy()
    }

    companion object {
        const val ACTION_STOP = "com.mehebub.personalassistant.STOP_OVERLAY"
        @JvmField @Volatile var running = false
        @JvmStatic fun start(ctx: Context) { ctx.startService(Intent(ctx, OverlayService::class.java)) }
        @JvmStatic fun stop(ctx: Context) { ctx.stopService(Intent(ctx, OverlayService::class.java)) }
    }
}
