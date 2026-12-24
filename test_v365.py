# v3.6.5 decisive signal + pair detection + no-repeat wait + in-app update
from candle_engine import detect_pair, analyze_candles, format_signal
import numpy as np
assert detect_pair('EURUSD OTC')=='EUR/USD'
assert detect_pair('Pair: GBPUSD')=='GBP/USD'
assert detect_pair('XAUUSD chart')=='XAU/USD'
assert detect_pair('chart EUR / USD 1m')=='EUR/USD'
# weak lean synthetic: slight up drift -> decisive, not wait
base=np.linspace(100,100.4,120); c=np.column_stack([base,base+0.05,base-0.05,base+0.01,np.ones(120)])
a=analyze_candles(c); print('lean',a['signal'],a['score']); assert a['signal'] in ('up','down')
r,v,m=format_signal(dict(a,pair='EUR/USD',backtest=None),vision_signal='wait')
assert 'ধরো না' not in v and 'স্ক্রিনে দেখছি' in r, (r,v)
src=open('app.py',encoding='utf-8').read()
assert 'APP_VERSION = "3.6.5"' in src and 'decisive_signal=True' in src
assert 'Trend:\\s*উপরে' in src
ov=open('android/app/src/main/java/com/mehebub/personalassistant/OverlayService.kt',encoding='utf-8').read()
assert 'repeatWait' in ov and 'pa_last_pair' in ov
ma=open('android/app/src/main/java/com/mehebub/personalassistant/MainActivity.java',encoding='utf-8').read()
assert 'downloadApkVersion' in ma and 'ACTION_DOWNLOAD_COMPLETE' in ma
idx=open('index.html',encoding='utf-8').read()
assert "APP_VERSION='3.6.5'" in idx and 'downloadApkVersion' in idx and "cache:'no-store'" in idx
bg=open('android/app/build.gradle').read(); assert 'versionCode 37' in bg and "versionName '3.6.5'" in bg
print('v3.6.5 PASS')
