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

# v3.4.2 professional techniques (general concepts, synthetic data only)
from candle_engine import market_structure, trendline_bias, session_quality
from datetime import datetime, timezone
check("bullish-engulfing", base()+[(104,104.5,101.5,102),(101.8,105,101.5,104.2)], "bullish_engulfing","up")
check("bearish-engulfing", base()+[(106,108.5,105.5,108),(108.2,108.5,105,105.8)], "bearish_engulfing","down")
check("bullish-pin", base()+[(101,101.6,99.8,101.4)], "bullish_pin_bar","up","safe")
check("bearish-pin", base()+[(109,110.2,108.4,108.6)], "bearish_pin_bar","down","safe")
check("doji-wait", base()+[(105,107,103,105.1)], "doji","wait","risky")
check("inside-wait", base()+[(104,108,102,106),(104.5,107,103,105.5)], "inside_bar","wait","risky")
up=[(100+i*0.25,101+i*0.25,99.5+i*0.25,100.6+i*0.25) for i in range(40)]
# add swing pullbacks so HH/HL is detectable
for i in (10,20,30): up[i]=(up[i][0],up[i][1]-1.2,up[i][2]-1.2,up[i][3]-1.0)
assert market_structure(np.array(up))[1]=="up", market_structure(np.array(up))
assert trendline_bias(np.array(up))=="up"
down=[(120-i*0.25,121-i*0.25,119.5-i*0.25,119.4-i*0.25) for i in range(40)]
for i in (10,20,30): down[i]=(down[i][0],down[i][1]+1.2,down[i][2]+1.2,down[i][3]+1.0)
assert market_structure(np.array(down))[1]=="down", market_structure(np.array(down))
assert session_quality(datetime(2026,1,1,12,tzinfo=timezone.utc))[1]==1.0
assert session_quality(datetime(2026,1,1,22,tzinfo=timezone.utc))[1]<1.0
flat=np.array([(100,100.4,99.6,100.05 if i%2 else 99.95) for i in range(40)],dtype=float)
fa=analyze_candles(flat, now_utc=datetime(2026,1,1,12,tzinfo=timezone.utc))
assert fa["signal"]=="wait" and fa["choppy"], fa
print("V342 ALL PASS")
