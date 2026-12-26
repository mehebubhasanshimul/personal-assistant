package com.mehebub.personalassistant

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.pm.ServiceInfo
import android.content.ClipData
import android.content.ClipboardManager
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
import java.security.MessageDigest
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
    private var lastCode = ""
    private var lastScreenType = "other"
    private var codeText: TextView? = null
    private var codeScroll: ScrollView? = null
    private var copyCodeBtn: Button? = null
    private var lastMode = "guide"
    private val handler = Handler(Looper.getMainLooper())
    private var autoEnabled = pendingAutoEnabled
    private var autoPaused = false
    private var saver = pendingSaver
    private var analyzing = false
    private var lastHash = ""
    private var lastPair = ""
    private var lastPairAtMs = 0L
    private var lastSpokenVoice = ""
    private var lastSpokenAtMs = 0L
    private var lastReplyNorm = ""
    private var lastPanelNorm = ""
    private var autoStatus: TextView? = null
    private val autoRunnable = object : Runnable {
        override fun run() {
            if (root == null) return
            if (autoEnabled && !autoPaused && !analyzing && ScreenCaptureService.isRunning()) {
                analyze("auto", auto = true)
            } else {
                updateAutoStatus()
                scheduleAuto(if (saver) 30000L else 12000L)
            }
        }
    }
    private fun scheduleAuto(delayMs: Long) {
        handler.removeCallbacks(autoRunnable)
        if (root != null && autoEnabled && !autoPaused) handler.postDelayed(autoRunnable, delayMs)
    }
    private fun updateAutoStatus() {
        val s = when {
            !autoEnabled -> "🤖 Auto screen: বন্ধ"
            autoPaused -> "⏸ Auto screen: pause"
            !ScreenCaptureService.isRunning() -> "🤖 Auto screen: screen share চালু হলে নিজে দেখবে"
            saver -> "🤖 Auto screen চালু (saver, ৩০s)"
            else -> "🤖 Auto screen চালু — নিজে দেখে ভয়েস দেবে"
        }
        handler.post { autoStatus?.text = s }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) {
            val bn = Locale("bn", "BD")
            val r = tts?.setLanguage(bn)
            if (r == TextToSpeech.LANG_MISSING_DATA || r == TextToSpeech.LANG_NOT_SUPPORTED) {
                tts?.language = Locale("bn", "IN")
            }
            applyVoiceGender()
            ttsReady = true
        }
    }

    private fun applyVoiceGender() {
        val gender = getSharedPreferences("pa", MODE_PRIVATE).getString("pa_voice_gender", "female")
        val female = gender != "male"
        try {
            val voices = tts?.voices?.filter { it.locale?.language == "bn" } ?: emptyList()
            val chosen = voices.firstOrNull { v ->
                val n = (v.name ?: "").lowercase()
                if (female) n.contains("female") || n.contains("woman") || n.contains("bnc") || n.contains("priya")
                else n.contains("male") || n.contains("man") || n.contains("bnd") || n.contains("bashkar")
            } ?: voices.firstOrNull()
            if (chosen != null) tts?.voice = chosen
        } catch (e: Exception) {}
        tts?.setPitch(if (female) 1.15f else 0.75f)
        tts?.setSpeechRate(if (female) 0.94f else 0.88f)
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun bg(color: Int, radius: Float = 18f, stroke: Int? = null): GradientDrawable =
        GradientDrawable().apply {
            setColor(color); cornerRadius = dp(radius.toInt()).toFloat()
            if (stroke != null) setStroke(dp(2), stroke)
        }

    private fun btn(text: String, color: Int, onClick: () -> Unit): Button =
        Button(this).apply {
            this.text = text; textSize = 13f; setTextColor(Color.WHITE)
            background = bg(color, 14f, Color.parseColor("#22d3ee"))
            setPadding(dp(10), dp(6), dp(10), dp(6))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(0, dp(4), 0, dp(4)) }
            setOnClickListener { onClick() }
        }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (lastPair.isBlank()) {
            val prefs = getSharedPreferences("pa", Context.MODE_PRIVATE)
            lastPair = prefs.getString("pa_last_pair", "") ?: ""
            lastPairAtMs = prefs.getLong("pa_last_pair_at", 0L)
        }
        if (intent?.action == ACTION_STOP) { stopAll(); return START_NOT_STICKY }
        if (intent?.action == ACTION_AUTO) {
            autoEnabled = intent.getBooleanExtra("enabled", true)
            saver = intent.getBooleanExtra("saver", false)
            if (root != null) { updateAutoStatus(); scheduleAuto(3000); return START_STICKY }
            stopSelf(); return START_NOT_STICKY
        }
        if (root != null) { updateAutoStatus(); return START_STICKY }
        // Foreground service FIRST: HyperOS/Android 14 kills plain background
        // services when user leaves the app — that was why bubble vanished.
        try { startForegroundBubble() } catch (e: Exception) {
            Toast.makeText(this, "Bubble service চালু হলো না: ${e.message}", Toast.LENGTH_LONG).show()
            stopSelf(); return START_NOT_STICKY
        }
        if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "আগে Overlay permission Allow দাও ভাই — অ্যাপে ফিরে 🫧 Bubble চাপলেই সেটিংস খুলবে", Toast.LENGTH_LONG).show()
            stopSelf(); return START_NOT_STICKY
        }
        tts = TextToSpeech(this, this)
        wm = getSystemService(WindowManager::class.java)

        val bubble = Button(this).apply {
            text = "🧠 AI"; textSize = 12f; setTextColor(Color.WHITE)
            typeface = Typeface.DEFAULT_BOLD
            background = bg(Color.parseColor("#0e3a5c"), 28f, Color.parseColor("#22d3ee"))
            setPadding(dp(9), dp(4), dp(9), dp(4)); minHeight = dp(34); minimumHeight = dp(34)
        }
        menu = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; visibility = View.GONE
            background = bg(Color.parseColor("#E60b1e3f"), 18f, Color.parseColor("#22d3ee"))
            setPadding(dp(10), dp(8), dp(10), dp(8))
            layoutParams = LinearLayout.LayoutParams(dp(196), LinearLayout.LayoutParams.WRAP_CONTENT)
            addView(btn("🧠 সব স্ক্রিন বুঝে সমাধান", Color.parseColor("#155e75")) { analyze("auto") })
            addView(btn("🔍 বিস্তারিত Screen Guide", Color.parseColor("#0e7490")) { analyze("guide") })
            addView(btn("🎙️ ভয়েস গাইড", Color.parseColor("#4c1d95")) { analyze("voice") })
            addView(btn("📈 Qutex Analyze (UP/DOWN)", Color.parseColor("#14532d")) { analyze("qutex") })
            autoStatus = TextView(this@OverlayService).apply {
                text = "🤖 Auto screen চালু"; setTextColor(Color.parseColor("#a5f3fc")); textSize = 13f
                setPadding(dp(6), dp(6), dp(6), dp(2))
            }
            addView(autoStatus)
            addView(btn("⏸ Auto Pause / ▶ Resume", Color.parseColor("#7c2d12")) {
                autoPaused = !autoPaused; updateAutoStatus()
                if (!autoPaused) scheduleAuto(3000) else handler.removeCallbacks(autoRunnable)
                Toast.makeText(this@OverlayService,
                    if (autoPaused) "Auto screen pause" else "Auto screen আবার চালু", Toast.LENGTH_SHORT).show()
            })
            addView(btn("🔋 Saver চালু/বন্ধ (৩০s)", Color.parseColor("#365314")) {
                saver = !saver; updateAutoStatus(); scheduleAuto(if (saver) 30000L else 12000L)
            })
            addView(btn("▶ স্ক্রিন শেয়ার চালু করো", Color.parseColor("#155e75")) { openAppForScreen() })
            addView(btn("🏠 অ্যাপ খোলো", Color.parseColor("#334155")) { openApp() })
            addView(btn("⏹ Stop / বন্ধ", Color.parseColor("#7f1d1d")) { stopAll() })
        }
        panelText = TextView(this).apply {
            setTextColor(Color.WHITE); textSize = 11.5f
            setPadding(dp(5), dp(3), dp(5), dp(3))
        }
        // v3.5.2 compact card (196dp, 76dp scroll): chart/BUY-SELL stay visible.
        val scroll = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(76))
            addView(panelText)
        }
        panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; visibility = View.GONE
            background = bg(Color.parseColor("#F20b1e3f"), 18f, Color.parseColor("#f472b6"))
            setPadding(dp(6), dp(4), dp(6), dp(4))
            layoutParams = LinearLayout.LayoutParams(dp(196), LinearLayout.LayoutParams.WRAP_CONTENT)
            val header = LinearLayout(this@OverlayService).apply {
                orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            }
            header.addView(TextView(this@OverlayService).apply {
                text = "🧠 AI"; setTextColor(Color.parseColor("#a5f3fc"))
                textSize = 12f; typeface = Typeface.DEFAULT_BOLD
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            })
            header.addView(Button(this@OverlayService).apply {
                text = "—"; textSize = 13f; setTextColor(Color.WHITE)
                background = bg(Color.parseColor("#334155"), 8f)
                minWidth = dp(34); minimumWidth = dp(34); minHeight = dp(28); minimumHeight = dp(28)
                setPadding(dp(4), 0, dp(4), 0)
                setOnClickListener {
                    val show = scroll.visibility != View.VISIBLE
                    scroll.visibility = if (show) View.VISIBLE else View.GONE
                    updateLayout()
                }
            })
            header.addView(Button(this@OverlayService).apply {
                text = "✕"; textSize = 13f; setTextColor(Color.WHITE)
                background = bg(Color.parseColor("#7f1d1d"), 8f)
                minWidth = dp(34); minimumWidth = dp(34); minHeight = dp(28); minimumHeight = dp(28)
                setPadding(dp(4), 0, dp(4), 0)
                setOnClickListener { panel?.visibility = View.GONE; updateLayout() }
            })
            addView(header)
            // Drag panel by its header so it never has to cover the chart.
            var pDownX = 0f; var pDownY = 0f; var pStartX = 0; var pStartY = 0
            header.setOnTouchListener { _, e ->
                val p = params ?: return@setOnTouchListener false
                when (e.action) {
                    MotionEvent.ACTION_DOWN -> { pDownX = e.rawX; pDownY = e.rawY; pStartX = p.x; pStartY = p.y; true }
                    MotionEvent.ACTION_MOVE -> {
                        p.x = (pStartX - (e.rawX - pDownX)).toInt().coerceAtLeast(0)
                        p.y = (pStartY + (e.rawY - pDownY)).toInt().coerceAtLeast(0)
                        updateLayout(); true
                    }
                    else -> false
                }
            }
            addView(scroll)
            codeText = TextView(this@OverlayService).apply {
                setTextColor(Color.parseColor("#bbf7d0")); textSize = 10.5f
                typeface = Typeface.MONOSPACE; setPadding(dp(6), dp(5), dp(6), dp(5))
                setTextIsSelectable(true)
            }
            codeScroll = ScrollView(this@OverlayService).apply {
                visibility = View.GONE
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, dp(150))
                background = bg(Color.parseColor("#020617"), 10f, Color.parseColor("#22c55e"))
                addView(codeText)
            }
            addView(codeScroll)
            val row = LinearLayout(this@OverlayService).apply { orientation = LinearLayout.HORIZONTAL }
            fun smallBtn(t: String, c: String, fn: () -> Unit) = Button(this@OverlayService).apply {
                text = t; textSize = 11f; setTextColor(Color.WHITE)
                background = bg(Color.parseColor(c), 8f, Color.parseColor("#22d3ee"))
                minHeight = dp(30); minimumHeight = dp(30)
                setPadding(dp(3), 0, dp(3), 0)
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    .apply { setMargins(dp(2), dp(3), dp(2), dp(2)) }
                setOnClickListener { fn() }
            }
            row.addView(smallBtn("🔊 শোনো", "#155e75") { speak(lastReply) })
            row.addView(smallBtn("🔁 আবার দেখো", "#4c1d95") { analyze(lastMode) })
            addView(row)
            val row2 = LinearLayout(this@OverlayService).apply { orientation = LinearLayout.HORIZONTAL }
            copyCodeBtn = smallBtn("📋 Code Copy", "#14532d") { copyToClipboard(lastCode, "Code copy হয়েছে") }
            copyCodeBtn?.visibility = View.GONE
            row2.addView(copyCodeBtn)
            row2.addView(smallBtn("📋 সব Copy", "#334155") { copyToClipboard(lastReply, "সমাধান copy হয়েছে") })
            addView(row2)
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
        try { wm?.addView(root, params) } catch (e: Exception) {
            Toast.makeText(this, "Bubble দেখানো গেল না ভাই: ${e.message} — Overlay permission Allow আছে কিনা দেখো", Toast.LENGTH_LONG).show()
            stopSelf(); return START_NOT_STICKY
        }
        running = true
        Toast.makeText(this, "🧠 AI bubble চালু — অন্য অ্যাপে যাও, auto screen নিজে দেখে ভয়েস দেবে", Toast.LENGTH_LONG).show()
        updateAutoStatus(); scheduleAuto(4000)
        return START_STICKY
    }

    private fun startForegroundBubble() {
        val channelId = "overlay_bubble"
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(NotificationChannel(channelId,
                "AI Floating Bubble", NotificationManager.IMPORTANCE_LOW))
        }
        val stopPi = PendingIntent.getService(this, 7,
            Intent(this, OverlayService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val openPi = PendingIntent.getActivity(this, 8,
            Intent(this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val n = Notification.Builder(this, channelId)
            .setContentTitle("🧠 Personal Assistant bubble চালু")
            .setContentText("Auto screen guide চালু (permission সহ)। বন্ধ করতে Stop চাপো।")
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentIntent(openPi)
            .addAction(Notification.Action.Builder(null, "Stop", stopPi).build())
            .setOngoing(true).build()
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(43, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else startForeground(43, n)
    }

    private fun updateLayout() {
        val r = root ?: return; val p = params ?: return
        try { wm?.updateViewLayout(r, p) } catch (_: Exception) {}
    }

    private fun openAppForScreen() {
        startActivity(Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtra("autostart_screen", true))
    }

    private fun openApp() {
        startActivity(Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
    }

    private fun copyToClipboard(text: String, msg: String) {
        if (text.isBlank()) { Toast.makeText(this, "Copy করার মতো লেখা নাই", Toast.LENGTH_SHORT).show(); return }
        val cm = getSystemService(ClipboardManager::class.java)
        cm?.setPrimaryClip(ClipData.newPlainText("Personal Assistant", text))
        Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
    }

    private fun showPanel(text: String, code: String = lastCode, screenType: String = lastScreenType) {
        handler.post {
            menu?.visibility = View.GONE
            lastCode = code; lastScreenType = screenType
            val label = when (screenType) {
                "trading" -> "📈 Trading"
                "code" -> "💻 Code"
                "error" -> "🛠️ Error"
                "app" -> "📱 App"
                else -> "🧠 Screen"
            }
            panelText?.text = label + "\n" + text
            codeText?.text = code
            codeScroll?.visibility = if (code.isNotBlank()) View.VISIBLE else View.GONE
            copyCodeBtn?.visibility = if (code.isNotBlank()) View.VISIBLE else View.GONE
            // Code needs room; trading stays compact so chart/BUY-SELL show.
            panel?.layoutParams = LinearLayout.LayoutParams(
                dp(if (code.isNotBlank()) 300 else 196),
                LinearLayout.LayoutParams.WRAP_CONTENT)
            panel?.visibility = View.VISIBLE
            root?.visibility = View.VISIBLE
            updateLayout()
        }
    }

    private fun speak(text: String) {
        if (text.isBlank()) return
        val clean = text.replace(Regex("```[\\s\\S]*?```"), " Code panel-এ দেওয়া আছে, Copy বোতাম চাপো। ").replace(Regex("[*#`_>]"), "").take(1400)
        handler.post {
            if (ttsReady) { applyVoiceGender(); tts?.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "pa-guide") }
        }
    }

    private fun analyze(mode: String, auto: Boolean = false) {
        lastMode = mode
        if (analyzing) { if (!auto) showPanel("একটু অপেক্ষা করো ভাই, আগের স্ক্রিন দেখতেছি…"); return }
        if (!ScreenCaptureService.isRunning()) {
            if (auto) { updateAutoStatus(); scheduleAuto(12000); return }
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
                override fun onResult(b64: String, capturedAtMs: Long, frameAgeMs: Long) {
                    root?.visibility = View.VISIBLE
                    if (auto) {
                        val h = try {
                            val d = MessageDigest.getInstance("SHA-256")
                            // sample middle chunk: cheap significant-change check
                            val sample = if (b64.length > 20000) b64.substring(b64.length/2, b64.length/2 + 20000) else b64
                            d.digest(sample.toByteArray()).joinToString("") { "%02x".format(it) }
                        } catch (_: Exception) { b64.length.toString() }
                        if (h == lastHash) { scheduleAuto(if (saver) 30000L else 12000L); return }
                        lastHash = h
                    }
                    analyzing = true
                    if (!auto) showPanel(when (mode) {
                        "qutex" -> "📈 Qutex chart দেখতেছি ভাই… trend, candle, support/resistance বুঝে UP/DOWN বলতেছি।"
                        "voice" -> "🎙️ স্ক্রিন দেখতেছি ভাই… একটু পর ভয়েসে গাইড দেবো।"
                        else -> "🔍 স্ক্রিন দেখতেছি ভাই… সমস্যা আর সমাধানের ধাপ বলতেছি।"
                    })
                    sendToBackend(b64, mode, auto, capturedAtMs, frameAgeMs)
                }
                override fun onFail(message: String) {
                    root?.visibility = View.VISIBLE
                    analyzing = false
                    // v3.6.6 frame dead: known pair -> live engine signal
                    // while telling user to restart share; else restart guide.
                    if (lastPair.isNotBlank() && (mode == "qutex" || mode == "auto")) {
                        analyzing = true
                        showPanel("📈 লাইভ ফ্রেম আটকেছে, $lastPair-এর লাইভ ক্যান্ডেল হিসাব দিচ্ছি…\nস্ক্রিন শেয়ার একবার বন্ধ করে আবার চালু করলে ফ্রেম ঠিক হবে।")
                        fetchFastSignal(auto)
                    } else if (auto) {
                        showPanel("⚠️ লাইভ স্ক্রিন ফ্রেম আসছে না। অ্যাপে গিয়ে স্ক্রিন শেয়ার বন্ধ করে আবার চালু করে Allow দাও, তারপর bubble চাপো।")
                        speak("লাইভ ফ্রেম আসছে না ভাই। স্ক্রিন শেয়ার বন্ধ করে আবার চালু করো।")
                        scheduleAuto(30000)
                    } else {
                        showPanel("⚠️ লাইভ স্ক্রিন ফ্রেম আসছে না ভাই।\n১) অ্যাপ খোলো  ২) স্ক্রিন শেয়ার বন্ধ করো  ৩) আবার চালু করে Allow দাও  ৪) এই অ্যাপে এসে bubble চাপো।")
                        speak("লাইভ ফ্রেম আসছে না। অ্যাপে স্ক্রিন শেয়ার আবার চালু করো ভাই।")
                    }
                }
            })
        }, 380)
    }

    private fun fetchFastSignal(auto: Boolean) {
        thread {
            try {
                val conn = URL(BACKEND + "/api/signal/fast?pair=" + java.net.URLEncoder.encode(lastPair, "UTF-8")).openConnection() as HttpURLConnection
                conn.connectTimeout = 10000; conn.readTimeout = 20000
                val text = conn.inputStream.bufferedReader().readText()
                val json = JSONObject(text)
                val reply = json.optString("reply"); val voice = json.optString("voice_reply")
                analyzing = false
                if (reply.isNotBlank()) { lastReply = reply; showPanel(reply, "", "trading"); speak(if (voice.isNotBlank()) voice else reply) }
            } catch (e: Exception) { analyzing = false }
            if (auto) scheduleAuto(15000)
        }
    }

    private fun sendToBackend(b64: String, mode: String, auto: Boolean = false, capturedAtMs: Long = 0L, frameAgeMs: Long = 0L) {
        thread {
            var reply: String? = null
            var voiceReply: String? = null
            var nextCheckSec = 0
            var lastErr = ""
            // Render free may sleep: retry wake-up up to ~70s total.
            for (attempt in 1..(if (auto) 1 else 2)) {
                try {
                    val url = URL(BACKEND + "/api/screen/analyze")
                    val conn = url.openConnection() as HttpURLConnection
                    conn.requestMethod = "POST"
                    conn.connectTimeout = 10000; conn.readTimeout = 40000
                    conn.doOutput = true
                    conn.setRequestProperty("Content-Type", "application/json")
                    val question = when (mode) {
                        "auto" -> "এই মুহূর্তের লাইভ স্ক্রিনের ধরন নিজে চেনো: trading/code/error/app/other। Trading হলে ফাস্ট আপ/ডাউন হিসাব, code/error হলে মূল কারণ ও ঠিক করা code, app হলে ধাপে ধাপে সমাধান। পরিষ্কার বাংলায় VOICE ছোট, টেক্সট বিস্তারিত। Password/OTP থাকলে SKIP_SENSITIVE।"
                        "qutex" -> "লাইভ chart-এর শেষ ক্যান্ডেল গুনে হিসাব করে বলো: আপ ধরো না ডাউন ধরো, কত মিনিট।"
                        "voice" -> "স্ক্রিন দেখে পরিষ্কার বাংলায় বলো: কী করতে হবে, সমস্যা কী, কোথায় গিয়ে ঠিক করতে হবে। ছোট ধাপে বলো।"
                        else -> "স্ক্রিনের ধরন নিজে চিনে গভীরভাবে ভেবে সমস্যা ও নির্দিষ্ট সমাধান দাও। Code/error হলে ঠিক করা code দাও, app হলে exact ধাপ দাও, trading হলে ফাস্ট হিসাব দাও।"
                    }
                    val body = JSONObject()
                        .put("image_base64", b64).put("mime", "image/jpeg")
                        .put("mode", mode).put("question", question)
                        .put("live", true).put("captured_at_ms", capturedAtMs)
                        .put("frame_age_ms", frameAgeMs)
                        .put("pair_hint", lastPair)
                        .put("pair_hint_age_ms", if (lastPairAtMs > 0) System.currentTimeMillis() - lastPairAtMs else -1)
                        .put("last_reply_norm", if (auto) lastReplyNorm else "")
                        .toString()
                    OutputStreamWriter(conn.outputStream, "UTF-8").use { it.write(body) }
                    val stream = if (conn.responseCode in 200..299) conn.inputStream else conn.errorStream
                    val text = stream?.bufferedReader()?.readText() ?: ""
                    val json = JSONObject(text)
                    reply = json.optString("reply")
                    nextCheckSec = json.optJSONObject("candle")?.optInt("next_check_seconds", 0) ?: 0
                    val detectedPair = json.optJSONObject("candle")?.optString("pair") ?: ""
                    if (detectedPair.isNotBlank()) { lastPair = detectedPair; lastPairAtMs = System.currentTimeMillis()
                        getSharedPreferences("pa", Context.MODE_PRIVATE).edit()
                            .putString("pa_last_pair", lastPair).putLong("pa_last_pair_at", lastPairAtMs).apply() }
                    voiceReply = json.optString("voice_reply")
                    if (json.optBoolean("duplicate", false)) voiceReply = ""
                    val rn = json.optString("reply_norm"); if (rn.isNotBlank()) lastReplyNorm = rn
                    val screenMeta = json.optJSONObject("screen")
                    lastCode = screenMeta?.optString("code") ?: ""
                    lastScreenType = screenMeta?.optString("screen_type") ?: "other"
                    val screenNext = screenMeta?.optInt("next_check_seconds", 0) ?: 0
                    if (nextCheckSec <= 0 && screenNext > 0) nextCheckSec = screenNext
                    if (!reply.isNullOrBlank()) break
                    lastErr = "empty reply"
                } catch (e: Exception) {
                    lastErr = e.message ?: e.javaClass.simpleName
                    if (attempt == 1 && !auto) showPanel("🟡 সার্ভার জাগতেছে ভাই… জাগলেই উত্তর দেবো, একটু অপেক্ষা করো।")
                    try { Thread.sleep(2000) } catch (_: Exception) {}
                }
            }
            val finalText = if (!reply.isNullOrBlank()) reply!!
                else "সার্ভারে connect হলো না ভাই ($lastErr)। ইন্টারনেট দেখে আবার 🔁 চাপো।"
            analyzing = false
            if (finalText.trim().startsWith("SKIP_SENSITIVE")) {
                // Password/OTP screen: stay silent, check again later.
                if (auto) scheduleAuto(if (saver) 30000L else 12000L)
                return@thread
            }
            val panelNorm = finalText.lowercase().replace(Regex("\\s+"), " ").trim()
            val samePanel = auto && panelNorm == lastPanelNorm
            lastReply = finalText; lastPanelNorm = panelNorm
            if (!samePanel) showPanel(finalText, lastCode, lastScreenType)
            val toSpeak = if (!voiceReply.isNullOrBlank()) voiceReply!! else finalText
            // v3.6.5: auto mode never repeats the same wait/flat line aloud.
            val nowMs = System.currentTimeMillis()
            val normSpeak = toSpeak.lowercase().replace(Regex("[^\\p{L}\\p{N} ]"), "").replace(Regex("\\s+"), " ").trim()
            val normLast = lastSpokenVoice.lowercase().replace(Regex("[^\\p{L}\\p{N} ]"), "").replace(Regex("\\s+"), " ").trim()
            // v3.6.7: auto never repeats same message/voice within 5 min (any type)
            val repeatWait = auto && normSpeak.isNotBlank() && normSpeak == normLast && nowMs - lastSpokenAtMs < 300000
            if (!repeatWait && toSpeak.isNotBlank()) { speak(toSpeak); lastSpokenVoice = toSpeak; lastSpokenAtMs = nowMs }
            if (auto) {
                // Align to just after next candle close when backend knows
                // timeframe; saver waits at least ~45s (next boundary after).
                var delay = if (lastScreenType == "trading" && nextCheckSec > 0) minOf(nextCheckSec, 15) * 1000L
                    else if (nextCheckSec > 0) maxOf(nextCheckSec, 30) * 1000L
                    else if (saver) 30000L else 30000L
                if (saver && delay < 30000L) delay = 30000L
                scheduleAuto(delay)
            }
        }
    }

    private fun stopAll() {
        handler.removeCallbacks(autoRunnable)
        try { tts?.stop() } catch (_: Exception) {}
        ScreenCaptureService.stopSession(this)
        stopSelf()
    }

    override fun onDestroy() {
        running = false
        handler.removeCallbacks(autoRunnable)
        try { tts?.stop(); tts?.shutdown() } catch (_: Exception) {}
        root?.let { try { wm?.removeView(it) } catch (_: Exception) {} }
        root = null; menu = null; panel = null
        super.onDestroy()
    }

    companion object {
        const val ACTION_STOP = "com.mehebub.personalassistant.STOP_OVERLAY"
        const val ACTION_AUTO = "com.mehebub.personalassistant.AUTO_OVERLAY"
        const val BACKEND = "https://personal-assistant-g8s7.onrender.com"
        @JvmField @Volatile var running = false
        @JvmField @Volatile var pendingAutoEnabled = true
        @JvmField @Volatile var pendingSaver = false
        @JvmStatic fun start(ctx: Context) {
            val i = Intent(ctx, OverlayService::class.java)
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i) else ctx.startService(i)
        }
        @JvmStatic fun setAuto(ctx: Context, enabled: Boolean, saver: Boolean) {
            pendingAutoEnabled = enabled; pendingSaver = saver
            if (!running) return
            ctx.startService(Intent(ctx, OverlayService::class.java).setAction(ACTION_AUTO)
                .putExtra("enabled", enabled).putExtra("saver", saver))
        }
        @JvmStatic fun stop(ctx: Context) { ctx.stopService(Intent(ctx, OverlayService::class.java)) }
    }
}
