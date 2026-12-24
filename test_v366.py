from candle_engine import detect_pair
assert detect_pair('USD / EGP (OTC)')=='USD/EGP'
assert detect_pair('EURUSD')=='EUR/USD'
src=open('app.py',encoding='utf-8').read()
assert 'APP_VERSION = "3.6.6"' in src and 'live_frame_buffer=True' in src and 'frame_dead_fallback' in src
assert 'লাইভ স্ক্রিন ফ্রেম আসেনি, আগের ছবি' not in src
sc=open('android/app/src/main/java/com/mehebub/personalassistant/ScreenCaptureService.java',encoding='utf-8').read()
for k in ['setOnImageAvailableListener','HandlerThread','latestB64','FRAME_DEAD','virtualDisplay.resize','setSurface','registerDisplayListener','maxImages' if False else 'newInstance(w, h, PixelFormat.RGBA_8888, 3)']:
    assert k in sc, k
ov=open('android/app/src/main/java/com/mehebub/personalassistant/OverlayService.kt',encoding='utf-8').read()
assert 'fetchFastSignal' in ov and 'স্ক্রিন শেয়ার বন্ধ করে আবার চালু' in ov
bg=open('android/app/build.gradle').read(); assert 'versionCode 38' in bg and "versionName '3.6.6'" in bg
idx=open('index.html',encoding='utf-8').read(); assert "APP_VERSION='3.6.6'" in idx
print('v3.6.6 PASS')
