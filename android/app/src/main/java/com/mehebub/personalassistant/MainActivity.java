package com.mehebub.personalassistant;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.PermissionRequest;
import android.content.pm.PackageManager;
import android.webkit.JavascriptInterface;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.app.DownloadManager;
import android.content.Context;
import android.content.BroadcastReceiver;
import android.content.IntentFilter;
import android.database.Cursor;
import android.os.Environment;
import android.provider.Settings;
import android.speech.tts.TextToSpeech;
import android.speech.tts.Voice;
import java.util.Locale;
import android.net.Uri;

public class MainActivity extends Activity implements TextToSpeech.OnInitListener {
    private TextToSpeech tts;
    private boolean ttsReady = false;
    private String pendingSpeech = null;
    private String voiceGender = "female";
    private String voiceInfo = "TTS চালু হচ্ছে…";
    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private static final int FILE_REQ = 1001;
    private static final int SCREEN_REQ = 1002;
    private PermissionRequest pendingPerm;
    private boolean pendingOverlay = false;
    private boolean pendingOverlayPermission = false;

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);          // localStorage chat history
        s.setAllowFileAccess(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowContentAccess(true);
        // Marker so bundled frontend knows it is inside the Android app
        // (bridge detection never falsely says "browser-e na").
        s.setUserAgentString(s.getUserAgentString() + " PersonalAssistantAndroid/3.6.5");
        web.setWebViewClient(new WebViewClient());
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(final PermissionRequest request) {
                // Camera/mic only when user taps LIVE CAMERA / voice in the page.
                java.util.List<String> need = new java.util.ArrayList<>();
                for (String r : request.getResources()) {
                    if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r)
                            && checkSelfPermission("android.permission.CAMERA") != PackageManager.PERMISSION_GRANTED)
                        need.add("android.permission.CAMERA");
                    if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r)
                            && checkSelfPermission("android.permission.RECORD_AUDIO") != PackageManager.PERMISSION_GRANTED)
                        need.add("android.permission.RECORD_AUDIO");
                }
                if (need.isEmpty()) { request.grant(request.getResources()); }
                else { pendingPerm = request;
                       requestPermissions(need.toArray(new String[0]), 1004); }
            }
            @Override public boolean onShowFileChooser(WebView view,
                    ValueCallback<Uri[]> callback, FileChooserParams params) {
                fileCallback = callback;
                Intent intent = params.createIntent();
                try { startActivityForResult(intent, FILE_REQ); }
                catch (Exception e) { fileCallback = null; return false; }
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "PersonalAssistant");
        ScreenCaptureService.listener = new ScreenCaptureService.Listener() {
            @Override public void onCapture(String b64, long capturedAtMs, long frameAgeMs) {
                runOnUiThread(() -> web.evaluateJavascript(
                    "window.onScreenCapture && onScreenCapture('" + b64 + "','image/jpeg',"
                    + capturedAtMs + "," + frameAgeMs + ")", null));
            }
            @Override public void onStopped() {
                runOnUiThread(() -> web.evaluateJavascript(
                    "window.onScreenCaptureStopped && onScreenCaptureStopped()", null));
            }
            @Override public void onError(String m) {
                String safe = m == null ? "" : m.replace("'", " ");
                runOnUiThread(() -> web.evaluateJavascript(
                    "window.onScreenCaptureError && onScreenCaptureError('" + safe + "')", null));
            }
        };
        // Render is ONLY backend. Frontend is bundled in APK assets/ for
        // fast startup + offline UI; API calls go to backend_url (Render).
        voiceGender = getSharedPreferences("pa", MODE_PRIVATE).getString("pa_voice_gender", "female");
        tts = new TextToSpeech(this, this);
        web.loadUrl("file:///android_asset/index.html");
    }

    @Override protected void onResume() {
        super.onResume();
        if (getIntent() != null && getIntent().getBooleanExtra("autostart_screen", false)) {
            getIntent().removeExtra("autostart_screen");
            if (web != null) web.postDelayed(() ->
                web.evaluateJavascript("window.toggleFloatingBubble && toggleFloatingBubble()", null), 600);
        }
        // User returned from HyperOS overlay settings: if permission now
        // granted, continue automatically to screen-share consent + bubble.
        if (pendingOverlayPermission) {
            pendingOverlayPermission = false;
            if (Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(this)) {
                // Bubble FIRST so user sees it immediately, then consent.
                OverlayService.start(this);
                pendingOverlay = true;
                if (ScreenCaptureService.isRunning()) {
                    pendingOverlay = false;
                } else {
                    Bridge b = new Bridge(); b.startScreenCapture();
                }
            } else if (web != null) {
                web.evaluateJavascript("window.onOverlayPermissionMissing && onOverlayPermissionMissing()", null);
            }
        }
    }

    @Override public void onInit(int status) {
        if (status == TextToSpeech.SUCCESS) {
            ttsReady = true;
            applyVoiceGender(voiceGender);
            if (pendingSpeech != null) { String t = pendingSpeech; pendingSpeech = null; speakNative(t); }
        } else voiceInfo = "TTS চালু হয়নি, সেটিংসে বাংলা ডাটা নামাও।";
    }
    private void applyVoiceGender(String gender) {
        voiceGender = "male".equals(gender) ? "male" : "female";
        getSharedPreferences("pa", MODE_PRIVATE).edit().putString("pa_voice_gender", voiceGender).apply();
        if (!ttsReady || tts == null) { voiceInfo = "TTS চালু হচ্ছে…"; return; }
        int r = tts.setLanguage(new Locale("bn", "BD"));
        if (r == TextToSpeech.LANG_MISSING_DATA || r == TextToSpeech.LANG_NOT_SUPPORTED)
            r = tts.setLanguage(new Locale("bn", "IN"));
        Voice chosen = null; int bnCount = 0;
        try {
            for (Voice voice : tts.getVoices()) {
                if (voice == null || voice.getLocale() == null) continue;
                if (!"bn".equals(voice.getLocale().getLanguage())) continue;
                bnCount++;
                String n = (voice.getName() == null ? "" : voice.getName().toLowerCase(Locale.ROOT));
                boolean femaleHint = n.contains("female") || n.contains("woman") || n.contains("girl")
                    || n.contains("bn-bd-x-bnc") || n.contains("bn-in-x-bnc") || n.contains("priya") || n.contains("ananya");
                boolean maleHint = n.contains("male") || n.contains("man") || n.contains("boy")
                    || n.contains("bn-bd-x-bnd") || n.contains("bn-in-x-bnd") || n.contains("bashkar") || n.contains("pradeep");
                if (("female".equals(voiceGender) && femaleHint) || ("male".equals(voiceGender) && maleHint)) { chosen = voice; break; }
                if (chosen == null && !femaleHint && !maleHint) chosen = voice;
            }
        } catch (Exception ignored) {}
        if (chosen != null) { try { tts.setVoice(chosen); } catch (Exception ignored) {} }
        tts.setPitch("female".equals(voiceGender) ? 1.15f : 0.75f);
        tts.setSpeechRate("female".equals(voiceGender) ? 0.94f : 0.88f);
        voiceInfo = ("female".equals(voiceGender) ? "নারী" : "পুরুষ") + " বাংলা ভয়েস, pitch "
            + ("female".equals(voiceGender) ? "1.15" : "0.75")
            + (bnCount > 0 ? ", বাংলা voice " + bnCount + "টা পাওয়া গেছে" : ", বাংলা ডাটা নাই — সেটিংস থেকে নামাও");
    }
    private void speakNative(String text) {
        if (text == null || text.trim().isEmpty()) return;
        String clean = text.replaceAll("[*#`_>]", "").trim();
        if (clean.length() > 900) clean = clean.substring(0, 900);
        if (!ttsReady || tts == null) { pendingSpeech = clean; return; }
        applyVoiceGender(voiceGender);
        tts.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "pa-main");
    }
    @Override protected void onDestroy() {
        if (tts != null) { tts.stop(); tts.shutdown(); }
        super.onDestroy();
    }

    /** JS bridge: screen capture starts ONLY via system consent dialog. */
    public class Bridge {
        @JavascriptInterface public void setVoiceGender(String gender) {
            runOnUiThread(() -> applyVoiceGender(gender));
        }
        @JavascriptInterface public void speakText(String text, String gender) {
            runOnUiThread(() -> { applyVoiceGender(gender); speakNative(text); });
        }
        @JavascriptInterface public String voiceStatus() { return voiceInfo; }
        @JavascriptInterface public void stopSpeaking() { if (tts != null) tts.stop(); }
        @JavascriptInterface public void openTtsSettings() {
            runOnUiThread(() -> {
                try { startActivity(new Intent("com.android.settings.TTS_SETTINGS")); }
                catch (Exception e) {
                    try { startActivity(new Intent(TextToSpeech.Engine.ACTION_INSTALL_TTS_DATA)); }
                    catch (Exception e2) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
                }
            });
        }
        @JavascriptInterface public void downloadApk(String url) { downloadApkVersion(url, ""); }
        @JavascriptInterface public void downloadApkVersion(String url, String version) {
            // v3.6.5: unique filename per version (no stale cached APK),
            // download-complete opens the installer for in-place update.
            // Same package + stable signing + higher versionCode means
            // Android updates in place; user only confirms Install.
            final String v = (version == null || version.trim().isEmpty()) ? "new" : version.trim();
            final String fileName = "personal-assistant-v" + v + ".apk";
            try {
                final DownloadManager dm = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
                DownloadManager.Request req = new DownloadManager.Request(Uri.parse(url));
                req.setTitle("Personal Assistant v" + v + " update");
                req.setDescription("APK download hocche, sesh hole Install asbe");
                req.setMimeType("application/vnd.android.package-archive");
                req.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                req.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, fileName);
                final long downloadId = dm.enqueue(req);
                BroadcastReceiver receiver = new BroadcastReceiver() {
                    @Override public void onReceive(Context ctx, Intent intent) {
                        long id = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1);
                        if (id != downloadId) return;
                        try { unregisterReceiver(this); } catch (Exception ignored) {}
                        try {
                            Uri apkUri = dm.getUriForDownloadedFile(downloadId);
                            if (apkUri != null) {
                                Intent install = new Intent(Intent.ACTION_VIEW);
                                install.setDataAndType(apkUri, "application/vnd.android.package-archive");
                                install.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                                startActivity(install);
                            }
                        } catch (Exception ignored) {}
                    }
                };
                if (Build.VERSION.SDK_INT >= 33) {
                    registerReceiver(receiver, new IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE), Context.RECEIVER_EXPORTED);
                } else {
                    registerReceiver(receiver, new IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE));
                }
            } catch (Exception e) {
                try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (Exception ignored) {}
            }
        }
        @JavascriptInterface public void startScreenCapture() {
            runOnUiThread(() -> {
                // NOTE: do NOT request POST_NOTIFICATIONS here. Two system
                // dialogs racing (notification + MediaProjection) made the
                // screen-share consent vanish on HyperOS, so bubble never
                // started. Notification permission is asked elsewhere.
                MediaProjectionManager mpm = (MediaProjectionManager)
                        getSystemService(MEDIA_PROJECTION_SERVICE);
                startActivityForResult(mpm.createScreenCaptureIntent(), SCREEN_REQ);
            });
        }

        // ---- v3.2 Background service (visible notification + Stop) ----
        @JavascriptInterface public void startBackground() {
            runOnUiThread(() -> {
                if (Build.VERSION.SDK_INT >= 33) {
                    requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 1003);
                }
                BackgroundService.start(MainActivity.this);
            });
        }
        @JavascriptInterface public void stopBackground() { BackgroundService.stop(MainActivity.this); }
        @JavascriptInterface public boolean isBackgroundRunning() { return BackgroundService.running; }

        // ---- v3.2 Remote control (Accessibility, Haa-confirmed only) ----
        @JavascriptInterface public boolean accessibilityEnabled() {
            return RemoteAccessibilityService.isEnabled(MainActivity.this);
        }
        @JavascriptInterface public void openAccessibilitySettings() {
            runOnUiThread(() -> {
                try { startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)); }
                catch (Exception e) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
            });
        }
        @JavascriptInterface public String remoteStatus() {
            RemoteAccessibilityService svc = RemoteAccessibilityService.instance;
            if (svc == null) return "off";
            return "on:" + RemoteAccessibilityService.lastPackage;
        }
        // confirmed=true only after user taps Haa in the app for THIS action.
        @JavascriptInterface public boolean remoteTap(float x, float y, boolean confirmed) {
            if (!confirmed) return false;
            RemoteAccessibilityService svc = RemoteAccessibilityService.instance;
            return svc != null && svc.tap(x, y);
        }
        @JavascriptInterface public boolean remoteSwipe(float x1, float y1, float x2, float y2, boolean confirmed) {
            if (!confirmed) return false;
            RemoteAccessibilityService svc = RemoteAccessibilityService.instance;
            return svc != null && svc.swipe(x1, y1, x2, y2);
        }
        @JavascriptInterface public boolean remoteBack(boolean confirmed) {
            if (!confirmed) return false;
            RemoteAccessibilityService svc = RemoteAccessibilityService.instance;
            return svc != null && svc.back();
        }
        @JavascriptInterface public boolean remoteHome(boolean confirmed) {
            if (!confirmed) return false;
            RemoteAccessibilityService svc = RemoteAccessibilityService.instance;
            return svc != null && svc.home();
        }
        @JavascriptInterface public boolean remoteRecents(boolean confirmed) {
            if (!confirmed) return false;
            RemoteAccessibilityService svc = RemoteAccessibilityService.instance;
            return svc != null && svc.recents();
        }
        @JavascriptInterface public int[] screenSize() {
            android.util.DisplayMetrics dm = getResources().getDisplayMetrics();
            return new int[]{dm.widthPixels, dm.heightPixels};
        }

        // ---- Permission helpers (user taps in system settings) ----
        @JavascriptInterface public boolean overlayGranted() {
            return Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(MainActivity.this);
        }
        @JavascriptInterface public void openOverlaySettings() {
            runOnUiThread(() -> {
                try {
                    startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:" + getPackageName())));
                } catch (Exception e) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
            });
        }
        @JavascriptInterface public void openBatterySettings() {
            runOnUiThread(() -> {
                try {
                    startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + getPackageName())));
                } catch (Exception e) {
                    try { startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)); }
                    catch (Exception e2) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
                }
            });
        }
        @JavascriptInterface public void openAutostartSettings() {
            // HyperOS/MIUI autostart screen; fallback to app settings.
            runOnUiThread(() -> {
                try {
                    Intent i = new Intent();
                    i.setComponent(new android.content.ComponentName(
                        "com.miui.securitycenter",
                        "com.miui.permcenter.autostart.AutoStartManagementActivity"));
                    startActivity(i);
                } catch (Exception e) {
                    try {
                        startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                            Uri.parse("package:" + getPackageName())));
                    } catch (Exception e2) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
                }
            });
        }
        @JavascriptInterface public void startOverlay() {
            runOnUiThread(() -> {
                if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(MainActivity.this)) {
                    pendingOverlayPermission = true;
                    openOverlaySettings(); return;
                }
                OverlayService.start(MainActivity.this);
            });
        }
        @JavascriptInterface public void setAutoScreen(boolean enabled, boolean saver) {
            OverlayService.setAuto(MainActivity.this, enabled, saver);
        }
        // v3.2.6: overlay permission granted -> screen-share consent -> bubble stays on top.
        @JavascriptInterface public void startScreenAndOverlay() {
            runOnUiThread(() -> {
                if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(MainActivity.this)) {
                    // Remember intent: onResume continues after Allow, so the
                    // user does not have to find the button again (HyperOS).
                    pendingOverlayPermission = true;
                    openOverlaySettings();
                    return;
                }
                // Bubble FIRST (visible at once), then screen-share consent.
                // Before, bubble waited for consent, so a cancelled/racing
                // consent dialog meant no bubble at all.
                OverlayService.start(MainActivity.this);
                pendingOverlay = true;
                if (ScreenCaptureService.isRunning()) {
                    pendingOverlay = false;
                } else {
                    startScreenCapture();
                }
            });
        }
        @JavascriptInterface public boolean isScreenRunning() { return ScreenCaptureService.isRunning(); }
        @JavascriptInterface public void stopOverlay() { OverlayService.stop(MainActivity.this); }
        @JavascriptInterface public boolean isOverlayRunning() { return OverlayService.running; }
        @JavascriptInterface public void captureNow() { ScreenCaptureService.captureNow(); }
        @JavascriptInterface public void stopScreenCapture() {
            ScreenCaptureService.stopSession(MainActivity.this);
        }
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == SCREEN_REQ) {
            if (resultCode == RESULT_OK && data != null) {
                Intent svc = new Intent(this, ScreenCaptureService.class);
                svc.putExtra("resultCode", resultCode);
                svc.putExtra("data", data);
                if (Build.VERSION.SDK_INT >= 26) startForegroundService(svc);
                else startService(svc);
                if (pendingOverlay) {
                    pendingOverlay = false;
                    web.postDelayed(() -> OverlayService.start(MainActivity.this), 700);
                }
            } else {
                web.evaluateJavascript(
                    "window.onScreenCaptureError && onScreenCaptureError('Permission deya hoy nai')", null);
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_REQ && fileCallback != null) {
            fileCallback.onReceiveValue(
                WebChromeClient.FileChooserParams.parseResult(resultCode, data));
            fileCallback = null;
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code == 1004 && pendingPerm != null) {
            boolean ok = results.length > 0;
            for (int r : results) if (r != PackageManager.PERMISSION_GRANTED) ok = false;
            if (ok) pendingPerm.grant(pendingPerm.getResources());
            else pendingPerm.deny();
            pendingPerm = null;
        }
    }

    @Override public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
