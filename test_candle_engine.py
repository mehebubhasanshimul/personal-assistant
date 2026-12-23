"""Synthetic candle tests for expert pattern detection. Run: python test_candle_engine.py"""
import numpy as np
from candle_engine import detect_patterns, analyze_candles, format_signal

def base(n=30, lo=100.0, hi=110.0):
    rows=[]
    for i in range(n):
        mid=(lo+hi)/2 + (2 if i%2 else -2)
        rows.append((mid, hi, lo, mid+0.5))
    return rows

def check(name, rows, pattern, direction, quality=None):
    p=detect_patterns(np.array(rows,dtype=float))
    ok=p["pattern"]==pattern and p["direction"]==direction and (quality is None or p["entry_quality"]==quality)
    print(("PASS" if ok else "FAIL"),name,p)
    assert ok, (name,p)

# liquidity sweep below support, long lower wick, close back inside
check("sweep-up", base()+[(103,104,98,103.5)], "liquidity_sweep","up","safe")
check("sweep-down", base()+[(107,112,106,106.5)], "liquidity_sweep","down","safe")
# fakeout: close beyond then back inside
check("fakeout-down", base()+[(109,112,108,111.5),(110,111,106,107)], "fakeout","down","safe")
check("fakeout-up", base()+[(101,102,98,98.5),(100,104,99,103)], "fakeout","up","safe")
# breakout + retest safe
check("retest-up", base()+[(109,112,108,111.5),(111,112,109.8,111.2)], "breakout_retest","up","safe")
check("retest-down", base()+[(101,102,98,98.5),(99,100.2,88+10,98.8)], "breakout_retest","down","safe")
# clean moves away from zones
rows=[(100+i*0.2,100.4+i*0.2,99.8+i*0.2,100.3+i*0.2) for i in range(30)]
rows+= [(102,103.2,101.9,103.1),(103.1,104.3,103,104.2),(104.2,105.4,104.1,105.3),
        (105.3,106.5,105.2,106.4),(106.4,107.6,106.3,107.5)]
# prior range hi ~106.2 would make last a breakout; widen prior highs
rows=[(o, max(h,112), min(l,98), c) for o,h,l,c in rows[:30]]+rows[30:]
check("clean-bullish", rows, "clean_bullish","up")
rows2=[(o, max(h,112), min(l,98), c) for o,h,l,c in
       [(107-i*0.2,107.4-i*0.2,106.8-i*0.2,107.1-i*0.2) for i in range(30)]]
rows2+= [(105,105.1,103.8,103.9),(103.9,104,102.7,102.8),(102.8,102.9,101.6,101.7),
         (101.7,101.8,100.5,100.6),(100.6,100.7,99.4,99.5)]
check("clean-bearish", rows2, "clean_bearish","down")
# analyze + format keeps voice simple, text has technique, no guarantee
a=analyze_candles(np.array(base()+[(103,104,98,103.5)],dtype=float)); a["pair"]="EUR/USD"
reply,voice,meta=format_signal(a)
print(reply); print("VOICE:",voice,meta)
assert voice in ("আপ ধরো, ১ মিনিট।","আপ ধরো, ২ মিনিট।","আপ ধরো, ৩ মিনিট।","আপ ধরো, ৫ মিনিট।",
                 "ডাউন ধরো, ১ মিনিট।","ডাউন ধরো, ২ মিনিট।","ডাউন ধরো, ৩ মিনিট।","ডাউন ধরো, ৫ মিনিট।",
                 "এখন ধরো না, অপেক্ষা করো।")
assert "কৌশল:" in reply and "নিশ্চিত নয়" in reply
print("ALL PASS")
