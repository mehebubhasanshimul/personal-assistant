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

    private void setupVirtualDisplay() {
        WindowManager wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        DisplayMetrics metrics = new DisplayMetrics();
        wm.getDefaultDisplay().getRealMetrics(metrics);
        int width = metrics.widthPixels;
        int height = metrics.heightPixels;
        int density = metrics.densityDpi;
        imageReader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2);
        virtualDisplay = projection.createVirtualDisplay("PersonalAssistantScreen",
                width, height, density,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                imageReader.getSurface(), null, handler);
    }

    private void requestCapture() {
        if (imageReader == null) {
            if (oneShot != null) { CaptureCallback cb = oneShot; oneShot = null; cb.onFail("Screen reader ready nai"); }
            else if (listener != null) listener.onError("Screen reader ready nai");
            return;
        }
        capturePending = true;
        // v3.3.0 LIVE frame only: drain every buffered/previous frame first,
        // then wait for a frame produced after this request. The newest
        // drained frame is kept only as a fallback with its real age, so the
        // backend can refuse it as stale instead of signalling on old screen.
        String fallbackB64 = null;
        long fallbackAgeMs = Long.MAX_VALUE;
        try {
            Image old;
            while ((old = imageReader.acquireLatestImage()) != null) {
                try {
                    fallbackAgeMs = frameAgeMs(old);
                    fallbackB64 = imageToBase64Jpeg(old);
                } catch (Exception ignored) {}
                old.close();
            }
        } catch (Exception ignored) {}
        final String fbB64 = fallbackB64;
        final long fbAge = fallbackAgeMs;
        final long requestAtMs = System.currentTimeMillis();
        handler.postDelayed(new Runnable() {
            int tries = 0;
            @Override public void run() {
                if (!capturePending) return;
                Image image = null;
                try { image = imageReader.acquireNextImage(); } catch (Exception ignored) {}
                if (image != null) {
                    capturePending = false;
                    try {
                        long age = frameAgeMs(image);
                        String b64 = imageToBase64Jpeg(image);
                        deliver(b64, System.currentTimeMillis(), age);
                    } catch (Exception e) {
                        fail(String.valueOf(e.getMessage()));
                    } finally { image.close(); }
                } else if (++tries < 30) {
                    handler.postDelayed(this, 100);
                } else {
                    capturePending = false;
                    // No new frame in 3s: screen is static. Use drained frame
                    // ONLY with its true age; backend stale-guard decides.
                    if (fbB64 != null) deliver(fbB64, requestAtMs, fbAge);
                    else fail("লাইভ স্ক্রিন ফ্রেম আসেনি, আবার চেষ্টা করো");
                }
            }
        }, 60);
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
        try { if (virtualDisplay != null) virtualDisplay.release(); } catch (Exception ignored) {}
        try { if (imageReader != null) imageReader.close(); } catch (Exception ignored) {}
        try { if (projection != null) projection.stop(); } catch (Exception ignored) {}
        if (instance == this) instance = null;
        if (listener != null) listener.onStopped();
        super.onDestroy();
    }
}
