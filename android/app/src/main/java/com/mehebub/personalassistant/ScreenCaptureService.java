package com.mehebub.personalassistant;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Base64;
import android.util.DisplayMetrics;
import android.view.WindowManager;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;

/**
 * Consent-based screen capture ONLY.
 * Started only after the Android system MediaProjection permission dialog is
 * approved by the user. Shows a visible foreground notification with a Stop
 * action the whole session. Captures a single frame when the user taps
 * "Screenshot Nao" / starts sharing; nothing is recorded or saved, and the
 * frame is sent to the WebView preview - it reaches the backend AI only if
 * the user then taps Analyze. No covert/background capture.
 */
public class ScreenCaptureService extends Service {
    public interface Listener {
        void onCapture(String base64Jpeg, long capturedAtMs, long frameAgeMs);
        void onStopped();
        void onError(String message);
    }

    public static Listener listener;

    /** One-shot callback for OverlayService bubble capture (v3.2.5). */
    public interface CaptureCallback {
        void onResult(String base64Jpeg, long capturedAtMs, long frameAgeMs);
        void onFail(String message);
    }
    private static CaptureCallback oneShot;

    public static void captureForOverlay(CaptureCallback cb) {
        if (instance == null) { if (cb != null) cb.onFail("Screen share chalu nai"); return; }
        oneShot = cb;
        instance.requestCapture();
    }
    private static ScreenCaptureService instance;

    private MediaProjection projection;
    private VirtualDisplay virtualDisplay;
    private ImageReader imageReader;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private boolean capturePending = false;
    // v3.6.6 continuous frame buffer: ImageReader is drained constantly by
    // a listener thread, so the 2-slot queue can never fill with stale
    // frames and stall the producer (root cause of "live frame aseni").
    private HandlerThread readerThread;
    private Handler readerHandler;
    private volatile String latestB64 = null;
    private volatile long latestFrameAtMs = 0;   // device time frame produced
    private volatile long lastFrameReceivedMs = 0;
    private volatile long lastEncodeMs = 0;
    private int capWidth = 0, capHeight = 0, capDensity = 0;
    private DisplayManager.DisplayListener displayListener;

    public static boolean isRunning() { return instance != null; }

    public static void captureNow() {
        if (instance != null) instance.requestCapture();
        else if (listener != null) listener.onError("Screen share chalu nai");
    }

    public static void stopSession(Context ctx) {
        ctx.stopService(new Intent(ctx, ScreenCaptureService.class));
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && "STOP".equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (projection != null) return START_NOT_STICKY; // token is single-use
        instance = this;
        startForegroundWithNotification();
        try {
            int resultCode = intent.getIntExtra("resultCode", 0);
            Intent data = intent.getParcelableExtra("data");
            MediaProjectionManager mpm =
                    (MediaProjectionManager) getSystemService(MEDIA_PROJECTION_SERVICE);
            projection = mpm.getMediaProjection(resultCode, data);
            projection.registerCallback(new MediaProjection.Callback() {
                @Override public void onStop() { stopSelf(); }
            }, handler);
            setupVirtualDisplay();
            // First frame shortly after start so the user sees the preview.
            handler.postDelayed(this::requestCapture, 900);
        } catch (Exception e) {
            if (listener != null) listener.onError(String.valueOf(e.getMessage()));
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private void startForegroundWithNotification() {
        String channelId = "screen_share";
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(new NotificationChannel(channelId,
                    "Screen Share", NotificationManager.IMPORTANCE_LOW));
        }
        Intent stopIntent = new Intent(this, ScreenCaptureService.class).setAction("STOP");
        PendingIntent stopPi = PendingIntent.getService(this, 1, stopIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification notification = new Notification.Builder(this, channelId)
                .setContentTitle("Personal Assistant - Screen Share chalu")
                .setContentText("Tumi permission diyecho. Bondho korte Stop chap dao.")
                .setSmallIcon(android.R.drawable.ic_menu_camera)
                .addAction(new Notification.Action.Builder(null, "Stop", stopPi).build())
                .setOngoing(true)
                .build();
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(42, notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        } else {
            startForeground(42, notification);
        }
    }

    private int[] captureSize() {
        WindowManager wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        DisplayMetrics metrics = new DisplayMetrics();
        wm.getDefaultDisplay().getRealMetrics(metrics);
        int w = metrics.widthPixels, h = metrics.heightPixels;
        // Cap long edge at 1440: faster encode/upload, text still readable.
        int longest = Math.max(w, h);
        if (longest > 1440) { float sc = 1440f / longest; w = Math.round(w * sc); h = Math.round(h * sc); }
        w = Math.max(320, w - (w % 2)); h = Math.max(320, h - (h % 2));
        return new int[]{w, h, metrics.densityDpi};
    }

    private ImageReader newReader(int w, int h) {
        ImageReader r = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 3);
        r.setOnImageAvailableListener(reader -> {
            Image image = null;
            try { image = reader.acquireLatestImage(); } catch (Exception ignored) {}
            if (image == null) return;
            try {
                long now = System.currentTimeMillis();
                lastFrameReceivedMs = now;
                long age = frameAgeMs(image);
                // Encode at most ~3x/sec unless a capture is waiting.
                if (capturePending || now - lastEncodeMs >= 350) {
                    lastEncodeMs = now;
                    latestB64 = imageToBase64Jpeg(image);
                    latestFrameAtMs = now - age;
                    if (capturePending) handler.post(this::deliverBuffered);
                }
            } catch (Exception ignored) {
            } finally { image.close(); }
        }, readerHandler);
        return r;
    }

    private void setupVirtualDisplay() {
        readerThread = new HandlerThread("pa-frame-reader");
        readerThread.start();
        readerHandler = new Handler(readerThread.getLooper());
        int[] sz = captureSize();
        capWidth = sz[0]; capHeight = sz[1]; capDensity = sz[2];
        imageReader = newReader(capWidth, capHeight);
        virtualDisplay = projection.createVirtualDisplay("PersonalAssistantScreen",
                capWidth, capHeight, capDensity,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                imageReader.getSurface(), null, handler);
        // Rotation/resize: resize VD + swap surface (projection token
        // cannot create a second VirtualDisplay on Android 14+).
        DisplayManager dm = (DisplayManager) getSystemService(DISPLAY_SERVICE);
        displayListener = new DisplayManager.DisplayListener() {
            @Override public void onDisplayAdded(int id) {}
            @Override public void onDisplayRemoved(int id) {}
            @Override public void onDisplayChanged(int id) {
                try {
                    int[] n = captureSize();
                    if (Math.abs(n[0] - capWidth) > 8 || Math.abs(n[1] - capHeight) > 8) {
                        capWidth = n[0]; capHeight = n[1]; capDensity = n[2];
                        ImageReader nr = newReader(capWidth, capHeight);
                        virtualDisplay.resize(capWidth, capHeight, capDensity);
                        virtualDisplay.setSurface(nr.getSurface());
                        ImageReader old = imageReader; imageReader = nr;
                        if (old != null) old.close();
                        latestB64 = null;
                    }
                } catch (Exception ignored) {}
            }
        };
        dm.registerDisplayListener(displayListener, handler);
    }

    private void deliverBuffered() {
        if (!capturePending || latestB64 == null) return;
        capturePending = false;
        long age = Math.max(0, System.currentTimeMillis() - latestFrameAtMs);
        deliver(latestB64, latestFrameAtMs, age);
    }

    private void requestCapture() {
        if (imageReader == null || projection == null) {
            fail("FRAME_DEAD: screen share bondho, abar chalu korte hobe");
            return;
        }
        long now = System.currentTimeMillis();
        // Fresh buffered frame (<1.5s): deliver instantly.
        if (latestB64 != null && now - latestFrameAtMs < 1500) {
            deliver(latestB64, latestFrameAtMs, now - latestFrameAtMs);
            return;
        }
        // Wait up to 3s for the listener to deliver a new frame.
        capturePending = true;
        handler.postDelayed(() -> {
            if (!capturePending) return;
            capturePending = false;
            long t = System.currentTimeMillis();
            if (latestB64 != null && t - latestFrameAtMs < 20000) {
                // Static screen: newest frame with true age; backend decides.
                deliver(latestB64, latestFrameAtMs, t - latestFrameAtMs);
            } else {
                fail("FRAME_DEAD: live frame asche na, screen share abar chalu koro");
            }
        }, 3000);
    }

    private long frameAgeMs(Image image) {
        try {
            long ageNs = SystemClock.elapsedRealtimeNanos() - image.getTimestamp();
            if (ageNs < 0 || ageNs > 86400_000_000_000L) return 0;
            return ageNs / 1_000_000L;
        } catch (Exception e) { return 0; }
    }

    private void deliver(String b64, long capturedAtMs, long frameAgeMs) {
        if (oneShot != null) {
            CaptureCallback cb = oneShot; oneShot = null;
            cb.onResult(b64, capturedAtMs, frameAgeMs);
        } else if (listener != null) listener.onCapture(b64, capturedAtMs, frameAgeMs);
    }

    private void fail(String message) {
        if (oneShot != null) { CaptureCallback cb = oneShot; oneShot = null; cb.onFail(message); }
        else if (listener != null) listener.onError(message);
    }

    private String imageToBase64Jpeg(Image image) {
        Image.Plane plane = image.getPlanes()[0];
        ByteBuffer buffer = plane.getBuffer();
        int pixelStride = plane.getPixelStride();
        int rowStride = plane.getRowStride();
        int rowPadding = rowStride - pixelStride * image.getWidth();
        Bitmap bitmap = Bitmap.createBitmap(
                image.getWidth() + rowPadding / pixelStride, image.getHeight(),
                Bitmap.Config.ARGB_8888);
        bitmap.copyPixelsFromBuffer(buffer);
        Bitmap cropped = Bitmap.createBitmap(bitmap, 0, 0, image.getWidth(), image.getHeight());
        // Scale down for fast upload / AI analysis
        int maxW = 1080;
        if (cropped.getWidth() > maxW) {
            int h = cropped.getHeight() * maxW / cropped.getWidth();
            cropped = Bitmap.createScaledBitmap(cropped, maxW, h, true);
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        cropped.compress(Bitmap.CompressFormat.JPEG, 80, out);
        return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
    }

    @Override public void onDestroy() {
        capturePending = false;
        if (oneShot != null) { CaptureCallback cb = oneShot; oneShot = null; cb.onFail("Screen share bondho hoye geche"); }
        // Bubble stays (visible) so user can restart share; auto loop waits.
        try {
            DisplayManager dm = (DisplayManager) getSystemService(DISPLAY_SERVICE);
            if (displayListener != null) dm.unregisterDisplayListener(displayListener);
        } catch (Exception ignored) {}
        try { if (virtualDisplay != null) virtualDisplay.release(); } catch (Exception ignored) {}
        try { if (readerThread != null) readerThread.quitSafely(); } catch (Exception ignored) {}
        try { if (imageReader != null) imageReader.close(); } catch (Exception ignored) {}
        try { if (projection != null) projection.stop(); } catch (Exception ignored) {}
        if (instance == this) instance = null;
        if (listener != null) listener.onStopped();
        super.onDestroy();
    }
}
