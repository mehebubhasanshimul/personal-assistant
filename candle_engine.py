#!/usr/bin/env python3
"""Professional candle/indicator engine (lightweight numpy, no pandas-ta).

Fetches live public 1-minute candles (Yahoo Finance chart API, no key),
computes EMA, RSI, MACD, Stochastic, ATR, Bollinger Bands + candle counts,
and scores UP / DOWN / WAIT with a suggested expiry minute (1/2/3/5).
Analysis suggestion only -- no guarantee, no auto trade, no broker login.
"""
import re, time
import numpy as np
import requests

PAIR_SYMBOLS = {
    "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "USDJPY=X",
    "AUD/USD": "AUDUSD=X", "USD/CAD": "USDCAD=X", "USD/CHF": "USDCHF=X",
    "NZD/USD": "NZDUSD=X", "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X",
    "GBP/JPY": "GBPJPY=X", "USD/BDT": "USDBDT=X",
    "GOLD": "GC=F", "XAU/USD": "GC=F", "SILVER": "SI=F", "XAG/USD": "SI=F",
    "BTC/USD": "BTC-USD", "ETH/USD": "ETH-USD", "BTC": "BTC-USD", "ETH": "ETH-USD",
    "DXY": "DX-Y.NYB", "USD INDEX": "DX-Y.NYB",
}
_CACHE = {}  # symbol -> (at, candles)

def detect_pair(text):
    t = str(text or "").upper()
    m = re.search(r"\b([A-Z]{3})/([A-Z]{3})\b", t)
    if m and f"{m.group(1)}/{m.group(2)}" in PAIR_SYMBOLS:
        return f"{m.group(1)}/{m.group(2)}"
    if "XAU" in t or "GOLD" in t or "সোনা" in str(text): return "XAU/USD"
    if "BTC" in t or "BITCOIN" in t: return "BTC/USD"
    if "ETH" in t: return "ETH/USD"
    if "DXY" in t: return "DXY"
    return None

def fetch_candles(pair, interval="1m", rng="1d"):
    symbol = PAIR_SYMBOLS.get(pair)
    if not symbol: return None
    now = time.time()
    hit = _CACHE.get(symbol)
    if hit and now - hit[0] < 25: return hit[1]
    r = requests.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={"interval": interval, "range": rng}, timeout=15,
        headers={"User-Agent": "Mozilla/5.0 PersonalAssistant/3.3"})
    r.raise_for_status()
    result = r.json()["chart"]["result"][0]
    q = result["indicators"]["quote"][0]
    rows = []
    for o, h, l, c in zip(q["open"], q["high"], q["low"], q["close"]):
        if None in (o, h, l, c): continue
        rows.append((float(o), float(h), float(l), float(c)))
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

def analyze_candles(candles):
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
    signal = "up" if score >= 1.4 else "down" if score <= -1.4 else "wait"
    strength = abs(score)
    # Expiry: strong fast move -> shorter; slow clear trend -> longer.
    vol = a / price if price else 0
    if signal == "wait": minutes = 2
    elif strength >= 3.2 and vol > 0.00035: minutes = 1
    elif strength >= 2.6: minutes = 2
    elif strength >= 1.9: minutes = 3
    else: minutes = 5
    return {
        "signal": signal, "minutes": minutes, "score": round(float(score), 2),
        "green": green, "red": red, "price": price, "rsi": round(r, 1),
        "ema9": e9, "ema21": e21, "macd_hist": hist, "stochastic": round(stoch, 1),
        "atr": a, "support": support, "resistance": resistance,
        "trend": "উপরে" if e9 > e21 else "নিচে",
        "momentum": "শক্ত" if strength >= 2.6 else "দুর্বল" if strength < 1.4 else "মাঝারি",
        "reasons": reasons,
    }

def analyze_pair(pair):
    candles = fetch_candles(pair)
    if candles is None: return None
    out = analyze_candles(candles)
    out["pair"] = pair; out["candles"] = int(len(candles))
    return out

_BN = {"0":"০","1":"১","2":"২","3":"৩","4":"৪","5":"৫","6":"৬","7":"৭","8":"৮","9":"৯"}
def bn(n): return "".join(_BN.get(c, c) for c in str(n))

def format_signal(a, vision_signal=None):
    """Combine indicator score with vision signal; return (reply, voice, meta)."""
    score = a["score"]
    if vision_signal == "up": score += 0.8
    elif vision_signal == "down": score -= 0.8
    signal = "up" if score >= 1.4 else "down" if score <= -1.4 else "wait"
    minutes = a["minutes"] if signal != "wait" else 2
    if signal == "wait":
        first = "এখন ধরো না, অপেক্ষা করো।"
    else:
        first = ("আপ ধরো, " if signal == "up" else "ডাউন ধরো, ") + bn(minutes) + " মিনিট।"
    lines = [
        first,
        f"হিসাব: {a['pair']} লাইভ ১ মিনিটের শেষ ১৫ ক্যান্ডেলে সবুজ {bn(a['green'])}, লাল {bn(a['red'])}।",
        f"Trend: {a['trend']}। Momentum: {a['momentum']}। RSI: {bn(a['rsi'])}।",
        f"কারণ: {', '.join(a['reasons'][:3])}। Score: {bn(round(score,1))}।",
        "ঝুঁকি আছে, নিশ্চিত নয়। ছোট পরিমাণে করো।",
    ]
    meta = {"signal": signal, "minutes": minutes if signal != "wait" else None,
            "timeframe_minutes": 1, "green": a["green"], "red": a["red"],
            "pair": a["pair"], "score": round(float(score), 2), "rsi": a["rsi"],
            "next_check_seconds": 63}
    return "\n".join(lines), first, meta
