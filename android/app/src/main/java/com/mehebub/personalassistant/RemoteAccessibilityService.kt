package com.mehebub.personalassistant

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.provider.Settings
import android.view.accessibility.AccessibilityEvent
import android.widget.Toast

/**
 * Consent-based remote control of the user's OWN phone.
 * - User manually enables in Android Settings > Accessibility.
 * - Actions run ONLY after user confirms "Haa" for each tap/swipe/back/home
 *   in the app (bridge passes confirmed=true). No autonomous actions.
 * - UI events: only foreground package/class tracked for status; typed text,
 *   passwords and screen content are NEVER read, logged or sent anywhere.
 * - Stop anytime: disable in Settings, or app Stop button.
 */
class RemoteAccessibilityService : AccessibilityService() {

    override fun onServiceConnected() {
        instance = this
        Toast.makeText(this, "Personal Assistant রিমোট চালু — প্রতিটা কাজে Haa লাগবে",
            Toast.LENGTH_LONG).show()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Status only: which app is in front. No text/content capture.
        if (event?.eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            lastPackage = event.packageName?.toString() ?: ""
        }
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    fun tap(x: Float, y: Float): Boolean {
        val path = Path().apply { moveTo(x, y) }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 90)).build()
        return dispatchGesture(gesture, null, null)
    }

    fun swipe(x1: Float, y1: Float, x2: Float, y2: Float): Boolean {
        val path = Path().apply { moveTo(x1, y1); lineTo(x2, y2) }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 350)).build()
        return dispatchGesture(gesture, null, null)
    }

    fun back(): Boolean = performGlobalAction(GLOBAL_ACTION_BACK)
    fun home(): Boolean = performGlobalAction(GLOBAL_ACTION_HOME)
    fun recents(): Boolean = performGlobalAction(GLOBAL_ACTION_RECENTS)

    companion object {
        @JvmField @Volatile var instance: RemoteAccessibilityService? = null
        @JvmField @Volatile var lastPackage: String = ""

        @JvmStatic fun isEnabled(ctx: android.content.Context): Boolean {
            val enabled = Settings.Secure.getString(
                ctx.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES) ?: return false
            return enabled.split(':').any {
                it.contains(ctx.packageName) && it.contains("RemoteAccessibilityService")
            }
        }
    }
}
