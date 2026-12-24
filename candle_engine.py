#!/usr/bin/env python3
"""Professional candle/indicator engine (lightweight numpy, no pandas-ta).

Fetches live public 1-minute candles (Yahoo Finance chart API, no key),
computes EMA, RSI, MACD, Stochastic, ATR, Bollinger Bands + candle counts,
support/resistance zones, liquidity sweep, fakeout, breakout+retest,
safe/risky entry, clean move, market structure (HH/HL, LH/LL), trendline,
Smart Money Concepts (BOS, MSS, FVG, orderblock, liquidity sweep,
previous-swing target),
engulfing, pin bar, hammer, shooting star, morning/evening star,
three soldiers/crows, tweezer, marubozu, spinning top, doji, inside bar,
RSI divergence, EMA crossover, confluence scoring and walk-forward backtest,
ATR volatility/choppy filter, session filter and confirmation candle,
and scores UP / DOWN / WAIT with a suggested expiry minute (1/2/3/5).
Analysis suggestion only -- no guarantee, no auto trade, no broker login.
"""
import re, time, threading
from datetime import datetime, timezone
import numpy as np
import requests

PAIR_SYMBOLS = {
    "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "USDJPY=X",
    "AUD/USD": "AUDUSD=X", "USD/CAD": "USDCAD=X", "USD/CHF": "USDCHF=X",
    "NZD/USD": "NZDUSD=X", "USD/EGP": "USDEGP=X", "USD/PKR": "USDPKR=X", "USD/INR": "USDINR=X", "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X", "USD/BDT": "USDBDT=X",
    "GOLD": "GC=F", "XAU/USD": "GC=F", "SILVER": "SI=F", "XAG/USD": "SI=F",
    "BTC/USD": "BTC-USD", "ETH/USD": "ETH-USD", "BTC": "BTC-USD", "ETH": "ETH-USD",
    "DXY": "DX-Y.NYB", "USD INDEX": "DX-Y.NYB",
}
_CACHE = {}  # symbol -> (at, candles)
_ANALYSIS_CACHE = {}  # pair -> (at, analysis dict)
_BACKTEST_CACHE = {}  # (pair, expiry) -> (at, backtest dict)
_PREFETCH_STARTED = False
PREFETCH_PAIRS = ["EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "XAU/USD", "BTC/USD"]

def detect_pair(text):
    raw = str(text or ""); t = raw.upper()
    # Explicit Pair line wins; Quotex often shows EURUSD / EUR/USD OTC.
    for cand in [t] + [ln.upper() for ln in raw.splitlines() if "PAIR" in ln.upper()]:
        m = re.search(r"\b([A-Z]{3})\s*[/_-]?\s*([A-Z]{3})\b", cand)
        if m and f"{m.group(1)}/{m.group(2)}" in PAIR_SYMBOLS:
            return f"{m.group(1)}/{m.group(2)}"
    aliases = {"EURO DOLLAR":"EUR/USD","POUND DOLLAR":"GBP/USD","DOLLAR YEN":"USD/JPY",
               "AUSSIE DOLLAR":"AUD/USD","DOLLAR CAD":"USD/CAD","DOLLAR FRANC":"USD/CHF"}
    for k,v in aliases.items():
        if k in t: return v
    if "XAU" in t or "GOLD" in t or "সোনা" in raw: return "XAU/USD"
    if "XAG" in t or "SILVER" in t or "রূপা" in raw: return "XAG/USD"
    if "BTC" in t or "BITCOIN" in t: return "BTC/USD"
    if "ETH" in t or "ETHEREUM" in t: return "ETH/USD"
    if "DXY" in t or "USD INDEX" in t or "DOLLAR INDEX" in t: return "DXY"
    return None

def fetch_candles(pair, interval="1m", rng="1d"):
    symbol = PAIR_SYMBOLS.get(pair)
    if not symbol: return None
    now = time.time()
    hit = _CACHE.get(symbol)
    if hit and now - hit[0] < 8: return hit[1]
    r = requests.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={"interval": interval, "range": rng}, timeout=6,
        headers={"User-Agent": "Mozilla/5.0 PersonalAssistant/3.4"})
    try:
        r.raise_for_status()
    except Exception:
        if hit and now - hit[0] < 180: return hit[1]  # stale fallback, never block signal
        raise
    result = r.json()["chart"]["result"][0]
    q = result["indicators"]["quote"][0]
    rows = []
    vols = q.get("volume") or [0]*len(q["close"])
    for o, h, l, c, v in zip(q["open"], q["high"], q["low"], q["close"], vols):
        if None in (o, h, l, c): continue
        rows.append((float(o), float(h), float(l), float(c), float(v or 0)))
    if len(rows) < 30: return None
    candles = np.array(rows[-240:], dtype=float)
    _CACHE[symbol] = (now, candles)
    return candles

def ema(x, n):
    if len(x) < n: return float(x[-1])
    k = 2.0 / (n + 1)
    v = float(np.mean(x[:n]))
    for p in x[n:]: v = float(p) * k + v * (1 - k)
    return v

def rsi(close, n=14):
    d = np.diff(close[-(n + 15):])
    gain = np.where(d > 0, d, 0.0); loss = np.where(d < 0, -d, 0.0)
    ag = gain[-n:].mean(); al = loss[-n:].mean()
    if al == 0: return 100.0
    return float(100 - 100 / (1 + ag / al))

def macd_hist(close):
    def series(x, n):
        k = 2.0 / (n + 1); out = [float(x[0])]
        for p in x[1:]: out.append(float(p) * k + out[-1] * (1 - k))
        return np.array(out)
    macd = series(close, 12) - series(close, 26)
    sig = series(macd, 9)
    return float(macd[-1] - sig[-1]), float(macd[-1])

def stochastic(candles, n=14):
    h = candles[-n:, 1].max(); l = candles[-n:, 2].min(); c = candles[-1, 3]
    return float(50 if h == l else (c - l) / (h - l) * 100)

def atr(candles, n=14):
    h, l, pc = candles[1:, 1], candles[1:, 2], candles[:-1, 3]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    if float(tr[-n:].mean()) == 0: tr = np.abs(np.diff(candles[:, 3]))
    return float(tr[-n:].mean())

def bollinger(close, n=20):
    w = close[-n:]; mid = w.mean(); sd = w.std()
    return float(mid), float(mid + 2 * sd), float(mid - 2 * sd)


def _swing_points(c, left=2, right=2):
    highs=[]; lows=[]
    for i in range(left, len(c)-right):
        if c[i,1] >= c[i-left:i,1].max() and c[i,1] >= c[i+1:i+right+1,1].max(): highs.append((i,float(c[i,1])))
        if c[i,2] <= c[i-left:i,2].min() and c[i,2] <= c[i+1:i+right+1,2].min(): lows.append((i,float(c[i,2])))
    return highs,lows

def market_structure(candles):
    c=np.asarray(candles,dtype=float); highs,lows=_swing_points(c[-50:])
    if len(highs)>=2 and len(lows)>=2:
        hh=highs[-1][1]>highs[-2][1]; hl=lows[-1][1]>lows[-2][1]
        lh=highs[-1][1]<highs[-2][1]; ll=lows[-1][1]<lows[-2][1]
        if hh and hl: return "HH/HL","up"
        if lh and ll: return "LH/LL","down"
    # Fallback for steady trends with few textbook swings: compare thirds.
    if len(c)>=30:
        a,b,d=c[:len(c)//3],c[len(c)//3:2*len(c)//3],c[2*len(c)//3:]
        if d[:,1].max()>b[:,1].max()>a[:,1].max() and d[:,2].min()>b[:,2].min(): return "HH/HL","up"
        if d[:,1].max()<b[:,1].max() and d[:,2].min()<b[:,2].min()<a[:,2].min(): return "LH/LL","down"
    return "range","wait"

def trendline_bias(candles):
    c=np.asarray(candles,dtype=float)[-30:]; x=np.arange(len(c),dtype=float)
    hs=float(np.polyfit(x,c[:,1],1)[0]); ls=float(np.polyfit(x,c[:,2],1)[0])
    a=max(atr(c),1e-9)
    if hs>a*0.015 and ls>a*0.015: return "up"
    if hs<-a*0.015 and ls<-a*0.015: return "down"
    return "wait"

def rsi_series(close,n=14):
    out=[]
    for i in range(len(close)):
        out.append(rsi(close[:i+1],n) if i>=n else 50.0)
    return np.array(out)

def rsi_divergence(candles):
    c=np.asarray(candles,dtype=float)[-40:]; rs=rsi_series(c[:,3])
    highs,lows=_swing_points(c)
    if len(highs)>=2:
        (i1,h1),(i2,h2)=highs[-2],highs[-1]
        if h2>h1 and rs[i2]<rs[i1]-2: return "bearish"
    if len(lows)>=2:
        (i1,l1),(i2,l2)=lows[-2],lows[-1]
        if l2<l1 and rs[i2]>rs[i1]+2: return "bullish"
    return "none"

def ema_crossover(close):
    def series(x,n):
        k=2/(n+1); out=[float(x[0])]
        for v in x[1:]: out.append(float(v)*k+out[-1]*(1-k))
        return np.array(out)
    d=series(close,9)-series(close,21)
    if len(d)>=3 and d[-3]<=0 and d[-1]>0: return "bullish"
    if len(d)>=3 and d[-3]>=0 and d[-1]<0: return "bearish"
    return "none"

def detect_smc(candles):
    """Smart Money Concepts on OHLC array (general textbook concepts).

    BOS  = close breaks the previous swing high/low (continuation).
    MSS  = that break goes against the prior structure (shift/reversal).
    FVG  = 3-candle fair value gap (imbalance) still unfilled, price near it.
    Orderblock = last opposite candle before a displacement that broke the
                 prior range; active while price retests/holds the zone.
    Liquidity sweep = wick beyond a swing level, close back inside.
    Target = nearest previous swing high (up) / swing low (down).
    Returns events with a net direction/strength for confluence scoring.
    Analysis only -- no guarantee.
    """
    c = np.asarray(candles, dtype=float)
    out = {"events": [], "direction": "wait", "strength": 0.0,
           "bos": None, "mss": None, "fvg": None, "orderblock": None,
           "liquidity_sweep": None, "target": None, "target_kind": None,
           "reason_bn": "SMC setup পরিষ্কার নয়"}
    if len(c) < 24:
        return out
    a = max(atr(c), 1e-9)
    price = float(c[-1, 3])
    highs, lows = _swing_points(c)
    # Swing levels confirmed at least 3 candles ago (no look-ahead repaint).
    old_highs = [(i, v) for i, v in highs if i <= len(c) - 4]
    old_lows = [(i, v) for i, v in lows if i <= len(c) - 4]
    weights = {"mss": 0.9, "bos": 0.6, "orderblock": 0.55,
               "liquidity_sweep": 0.6, "fvg": 0.45}
    score = 0.0

    def add(kind, direction, detail):
        nonlocal score
        out["events"].append({"type": kind, "direction": direction, **detail})
        score += weights[kind] if direction == "up" else -weights[kind]

    # --- BOS / MSS: a recent close through the previous swing level ---
    prior_dir = market_structure(c[:-4])[1] if len(c) > 34 else "wait"
    bos_dir = None
    if old_highs:
        lvl = old_highs[-1][1]
        if price > lvl and float(c[-4, 3]) <= lvl + a * 0.1:
            bos_dir = "up"; out["bos"] = {"direction": "up", "level": round(lvl, 6)}
    if bos_dir is None and old_lows:
        lvl = old_lows[-1][1]
        if price < lvl and float(c[-4, 3]) >= lvl - a * 0.1:
            bos_dir = "down"; out["bos"] = {"direction": "down", "level": round(lvl, 6)}
    if bos_dir:
        if prior_dir in ("up", "down") and prior_dir != bos_dir:
            out["mss"] = dict(out["bos"])
            add("mss", bos_dir, {"level": out["bos"]["level"]})
        else:
            add("bos", bos_dir, {"level": out["bos"]["level"]})

    # --- Liquidity sweep of the latest swing level ---
    last = c[-1]; o, h, l, cl = [float(x) for x in last[:4]]
    body = abs(cl - o)
    if old_lows and l < old_lows[-1][1] - a * 0.05 and cl > old_lows[-1][1] \
            and (min(o, cl) - l) > max(body * 1.1, a * 0.3):
        out["liquidity_sweep"] = {"direction": "up", "level": round(old_lows[-1][1], 6)}
        add("liquidity_sweep", "up", {"level": out["liquidity_sweep"]["level"]})
    elif old_highs and h > old_highs[-1][1] + a * 0.05 and cl < old_highs[-1][1] \
            and (h - max(o, cl)) > max(body * 1.1, a * 0.3):
        out["liquidity_sweep"] = {"direction": "down", "level": round(old_highs[-1][1], 6)}
        add("liquidity_sweep", "down", {"level": out["liquidity_sweep"]["level"]})

    # --- FVG: latest unfilled 3-candle imbalance, price inside/near it ---
    for i in range(len(c) - 1, max(len(c) - 14, 2) - 1, -1):
        gap_lo_b, gap_hi_b = float(c[i - 2, 1]), float(c[i, 2])   # bullish gap
        gap_lo_s, gap_hi_s = float(c[i, 1]), float(c[i - 2, 2])   # bearish gap
        if gap_hi_b - gap_lo_b > a * 0.15 and not np.any(c[i + 1:, 2] <= gap_lo_b) \
                and gap_lo_b - a * 0.6 <= price <= gap_hi_b + a * 1.2:
            out["fvg"] = {"direction": "up", "zone": [round(gap_lo_b, 6), round(gap_hi_b, 6)]}
            add("fvg", "up", {"zone": out["fvg"]["zone"]}); break
        if gap_hi_s - gap_lo_s > a * 0.15 and not np.any(c[i + 1:, 1] >= gap_hi_s) \
                and gap_lo_s - a * 1.2 <= price <= gap_hi_s + a * 0.6:
            out["fvg"] = {"direction": "down", "zone": [round(gap_lo_s, 6), round(gap_hi_s, 6)]}
            add("fvg", "down", {"zone": out["fvg"]["zone"]}); break

    # --- Orderblock: opposite candle before a displacement break ---
    for j in range(len(c) - 1, max(len(c) - 16, 9) - 1, -1):
        jo, jh, jl, jc = [float(x) for x in c[j][:4]]
        if abs(jc - jo) < a * 1.1:
            continue
        prior_hi = float(c[j - 8:j, 1].max()); prior_lo = float(c[j - 8:j, 2].min())
        if jc > jo and jc > prior_hi:  # bullish displacement
            for k in range(j - 1, max(j - 4, 0) - 1, -1):
                if c[k, 3] < c[k, 0]:  # last down candle = bullish OB
                    zlo, zhi = float(c[k, 2]), float(c[k, 1])
                    if price > zlo and l <= zhi + a * 0.8:
                        out["orderblock"] = {"direction": "up",
                                             "zone": [round(zlo, 6), round(zhi, 6)]}
                        add("orderblock", "up", {"zone": out["orderblock"]["zone"]})
                    break
            if out["orderblock"]:
                break
        elif jc < jo and jc < prior_lo:  # bearish displacement
            for k in range(j - 1, max(j - 4, 0) - 1, -1):
                if c[k, 3] > c[k, 0]:  # last up candle = bearish OB
                    zlo, zhi = float(c[k, 2]), float(c[k, 1])
                    if price < zhi and h >= zlo - a * 0.8:
                        out["orderblock"] = {"direction": "down",
                                             "zone": [round(zlo, 6), round(zhi, 6)]}
                        add("orderblock", "down", {"zone": out["orderblock"]["zone"]})
                    break
            if out["orderblock"]:
                break

    # --- Target: nearest previous swing in the net direction ---
    out["strength"] = round(float(score), 2)
    out["direction"] = "up" if score >= 0.45 else "down" if score <= -0.45 else "wait"
    if out["direction"] == "up":
        above = [v for _, v in highs if v > price]
        if above:
            out["target"] = round(min(above), 6); out["target_kind"] = "previous swing high"
        elif out["bos"]:
            out["target_kind"] = "new high (আগের swing পার হয়েছে)"
    elif out["direction"] == "down":
        below = [v for _, v in lows if v < price]
        if below:
            out["target"] = round(max(below), 6); out["target_kind"] = "previous swing low"
        elif out["bos"]:
            out["target_kind"] = "new low (আগের swing পার হয়েছে)"
    names = {"bos": "BOS (structure ভেঙেছে)", "mss": "MSS (structure বদলেছে)",
             "fvg": "FVG (fair value gap)", "orderblock": "Orderblock zone",
             "liquidity_sweep": "Liquidity sweep"}
    if out["events"]:
        out["reason_bn"] = "SMC: " + ", ".join(
            names[e["type"]] + (" উপরে" if e["direction"] == "up" else " নিচে")
            for e in out["events"])
        if out["target_kind"]:
            out["reason_bn"] += f"। Target: {out['target_kind']}"
    return out

def session_quality(now_utc=None):
    now=now_utc or datetime.now(timezone.utc); h=now.hour
    if 7<=h<16: return "ভালো session (London/New York)",1.0
    if 0<=h<7: return "Asian session, গতি কম হতে পারে",0.85
    return "কম liquidity session, সাবধান",0.7

def detect_patterns(candles):
    """Expert candle techniques on OHLC array.

    Zones come from the prior range (excluding the last 6 candles) so the
    current move is judged against an older support/resistance area.
    Returns pattern/direction/entry_quality with a short Bengali reason.
    """
    c = np.asarray(candles, dtype=float)
    if len(c) < 20:
        return {"pattern": "none", "direction": "wait", "entry_quality": "normal",
                "support_zone": None, "resistance_zone": None,
                "reason_bn": "ক্যান্ডেল কম, কৌশল পরিষ্কার নয়"}
    a = max(atr(c), 1e-9)
    prior = c[-36:-6] if len(c) >= 36 else c[:-6]
    support = float(prior[:, 2].min()); resistance = float(prior[:, 1].max())
    zone = min(max(a * 0.35, (resistance - support) * 0.03, 1e-9),
               max((resistance - support) * 0.06, 1e-9))
    last = c[-1]; o, h, l, cl = [float(x) for x in last[:4]]
    body = abs(cl - o); upper = h - max(o, cl); lower = min(o, cl) - l
    tol = zone * 0.5
    out = {"pattern": "none", "direction": "wait", "entry_quality": "normal",
           "support_zone": [round(support - zone, 6), round(support + zone, 6)],
           "resistance_zone": [round(resistance - zone, 6), round(resistance + zone, 6)],
           "reason_bn": "পরিষ্কার কৌশল দেখা যায়নি", "structure": market_structure(c)[0],
           "structure_direction": market_structure(c)[1], "trendline": trendline_bias(c),
           "divergence": rsi_divergence(c), "ema_cross": ema_crossover(c[:,3]),
           "confirmation": "none", "volatility": "normal"}

    # Breakout + retest (safe entry): price closed beyond a zone, came back
    # to the area, and held it. Checked first: it is the safest setup.
    recent = c[-6:]
    if np.any(recent[:-1, 3] > resistance + tol) and l <= resistance + zone and cl > resistance + tol:
        out.update(pattern="breakout_retest", direction="up", entry_quality="safe",
                   reason_bn="Resistance ভেঙে দাম আবার ওই জায়গায় এসে ধরে রেখেছে (retest)")
        return out
    if np.any(recent[:-1, 3] < support - tol) and h >= support - zone and cl < support - tol:
        out.update(pattern="breakout_retest", direction="down", entry_quality="safe",
                   reason_bn="Support ভেঙে দাম আবার ওই জায়গায় এসে ধরে রেখেছে (retest)")
        return out

    # Fakeout: a recent close went beyond the zone, then price closed back
    # inside the range -> trapped breakout traders, move reverses.
    if np.any(recent[:-1, 3] > resistance + tol) and cl < resistance - tol:
        out.update(pattern="fakeout", direction="down", entry_quality="safe",
                   reason_bn="Resistance-এর উপরে গিয়ে দাম আবার ভিতরে ফিরেছে (fakeout)")
        return out
    if np.any(recent[:-1, 3] < support - tol) and cl > support + tol:
        out.update(pattern="fakeout", direction="up", entry_quality="safe",
                   reason_bn="Support-এর নিচে গিয়ে দাম আবার ভিতরে ফিরেছে (fakeout)")
        return out

    # Liquidity sweep: long wick takes stops beyond the zone, close back inside.
    if l < support - tol and cl > support and lower > max(body * 1.1, a * 0.35):
        out.update(pattern="liquidity_sweep", direction="up", entry_quality="safe",
                   reason_bn="Support-এর নিচে লম্বা wick দিয়ে দাম উপরে ফিরেছে (liquidity sweep)")
        return out
    if h > resistance + tol and cl < resistance and upper > max(body * 1.1, a * 0.35):
        out.update(pattern="liquidity_sweep", direction="down", entry_quality="safe",
                   reason_bn="Resistance-এর উপরে লম্বা wick দিয়ে দাম নিচে ফিরেছে (liquidity sweep)")
        return out


    # Confirmation-based candlestick patterns. A setup without a confirming
    # close is not traded: doji/inside bar in a range means wait.
    prev = c[-2]; po,ph,pl,pc = [float(x) for x in prev[:4]]
    rng_last = max(h-l,1e-9)
    if body <= rng_last*0.1 and upper>=body*1.5 and lower>=body*1.5:
        out.update(pattern="doji", direction="wait", entry_quality="risky", confirmation="none",
                   reason_bn="Doji: ক্রেতা-বিক্রেতা সমান, confirmation ছাড়া entry নয়")
        return out
    if h <= ph and l >= pl and body <= rng_last*0.65:
        out.update(pattern="inside_bar", direction="wait", entry_quality="risky", confirmation="none",
                   reason_bn="Inside bar: breakout ও confirmation candle ছাড়া অপেক্ষা")
        return out
    # Bullish/bearish engulfing with close confirmation, stronger at zones.
    if pc < po and cl > o and cl >= po and o <= pc and body >= abs(pc-po)*0.9:
        near = l <= support + zone*2
        out.update(pattern="bullish_engulfing", direction="up",
                   entry_quality="safe" if near else "normal", confirmation="close",
                   reason_bn="Bullish engulfing confirmation candle" + (" support-এর কাছে" if near else ""))
        return out
    if pc > po and cl < o and cl <= po and o >= pc and body >= abs(pc-po)*0.9:
        near = h >= resistance - zone*2
        out.update(pattern="bearish_engulfing", direction="down",
                   entry_quality="safe" if near else "normal", confirmation="close",
                   reason_bn="Bearish engulfing confirmation candle" + (" resistance-এর কাছে" if near else ""))
        return out
    # Pin bar / rejection at a zone.
    if lower >= max(body*2.2, rng_last*0.55) and cl > o and support-zone*2 <= l <= support + zone*1.5:
        out.update(pattern="bullish_pin_bar", direction="up", entry_quality="safe", confirmation="close",
                   reason_bn="Support-এ bullish pin bar, লম্বা নিচের wick rejection")
        return out
    if upper >= max(body*2.2, rng_last*0.55) and cl < o and resistance-zone*1.5 <= h <= resistance+zone*2:
        out.update(pattern="bearish_pin_bar", direction="down", entry_quality="safe", confirmation="close",
                   reason_bn="Resistance-এ bearish pin bar, লম্বা উপরের wick rejection")
        return out


    # Classic candlestick patterns (general textbook concepts).
    c3 = c[-3:]
    def _body(x): return abs(float(x[3]-x[0]))
    def _range(x): return max(float(x[1]-x[2]),1e-9)
    # Three white soldiers / three black crows: three strong same-direction
    # bodies with progressive closes and small rejection wicks.
    if all(x[3]>x[0] and _body(x)>=_range(x)*0.55 for x in c3) and c3[2,3]>c3[1,3]>c3[0,3]:
        risky = cl >= resistance - zone
        out.update(pattern="three_white_soldiers", direction="up",
                   entry_quality="risky" if risky else "safe", confirmation="close",
                   reason_bn="Three white soldiers: পরপর ৩টি শক্ত সবুজ ক্যান্ডেল"+(", resistance কাছে ঝুঁকি" if risky else ""))
        return out
    if all(x[3]<x[0] and _body(x)>=_range(x)*0.55 for x in c3) and c3[2,3]<c3[1,3]<c3[0,3]:
        risky = cl <= support + zone
        out.update(pattern="three_black_crows", direction="down",
                   entry_quality="risky" if risky else "safe", confirmation="close",
                   reason_bn="Three black crows: পরপর ৩টি শক্ত লাল ক্যান্ডেল"+(", support কাছে ঝুঁকি" if risky else ""))
        return out
    # Morning / evening star: strong candle, small indecision candle, then
    # strong confirmation closing back into the first body.
    a1,a2 = c[-3], c[-2]
    if a1[3]<a1[0] and _body(a1)>=_range(a1)*0.55 and _body(a2)<=_range(a2)*0.35 and cl>o and cl>=(float(a1[0])+float(a1[3]))/2:
        out.update(pattern="morning_star", direction="up", entry_quality="safe", confirmation="close",
                   reason_bn="Morning star: নিচে ছোট ক্যান্ডেলের পর শক্ত সবুজ confirmation")
        return out
    if a1[3]>a1[0] and _body(a1)>=_range(a1)*0.55 and _body(a2)<=_range(a2)*0.35 and cl<o and cl<=(float(a1[0])+float(a1[3]))/2:
        out.update(pattern="evening_star", direction="down", entry_quality="safe", confirmation="close",
                   reason_bn="Evening star: উপরে ছোট ক্যান্ডেলের পর শক্ত লাল confirmation")
        return out
    # Tweezer bottom/top: two nearly equal lows/highs with rejection.
    if abs(l-pl) <= max(zone*0.6,a*0.12) and l <= support+zone*1.5 and cl>o:
        out.update(pattern="tweezer_bottom", direction="up", entry_quality="safe", confirmation="close",
                   reason_bn="Tweezer bottom: দুইবার একই support থেকে দাম ফিরেছে")
        return out
    if abs(h-ph) <= max(zone*0.6,a*0.12) and h >= resistance-zone*1.5 and cl<o:
        out.update(pattern="tweezer_top", direction="down", entry_quality="safe", confirmation="close",
                   reason_bn="Tweezer top: দুইবার একই resistance থেকে দাম ফিরেছে")
        return out
    # Hammer after a fall / shooting star after a rise (trend context matters).
    prior_slope = float(c[-8,3]-c[-16,3]) if len(c)>=16 else 0.0
    if prior_slope < -a*0.5 and lower>=max(body*2.0,rng_last*0.5) and upper<=rng_last*0.2 and cl>=o:
        out.update(pattern="hammer", direction="up", entry_quality="safe", confirmation="close",
                   reason_bn="Hammer: পতনের পর লম্বা নিচের wick, ক্রেতারা ফিরেছে")
        return out
    if prior_slope > a*0.5 and upper>=max(body*2.0,rng_last*0.5) and lower<=rng_last*0.2 and cl<=o:
        out.update(pattern="shooting_star", direction="down", entry_quality="safe", confirmation="close",
                   reason_bn="Shooting star: ওঠার পর লম্বা উপরের wick, বিক্রেতারা ফিরেছে")
        return out
    # Marubozu: almost no wicks, one side fully in control.
    if body >= rng_last*0.88:
        direction = "up" if cl>o else "down"
        risky = (direction=="up" and cl>=resistance-zone) or (direction=="down" and cl<=support+zone)
        out.update(pattern="marubozu", direction=direction,
                   entry_quality="risky" if risky else "safe", confirmation="close",
                   reason_bn=("Bullish" if direction=="up" else "Bearish")+" marubozu: wick প্রায় নাই, একদিকের শক্তি বেশি"+(", কিন্তু জায়গার কাছে ঝুঁকি" if risky else ""))
        return out
    # Spinning top: indecision, wait for confirmation.
    if body <= rng_last*0.3 and upper>=body*0.8 and lower>=body*0.8 :
        out.update(pattern="spinning_top", direction="wait", entry_quality="risky", confirmation="none",
                   reason_bn="Spinning top: সিদ্ধান্তহীন ক্যান্ডেল, confirmation ছাড়া অপেক্ষা")
        return out

    # Clean move: last 5 closes mostly one way, bodies dominate wicks.
    last5 = c[-5:]; bodies = np.abs(last5[:, 3] - last5[:, 0])
    wicks = (last5[:, 1] - last5[:, 2]) - bodies
    ups = int(np.sum(last5[:, 3] > last5[:, 0])); downs = int(np.sum(last5[:, 3] < last5[:, 0]))
    clean = float(bodies.mean()) > float(np.maximum(wicks, 0).mean()) * 1.2
    if clean and ups >= 4 and cl > float(last5[0, 3]):
        # Chasing into resistance is risky even in a clean up move.
        risky = cl >= resistance - zone
        out.update(pattern="clean_bullish", direction="up",
                   entry_quality="risky" if risky else "safe",
                   reason_bn="পরিষ্কার bullish move" + (", কিন্তু দাম resistance-এর কাছে, entry ঝুঁকির" if risky else ", body বড় ও wick ছোট"))
        return out
    if clean and downs >= 4 and cl < float(last5[0, 3]):
        risky = cl <= support + zone
        out.update(pattern="clean_bearish", direction="down",
                   entry_quality="risky" if risky else "safe",
                   reason_bn="পরিষ্কার bearish move" + (", কিন্তু দাম support-এর কাছে, entry ঝুঁকির" if risky else ", body বড় ও wick ছোট"))
        return out

    # Risky entry: price pressed into a zone with a rejection wick.
    if cl >= resistance - zone and upper > max(body, a * 0.3):
        out.update(pattern="resistance_rejection", direction="down", entry_quality="risky",
                   reason_bn="দাম resistance-এ ধাক্কা খেয়ে wick রেখেছে, আপ entry ঝুঁকির")
        return out
    if cl <= support + zone and lower > max(body, a * 0.3):
        out.update(pattern="support_rejection", direction="up", entry_quality="risky",
                   reason_bn="দাম support-এ ধাক্কা খেয়ে wick রেখেছে, ডাউন entry ঝুঁকির")
        return out
    return out


def analyze_candles(candles, now_utc=None):
    """candles: np array (open,high,low,close). Returns dict signal/minutes/score/details."""
    close = candles[:, 3]
    # Yahoo forex 1m OHLC are often all equal; colour = close vs prev close.
    diffs = np.diff(close[-16:])
    green = int(np.sum(diffs > 0)); red = int(np.sum(diffs < 0))
    e9, e21, e50 = ema(close, 9), ema(close, 21), ema(close, 50)
    r = rsi(close); hist, macd_v = macd_hist(close)
    stoch = stochastic(candles); a = atr(candles)
    mid, up_b, lo_b = bollinger(close)
    price = float(close[-1])
    support = float(candles[-30:, 2].min()); resistance = float(candles[-30:, 1].max())
    slope = float(np.polyfit(np.arange(20), close[-20:], 1)[0])
    score = 0.0; reasons = []
    if e9 > e21: score += 1.2; reasons.append("EMA9>EMA21")
    else: score -= 1.2; reasons.append("EMA9<EMA21")
    if price > e50: score += 0.6
    else: score -= 0.6
    if hist > 0: score += 1.0; reasons.append("MACD+")
    else: score -= 1.0; reasons.append("MACD-")
    if green > red + 2: score += 0.7
    elif red > green + 2: score -= 0.7
    if slope > 0: score += 0.5
    else: score -= 0.5
    # Mean-reversion guards: extreme RSI / band touch weakens trend signal.
    if r >= 72: score -= 0.7; reasons.append(f"RSI {r:.0f} বেশি")
    elif r <= 28: score += 0.7; reasons.append(f"RSI {r:.0f} কম")
    elif r > 55: score += 0.4
    elif r < 45: score -= 0.4
    if stoch >= 85: score -= 0.5
    elif stoch <= 15: score += 0.5
    if price >= up_b: score -= 0.5
    elif price <= lo_b: score += 0.5
    # Near support/resistance: bounce / rejection bias.
    rng = max(resistance - support, 1e-9)
    pos = (price - support) / rng
    if pos < 0.12: score += 0.6; reasons.append("support-এর কাছে")
    elif pos > 0.88: score -= 0.6; reasons.append("resistance-এর কাছে")
    pat = detect_patterns(candles)
    # Professional filters: structure/trendline agreement, divergence,
    # EMA crossover, ATR choppy market, volume proxy and session quality.
    if pat.get("structure_direction") == "up": score += 0.55; reasons.append("structure HH/HL")
    elif pat.get("structure_direction") == "down": score -= 0.55; reasons.append("structure LH/LL")
    if pat.get("trendline") == "up": score += 0.35; reasons.append("trendline উপরে")
    elif pat.get("trendline") == "down": score -= 0.35; reasons.append("trendline নিচে")
    if pat.get("divergence") == "bullish": score += 0.65; reasons.append("RSI bullish divergence")
    elif pat.get("divergence") == "bearish": score -= 0.65; reasons.append("RSI bearish divergence")
    if pat.get("ema_cross") == "bullish": score += 0.55; reasons.append("EMA bullish crossover")
    elif pat.get("ema_cross") == "bearish": score -= 0.55; reasons.append("EMA bearish crossover")
    # SMC confluence: BOS/MSS/FVG/orderblock/sweep net strength, capped so
    # it confirms the indicator score instead of overruling it alone.
    smc = detect_smc(candles)
    if smc["direction"] != "wait":
        score += max(-1.6, min(1.6, smc["strength"]))
        reasons.append(smc["reason_bn"])
    recent_range = float(candles[-20:,1].max()-candles[-20:,2].min())
    choppy = recent_range < a*3.2 or (abs(slope)*20 < a*0.7 and green in (6,7,8,9))
    pat["volatility"] = "choppy" if choppy else ("high" if a > recent_range*0.16 else "normal")
    if choppy:
        score *= 0.72; reasons.append("choppy market, সতর্ক")
    volume_note = "volume তথ্য নাই, range/ATR দিয়ে গতি দেখা হয়েছে"
    if candles.shape[1] > 4 and np.any(candles[-20:,4] > 0):
        v_recent=float(candles[-5:,4].mean()); v_prior=float(candles[-20:-5,4].mean() or 1)
        volume_note = "volume বেড়েছে" if v_recent>v_prior*1.25 else "volume স্বাভাবিক/কম"
        if v_recent>v_prior*1.25: score *= 1.08
    session_bn, session_factor = session_quality(now_utc)
    score *= session_factor
    if pat["pattern"] in ("doji","inside_bar","spinning_top"):
        score *= 0.68
    if pat["direction"] == "up":
        score += 1.6 if pat["entry_quality"] == "safe" else 0.7
        reasons.append(pat["reason_bn"])
    elif pat["direction"] == "down":
        score -= 1.6 if pat["entry_quality"] == "safe" else 0.7
        reasons.append(pat["reason_bn"])
    # Risky chase into a zone: damp the score so it often becomes WAIT.
    if pat["entry_quality"] == "risky" and pat["pattern"] in ("clean_bullish", "clean_bearish"):
        score *= 0.82
    # Safe pattern against the indicator trend = conflict, prefer WAIT.
    if (pat["direction"] == "up" and score < 0) or (pat["direction"] == "down" and score > 0):
        score *= 0.68
    # Fast signal: WAIT only on weak/conflicting/choppy score (damped above).
    unclear = choppy and pat["pattern"] in ("doji","inside_bar","spinning_top") and abs(green-red) <= 1 and pat["direction"] == "wait"
    # v3.6.5 decisive: WAIT only truly flat (near-zero score + unclear).
    # A weak but real lean becomes UP/DOWN with lower confidence, not a
    # repeated wait. Zero score falls back to candle colour/trend lean.
    lean = score if abs(score) >= 0.05 else (0.2 if green >= red else -0.2)
    signal = "wait" if unclear else ("up" if lean > 0 else "down")
    strength = abs(score)
    # Expiry: strong fast move -> shorter; slow clear trend -> longer.
    vol = a / price if price else 0
    if signal == "wait": minutes = 2
    elif strength >= 3.2 and vol > 0.00035: minutes = 1
    elif strength >= 2.6: minutes = 2
    elif strength >= 1.9: minutes = 3
    else: minutes = 5
    # Confluence confidence: agreement of pattern+structure+trendline+EMA+
    # divergence raises it, choppy/conflict lowers it. Capped, never 100%.
    agree = 0
    for d in (pat.get("direction"), pat.get("structure_direction"), pat.get("trendline")):
        if d == signal: agree += 1
    if (signal=="up" and pat.get("ema_cross")=="bullish") or (signal=="down" and pat.get("ema_cross")=="bearish"): agree += 1
    if (signal=="up" and pat.get("divergence")=="bullish") or (signal=="down" and pat.get("divergence")=="bearish"): agree += 1
    if smc.get("direction") == signal and signal != "wait": agree += 1
    confidence = 50 if signal=="wait" else max(54, min(85, 52 + int(strength*6) + agree*4 - (12 if choppy else 0)))
    return {
        "signal": signal, "confidence": confidence, "confluence": agree, "minutes": minutes, "score": round(float(score), 2),
        "green": green, "red": red, "price": price, "rsi": round(r, 1),
        "ema9": e9, "ema21": e21, "macd_hist": hist, "stochastic": round(stoch, 1),
        "atr": a, "support": support, "resistance": resistance,
        "trend": "উপরে" if e9 > e21 else "নিচে",
        "momentum": "শক্ত" if strength >= 2.6 else "দুর্বল" if strength < 1.4 else "মাঝারি",
        "reasons": reasons, "pattern": pat, "smc": smc, "session": session_bn,
        "volume_note": volume_note, "choppy": bool(choppy),
    }

def backtest_candles(candles, expiry=2, step=5):
    """Walk-forward check on past candles only. Past result, no guarantee."""
    c=np.asarray(candles,dtype=float); wins=losses=0
    fixed=datetime(2026,1,1,12,tzinfo=timezone.utc)
    for i in range(60, len(c)-expiry, step):
        a=analyze_candles(c[:i+1], now_utc=fixed)
        if a["signal"]=="wait": continue
        moved=float(c[i+expiry,3]-c[i,3])
        if moved==0: continue
        won=(a["signal"]=="up" and moved>0) or (a["signal"]=="down" and moved<0)
        wins += int(won); losses += int(not won)
    total=wins+losses
    return {"trades":total,"wins":wins,"losses":losses,
            "winrate":round(wins/total*100,1) if total else None,"expiry":expiry}

def analyze_pair(pair):
    now = time.time()
    hit = _ANALYSIS_CACHE.get(pair)
    if hit and now - hit[0] < 8:
        return dict(hit[1])
    candles = fetch_candles(pair)
    if candles is None:
        return dict(hit[1]) if hit and now - hit[0] < 180 else None
    out = analyze_candles(candles)
    out["pair"] = pair; out["candles"] = int(len(candles))
    expiry = out["minutes"] if out["signal"] != "wait" else 2
    bt_hit = _BACKTEST_CACHE.get((pair, expiry))
    if bt_hit and now - bt_hit[0] < 90:
        out["backtest"] = bt_hit[1]
    else:
        try:
            out["backtest"] = backtest_candles(candles, expiry=expiry)
            _BACKTEST_CACHE[(pair, expiry)] = (now, out["backtest"])
        except Exception:
            out["backtest"] = bt_hit[1] if bt_hit else None
    _ANALYSIS_CACHE[pair] = (now, out)
    return dict(out)

def prefetch_pairs():
    """Warm candle+analysis cache for common pairs so a signal is instant.
    Background only; failures are ignored, live fetch still works on demand."""
    global _PREFETCH_STARTED
    if _PREFETCH_STARTED: return False
    _PREFETCH_STARTED = True
    def loop():
        while True:
            for pair in PREFETCH_PAIRS:
                try: analyze_pair(pair)
                except Exception: pass
            time.sleep(15)
    threading.Thread(target=loop, daemon=True, name="candle-prefetch").start()
    return True

_BN = {"0":"০","1":"১","2":"২","3":"৩","4":"৪","5":"৫","6":"৬","7":"৭","8":"৮","9":"৯"}
def bn(n): return "".join(_BN.get(c, c) for c in str(n))

def format_signal(a, vision_signal=None):
    """Combine indicator score with vision signal; return (reply, voice, meta)."""
    score = a["score"]
    if vision_signal == "up": score += 0.8
    elif vision_signal == "down": score -= 0.8
    # v3.6.5: live engine already decided wait only when truly flat.
    # Vision up/down can tip a flat score; vision wait never overrides lean.
    if a.get("signal") == "wait" and vision_signal not in ("up","down"):
        signal = "wait"
    else:
        lean = score if abs(score) >= 0.05 else (0.2 if a.get("green",0) >= a.get("red",0) else -0.2)
        signal = "up" if lean > 0 else "down"
    minutes = a["minutes"] if signal != "wait" else 2
    if signal == "wait":
        first = "স্ক্রিন দেখে বলছি, চার্ট একদম পাশে চলছে, এই ক্যান্ডেলে ধরো না।"
    else:
        first = "স্ক্রিন দেখে বলছি, " + ("আপ ধরো, " if signal == "up" else "ডাউন ধরো, ") + bn(minutes) + " মিনিট।"
    pat = a.get("pattern") or {}
    entry_bn = {"safe": "নিরাপদ দিকের entry", "risky": "ঝুঁকির entry, সাবধান"}.get(
        pat.get("entry_quality"), "সাধারণ entry")
    lines = [
        first,
        f"স্ক্রিনে দেখছি: {a['pair']} লাইভ চার্ট, trend {a['trend']}, momentum {a['momentum']}।",
        f"হিসাব: {a['pair']} লাইভ ১ মিনিটের শেষ ১৫ ক্যান্ডেলে সবুজ {bn(a['green'])}, লাল {bn(a['red'])}।",
        f"Trend: {a['trend']}। Momentum: {a['momentum']}। RSI: {bn(a['rsi'])}।",
        f"কৌশল: {pat.get('reason_bn', 'পরিষ্কার কৌশল দেখা যায়নি')}। {entry_bn}।",
        f"{(a.get('smc') or {}).get('reason_bn', 'SMC setup পরিষ্কার নয়')}।",
        f"কারণ: {', '.join(a['reasons'][:3])}। Score: {bn(round(score,1))}।",
        f"Confluence: {bn(a.get('confluence',0))}টি মিল। Confidence: {bn(50 if signal=='wait' else min(85, 54 + int(abs(score)*6)))}% (নির্ভুল নয়)। Session: {a.get('session','')}।",
        "ঝুঁকি আছে, নিশ্চিত নয়। ছোট পরিমাণে করো, পরপর হারলে থামো।",
    ]
    bt=a.get("backtest")
    if bt and bt.get("trades"):
        lines.insert(-1, f"Backtest আগের ক্যান্ডেলে: {bn(bt['trades'])} trade, জয় {bn(bt['wins'])}, হার {bn(bt['losses'])}, winrate {bn(bt['winrate'])}%। আগের ফল ভবিষ্যৎ নিশ্চিত করে না।")
    meta = {"signal": signal, "confidence": 50 if signal=="wait" else min(85, 54 + int(abs(score)*6)), "backtest": bt, "minutes": minutes if signal != "wait" else None,
            "timeframe_minutes": 1, "green": a["green"], "red": a["red"],
            "pair": a["pair"], "score": round(float(score), 2), "rsi": a["rsi"],
            "pattern": pat.get("pattern"), "entry_quality": pat.get("entry_quality"),
            "structure": pat.get("structure"), "divergence": pat.get("divergence"),
            "ema_cross": pat.get("ema_cross"), "volatility": pat.get("volatility"),
            "smc": {k: (a.get("smc") or {}).get(k) for k in
                    ("direction", "strength", "events", "target", "target_kind")},
            "next_check_seconds": 12}
    return "\n".join(lines), first, meta
