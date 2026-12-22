package com.mehebub.personalassistant

import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.Settings
import android.speech.tts.TextToSpeech
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import kotlin.concurrent.thread

/**
 * v3.2.5 visible floating AI bubble over other apps.
 * Shown ONLY after user grants SYSTEM_ALERT_WINDOW. Screen capture works
 * only inside a user-approved MediaProjection session (visible notification
 * + Stop). Tap bubble -> menu (Analyze Screen / Voice Guide / Qutex Analyze /
 * Stop). Capture hides overlay first, sends frame to Render backend vision,
 * shows Bengali text panel over current app + TTS voice. Never covert,
 * no auto trade/login, Qutex answer includes risk warning from backend.
 */
class OverlayService : Service(), TextToSpeech.OnInitListener {
    private var wm: WindowManager? = null
    private var root: LinearLayout? = null
    private var menu: LinearLayout? = null
    private var panel: LinearLayout? = null
    private var panelText: TextView? = null
    private var params: WindowManager.LayoutParams? = null
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var lastReply = ""
    private var lastMode = "guide"
    private val handler = Handler(Looper.getMainLooper())

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) {
            val bn = Locale("bn", "BD")
            val r = tts?.setLanguage(bn)
            if (r == TextToSpeech.LANG_MISSING_DATA || r == TextToSpeech.LANG_NOT_SUPPORTED) {
                tts?.language = Locale("bn", "IN")
            }
            tts?.setPitch(1.15f)
            tts?.setSpeechRate(0.98f)
            ttsReady = true
        }
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun bg(color: Int, radius: Float = 18f, stroke: Int? = null): GradientDrawable =
        GradientDrawable().apply {
            setColor(color); cornerRadius = dp(radius.toInt()).toFloat()
            if (stroke != null) setStroke(dp(2), stroke)
        }

    private fun btn(text: String, color: Int, onClick: () -> Unit): Button =
        Button(this).apply {
            this.text = text; textSize = 14f; setTextColor(Color.WHITE)
            background = bg(color, 14f, Color.parseColor("#22d3ee"))
            setPadding(dp(10), dp(6), dp(10), dp(6))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(0, dp(4), 0, dp(4)) }
            setOnClickListener { onClick() }
        }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) { stopAll(); return START_NOT_STICKY }
        if (root != null) return START_STICKY
        if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "আগে Overlay permission Allow দাও (সেটিংস)", Toast.LENGTH_LONG).show()
            stopSelf(); return START_NOT_STICKY
        }
        tts = TextToSpeech(this, this)
        wm = getSystemService(WindowManager::class.java)

        val bubble = Button(this).apply {
            text = "🧠 AI"; textSize = 16f; setTextColor(Color.WHITE)
            typeface = Typeface.DEFAULT_BOLD
            background = bg(Color.parseColor("#0e3a5c"), 28f, Color.parseColor("#22d3ee"))
            setPadding(dp(16), dp(10), dp(16), dp(10))
        }
        menu = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; visibility = View.GONE
            background = bg(Color.parseColor("#E60b1e3f"), 18f, Color.parseColor("#22d3ee"))
            setPadding(dp(10), dp(8), dp(10), dp(8))
            layoutParams = LinearLayout.LayoutParams(dp(240), LinearLayout.LayoutParams.WRAP_CONTENT)
            addView(btn("🔍 স্ক্রিন দেখো (Analyze)", Color.parseColor("#155e75")) { analyze("guide") })
            addView(btn("🎙️ ভয়েস গাইড", Color.parseColor("#4c1d95")) { analyze("voice") })
            addView(btn("📈 Qutex Analyze (UP/DOWN)", Color.parseColor("#14532d")) { analyze("qutex") })
            addView(btn("🏠 অ্যাপ খোলো", Color.parseColor("#334155")) { openApp() })
            addView(btn("⏹ Stop / বন্ধ", Color.parseColor("#7f1d1d")) { stopAll() })
        }
        panelText = TextView(this).apply {
            setTextColor(Color.WHITE); textSize = 15f
            setPadding(dp(6), dp(6), dp(6), dp(6))
        }
        val scroll = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(300))
            addView(panelText)
        }
        panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; visibility = View.GONE
            background = bg(Color.parseColor("#F20b1e3f"), 18f, Color.parseColor("#f472b6"))
            setPadding(dp(10), dp(8), dp(10), dp(8))
            layoutParams = LinearLayout.LayoutParams(dp(300), LinearLayout.LayoutParams.WRAP_CONTENT)
            addView(TextView(this@OverlayService).apply {
                text = "🧠 Personal Assistant"; setTextColor(Color.parseColor("#a5f3fc"))
                textSize = 16f; typeface = Typeface.DEFAULT_BOLD
            })
            addView(scroll)
            addView(btn("🔊 আবার শোনো", Color.parseColor("#155e75")) { speak(lastReply) })
            addView(btn("🔁 আবার স্ক্রিন দেখো", Color.parseColor("#4c1d95")) { analyze(lastMode) })
            addView(btn("✕ প্যানেল বন্ধ", Color.parseColor("#334155")) {
                panel?.visibility = View.GONE; updateLayout()
            })
        }
        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.END
            addView(bubble); addView(menu); addView(panel)
        }
        @Suppress("DEPRECATION")
        val type = if (Build.VERSION.SDK_INT >= 26)
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        else WindowManager.LayoutParams.TYPE_PHONE
        params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply { gravity = Gravity.TOP or Gravity.END; x = dp(10); y = dp(140) }

        // Drag bubble; tap (small move) toggles menu.
        var downX = 0f; var downY = 0f; var startX = 0; var startY = 0; var moved = false
        bubble.setOnTouchListener { _, e ->
            val p = params ?: return@setOnTouchListener false
            when (e.action) {
                MotionEvent.ACTION_DOWN -> {
                    downX = e.rawX; downY = e.rawY; startX = p.x; startY = p.y; moved = false; true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = e.rawX - downX; val dy = e.rawY - downY
                    if (Math.abs(dx) > dp(8) || Math.abs(dy) > dp(8)) moved = true
                    if (moved) {
                        p.x = (startX - dx).toInt().coerceAtLeast(0)
                        p.y = (startY + dy).toInt().coerceAtLeast(0)
                        updateLayout()
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) {
                        menu?.visibility = if (menu?.visibility == View.VISIBLE) View.GONE else View.VISIBLE
                        updateLayout()
                    }
                    true
                }
                else -> false
            }
        }
        try { wm?.addView(root, params) } catch (e: Exception) { stopSelf(); return START_NOT_STICKY }
        running = true
        Toast.makeText(this, "🧠 AI bubble চালু — অন্য অ্যাপে গিয়ে bubble চাপো", Toast.LENGTH_LONG).show()
        return START_STICKY
    }

    private fun updateLayout() {
        val r = root ?: return; val p = params ?: return
        try { wm?.updateViewLayout(r, p) } catch (_: Exception) {}
    }

    private fun openApp() {
        startActivity(Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
    }

    private fun showPanel(text: String) {
        handler.post {
            menu?.visibility = View.GONE
            panelText?.text = text
            panel?.visibility = View.VISIBLE
            root?.visibility = View.VISIBLE
            updateLayout()
        }
    }

    private fun speak(text: String) {
        if (text.isBlank()) return
        val clean = text.replace(Regex("[*#`_>]"), "").take(1400)
        handler.post {
            if (ttsReady) tts?.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "pa-guide")
        }
    }

    private fun analyze(mode: String) {
        lastMode = mode
        if (!ScreenCaptureService.isRunning()) {
            showPanel("আগে অ্যাপে গিয়ে 📱 Screen Dekho → Screen Share চালু করে " +
                "Android permission-এ Allow দাও ভাই। তারপর অন্য অ্যাপে এসে bubble চাপলেই " +
                "আমি লাইভ স্ক্রিন দেখে ভয়েসে বলে দেবো।")
            speak("আগে অ্যাপে স্ক্রিন শেয়ার চালু করে পারমিশন দাও ভাই।")
            return
        }
        menu?.visibility = View.GONE
        panel?.visibility = View.GONE
        root?.visibility = View.INVISIBLE  // bubble/panel not in screenshot
        updateLayout()
        handler.postDelayed({
            ScreenCaptureService.captureForOverlay(object : ScreenCaptureService.CaptureCallback {
                override fun onResult(b64: String) {
                    root?.visibility = View.VISIBLE
                    showPanel(when (mode) {
                        "qutex" -> "📈 Qutex chart দেখতেছি ভাই… trend, candle, support/resistance বুঝে UP/DOWN বলতেছি।"
                        "voice" -> "🎙️ স্ক্রিন দেখতেছি ভাই… একটু পর ভয়েসে গাইড দেবো।"
                        else -> "🔍 স্ক্রিন দেখতেছি ভাই… সমস্যা আর সমাধানের ধাপ বলতেছি।"
                    })
                    sendToBackend(b64, mode)
                }
                override fun onFail(message: String) {
                    root?.visibility = View.VISIBLE
                    showPanel("Screenshot নেওয়া গেল না ভাই: $message\nআবার bubble চেপে চেষ্টা করো।")
                }
            })
        }, 380)
    }

    private fun sendToBackend(b64: String, mode: String) {
        thread {
            var reply: String? = null
            var lastErr = ""
            // Render free may sleep: retry wake-up up to ~70s total.
            for (attempt in 1..3) {
                try {
                    val url = URL(BACKEND + "/api/screen/analyze")
                    val conn = url.openConnection() as HttpURLConnection
                    conn.requestMethod = "POST"
                    conn.connectTimeout = 20000; conn.readTimeout = 90000
                    conn.doOutput = true
                    conn.setRequestProperty("Content-Type", "application/json")
                    val question = when (mode) {
                        "qutex" -> "Qutex trading chart analyze koro: UP na DOWN probability, karon shoho Bangla te bolo. Risk warning dao."
                        "voice" -> "Live screen dekhe voice guide dao: ki korte hobe, problem ki, kothay giye thik korte hobe step by step Bangla te bolo."
                        else -> "Live screen dekhe bolo: ki problem hoyeche, ki korte hobe, kothay giye thik korte hobe step by step Bangla te bolo."
                    }
                    val body = JSONObject()
                        .put("image_base64", b64).put("mime", "image/jpeg")
                        .put("mode", mode).put("question", question).toString()
                    OutputStreamWriter(conn.outputStream, "UTF-8").use { it.write(body) }
                    val stream = if (conn.responseCode in 200..299) conn.inputStream else conn.errorStream
                    val text = stream?.bufferedReader()?.readText() ?: ""
                    val json = JSONObject(text)
                    reply = json.optString("reply")
                    if (!reply.isNullOrBlank()) break
                    lastErr = "empty reply"
                } catch (e: Exception) {
                    lastErr = e.message ?: e.javaClass.simpleName
                    if (attempt == 1) showPanel("🟡 সার্ভার জাগতেছে ভাই… জাগলেই উত্তর দেবো, একটু অপেক্ষা করো।")
                    try { Thread.sleep(4000) } catch (_: Exception) {}
                }
            }
            val finalText = if (!reply.isNullOrBlank()) reply!!
                else "সার্ভারে connect হলো না ভাই ($lastErr)। ইন্টারনেট দেখে আবার 🔁 চাপো।"
            lastReply = finalText
            showPanel(finalText)
            speak(finalText)
        }
    }

    private fun stopAll() {
        try { tts?.stop() } catch (_: Exception) {}
        ScreenCaptureService.stopSession(this)
        stopSelf()
    }

    override fun onDestroy() {
        running = false
        try { tts?.stop(); tts?.shutdown() } catch (_: Exception) {}
        root?.let { try { wm?.removeView(it) } catch (_: Exception) {} }
        root = null; menu = null; panel = null
        super.onDestroy()
    }

    companion object {
        const val ACTION_STOP = "com.mehebub.personalassistant.STOP_OVERLAY"
        const val BACKEND = "https://personal-assistant-g8s7.onrender.com"
        @JvmField @Volatile var running = false
        @JvmStatic fun start(ctx: Context) { ctx.startService(Intent(ctx, OverlayService::class.java)) }
        @JvmStatic fun stop(ctx: Context) { ctx.stopService(Intent(ctx, OverlayService::class.java)) }
    }
}
