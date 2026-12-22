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
import android.os.Environment;

public class MainActivity extends Activity {
    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private static final int FILE_REQ = 1001;
    private static final int SCREEN_REQ = 1002;
    private PermissionRequest pendingPerm;

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);          // localStorage chat history
        s.setAllowFileAccess(true);
        s.setMediaPlaybackRequiresUserGesture(false);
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
            @Override public void onCapture(String b64) {
                runOnUiThread(() -> web.evaluateJavascript(
                    "window.onScreenCapture && onScreenCapture('" + b64 + "','image/jpeg')", null));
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
        web.loadUrl(getString(R.string.backend_url));
    }

    /** JS bridge: screen capture starts ONLY via system consent dialog. */
    public class Bridge {
        @JavascriptInterface public void downloadApk(String url) {
            try {
                DownloadManager dm = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
                DownloadManager.Request req = new DownloadManager.Request(Uri.parse(url));
                req.setTitle("Personal Assistant update");
                req.setDescription("APK download hocche");
                req.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                req.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, "personal-assistant-update.apk");
                dm.enqueue(req);
            } catch (Exception e) {
                try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (Exception ignored) {}
            }
        }
        @JavascriptInterface public void startScreenCapture() {
            runOnUiThread(() -> {
                if (Build.VERSION.SDK_INT >= 33) {
                    requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 1003);
                }
                MediaProjectionManager mpm = (MediaProjectionManager)
                        getSystemService(MEDIA_PROJECTION_SERVICE);
                startActivityForResult(mpm.createScreenCaptureIntent(), SCREEN_REQ);
            });
        }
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
