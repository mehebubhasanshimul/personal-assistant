#!/usr/bin/env python3
"""Personal Assistant - AI Agent backend (Flask, Render free tier).
Tokens ONLY from config.json (gitignored) or environment variables.
Never hardcode tokens. Never ask user for password / OTP / 2FA.
Permission system: post/upload/delete/repo actions are prepared first,
executed ONLY after user says Haa / Yes / Kor. Na cancels.
"""
import base64, json, os, re, threading, time, uuid
from datetime import datetime, timezone
from flask import Flask, jsonify, request, send_from_directory
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 512 * 1024 * 1024

@app.after_request
def _cors(resp):
    # APK bundles frontend locally (file:// / appassets origin); Render is
    # backend-only, so API must accept cross-origin calls. No credentials.
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp

@app.route("/api/<path:_p>", methods=["OPTIONS"])
def _cors_preflight(_p):
    return ("", 204)

def load_config():
    cfg = {}
    p = os.path.join(BASE, "config.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f: cfg = json.load(f)
        except Exception: cfg = {}
    env_map = {
        "gemini_api_key": "GEMINI_API_KEY", "facebook_page_id": "FB_PAGE_ID",
        "facebook_page_access_token": "FB_PAGE_ACCESS_TOKEN",
        "instagram_user_id": "IG_USER_ID",
        "youtube_access_token": "YOUTUBE_ACCESS_TOKEN",
        "github_token": "GITHUB_TOKEN", "github_username": "GITHUB_USERNAME",
        "ai_base_url": "AI_BASE_URL", "ai_api_key": "AI_API_KEY",
        "ai_model": "AI_MODEL", "ai_vision_model": "AI_VISION_MODEL",
        "ai_provider": "AI_PROVIDER", "gemini_model": "GEMINI_MODEL",
    }
    for k, e in env_map.items():
        if os.environ.get(e): cfg[k] = os.environ[e]
    return cfg

CFG = load_config()
PENDING = {}          # id -> action dict (in-memory; Render disk is ephemeral)
_CHAT_CACHE = {}
LOCK = threading.Lock()

def log_action(action_type, status, detail=""):
    """Log every action with time. NEVER log tokens/secrets."""
    entry = {"time": datetime.now(timezone.utc).isoformat(),
             "action": action_type, "status": status, "detail": str(detail)[:300]}
    try:
        with open(os.path.join(BASE, "actions.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception: pass
    return entry

def prepare(action_type, payload, preview):
    aid = uuid.uuid4().hex[:12]
    with LOCK:
        PENDING[aid] = {"id": aid, "type": action_type, "payload": payload,
                        "preview": preview, "status": "waiting_permission",
                        "progress": 0, "result": None,
                        "created": datetime.now(timezone.utc).isoformat()}
    log_action(action_type, "prepared_waiting_permission", preview)
    return PENDING[aid]

ASK = "Ei kaj ta korbo? Haa / Na?"
YES = {"haa", "ha", "yes", "kor", "koro", "ok", "okay", "হ্যাঁ", "হা", "কর", "করো"}
NO = {"na", "no", "cancel", "না", "বাতিল"}

# ---------------- Gemini ----------------
SYSTEM = ("তুমি 'Personal Assistant' v3.6.5। তুমি ব্যবহারকারীর বন্ধুর মতো সহকারী। "
          "সব উত্তর পরিষ্কার, সহজ ও প্রমিত বাংলায় দাও। বাংলা হরফ ব্যবহার করো। "
          "ছোট ছোট বাক্যে বলো। কঠিন শব্দ, ভারী আঞ্চলিক ভাষা ও Banglish মেশানো কথা বলবে না। "
          "ব্যবহারকারী ইংরেজিতে লিখলেও সহজ বাংলায় উত্তর দাও, তবে কোড, নাম ও কারিগরি শব্দ ঠিক রাখো। "
          "কঠিন প্রশ্নে ধাপে ধাপে সহজ করে বোঝাও। দরকার হলে উদাহরণ দাও। "
          "কোড চাইলে পুরো চলনসই কোড ও চালানোর নিয়ম দাও। কবিতা চাইলে ছন্দ মিলিয়ে সুন্দর কবিতা দাও। "
          "কৃষি পরামর্শে ঋতু, মাটি, পানি ও সারের পরিমাণসহ সহজ ধাপ দাও। ক্ষতিকর রাসায়নিকে সতর্ক করো। "
          "তোমার ইন্টারনেট ও রিয়েল-টাইম টুল আছে: আবহাওয়া, তাজা খবর, খেলার স্কোর, সময়-তারিখ ও ওয়েব সার্চের তথ্য সরাসরি এনে উত্তর দেওয়া হয়। "
          "কখনো বলবে না যে ইন্টারনেট, ব্রাউজার বা রিয়েল-টাইম ডাটা অ্যাক্সেস নেই। লাইভ তথ্য আনতে সাময়িক সমস্যা হলে বলো আবার চেষ্টা করতে, বানানো তথ্য বলবে না। "
          "তোমার ভয়েসও আছে: অ্যাপ Android TTS দিয়ে নারী ও পুরুষ বাংলা কণ্ঠে কথা বলতে পারে। কখনো বলবে না যে গলা বা ভয়েস শোনানোর সুযোগ নেই। "
          "Facebook, Instagram, YouTube বা GitHub-এর কাজে আগে খসড়া দেখিয়ে হ্যাঁ বা না অনুমতি নিতে বলো। "
          "নিজে থেকে পোস্ট, আপলোড বা মুছে ফেলবে না। "
          "স্ক্রিন দেখতে চাইলে Screen Share চালু করে অনুমতি দিতে বলো। "
          "কোডে ভুল থাকলে Test & Fix-এ কোড দিতে বলো। "
          "Memory-তে থাকা তথ্য মনে রেখে কথা বলো। Memory-তে নেই এমন কথা বানাবে না। "
          "মাঝে মাঝে বন্ধুর মতো ছোট প্রশ্ন করো। প্রতিটি উত্তরে প্রশ্ন করবে না। "
          "Password, OTP বা 2FA কখনো চাইবে না। না জানলে সরাসরি বলো, জানো না। "
          "নিরাপত্তা নিয়ম: hacking, router বা WiFi block bypass, MAC spoofing, monitor mode, injection, "
          "অন্যের network-এ ঢোকা, password চুরি, account hack, ভুয়া document ও গোপন নজরদারি শেখাবে না। "
          "এসব চাইলে পরিষ্কার বাংলায় বলো, এটা করা যাবে না। তারপর বৈধ উপায় দাও: নিজের router হলে "
          "admin panel-এ নিজের device অনুমতি দেওয়া, ISP-কে ফোন করা, নিজের password বদলানো, "
          "শক্ত password ও WPA2 বা WPA3 ব্যবহার করা। অন্যের WiFi হলে মালিকের অনুমতি ছাড়া কিছু করবে না। "
          "নিজের device ও network নিরাপদ রাখতে খুশি মনে সাহায্য করো।")

GEMINI_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest", "gemini-2.5-flash-lite"]
APP_VERSION = "3.6.7"

FAST_MODELS = ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-3.5-flash", "gemini-flash-latest", "gemini-3.8-flash"]
def gemini_models(fast=False):
    models = []
    configured = (CFG.get("gemini_model") or "").strip()
    if configured and not fast: models.append(configured)
    for m in (FAST_MODELS if fast else GEMINI_MODELS):
        if m not in models: models.append(m)
    if configured and configured not in models: models.append(configured)
    return models

def _sanitize(msg):
    msg = str(msg or "")
    key = CFG.get("gemini_api_key") or ""
    if key: msg = msg.replace(key, "***")
    msg = re.sub(r"AIza[0-9A-Za-z_-]{10,}", "***", msg)
    return msg[:300]

def gemini_generate(contents, system=None, timeout=60, fast=False, max_tokens=4096):
    """Try configured model, then fallback chain. Header auth (key never in URL).
    Returns text or raises RuntimeError with sanitized provider message."""
    key = CFG.get("gemini_api_key")
    if not key: return None
    body = {"contents": contents,
            "generationConfig": {"temperature": 0.75, "topP": 0.95, "maxOutputTokens": max_tokens}}
    if system: body["systemInstruction"] = {"parts": [{"text": system}]}
    errors = []
    last = "unknown error"
    for model in gemini_models(fast=fast):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json=body, timeout=timeout)
        except Exception as e:
            last = f"{model}: network {type(e).__name__}"; errors.append(last); continue
        if r.status_code == 200:
            try:
                parts = r.json()["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts).strip()
                if text:
                    CFG["_gemini_model_used"] = model
                    return text
                last = f"{model}: empty reply"; errors.append(last); continue
            except Exception:
                last = f"{model}: reply parse hoilo na"; errors.append(last); continue
        # parse provider error safely
        detail = ""
        try: detail = r.json().get("error", {}).get("message", "")
        except Exception: detail = r.text[:200]
        last = _sanitize(f"{model} error {r.status_code}: {detail[:140]}"); errors.append(last)
        if r.status_code in (400, 403, 404, 429, 500, 502, 503):
            continue  # model unavailable / quota: try next model in chain
        break
    raise RuntimeError(" | ".join(errors) or last)


def build_system(memory=None, summary="", soul="", lang="bn", memory_profile=None):
    sys = SYSTEM
    if lang == "en":
        sys += " Reply in beautiful simple English (user chose English). Keep friendly brother tone."
    else:
        sys += " Reply in beautiful Bengali script (user chose Bengali), easy and clear."
    if soul == "girl":
        sys += " Tumi ekhon bon-er moto kore kotha bolcho, meyeli norom tone-e."
    facts = [str(x)[:200] for x in (memory or []) if str(x).strip()][:30]
    if facts:
        sys += "\nUser somporke mone rakha fact (phone-er memory theke): " + "; ".join(facts)
    profile = memory_profile if isinstance(memory_profile, dict) else {}
    labels = {"preferences":"পছন্দ", "likes":"ভালো লাগে", "dislikes":"ভালো লাগে না",
              "projects":"প্রজেক্ট", "goals":"লক্ষ্য", "facts":"তথ্য"}
    for key, label in labels.items():
        vals = [str(x)[:180] for x in (profile.get(key) or []) if str(x).strip()][:20]
        if vals:
            sys += f"\nদীর্ঘমেয়াদি মেমরি ({label}): " + "; ".join(vals)
    if summary and str(summary).strip():
        sys += "\nAger kothar summary: " + str(summary)[:1500]
    return sys

def style_hint(msg):
    low = msg.lower()
    if any(w in low for w in ("code", "কোড", "program", "function", "bug", "error", "python", "javascript", "html", "app বানাও", "website")):
        return " Ekhon code mode: pura working code code-block-e dao, tarpor chhoto kore bujhiye dao kivabe chalabe."
    if any(w in low for w in ("kobita", "কবিতা", "poem", "gaan", "গান লেখ")):
        return " Ekhon kobita mode: chhondo ar abeg miliye sundor Bangla kobita dao."
    if any(w in low for w in ("krishi", "কৃষি", "dhan", "ধান", "shobji", "সবজি", "shar", "সার", "khet", "ক্ষেত", "fashol", "ফসল")):
        return " Ekhon krishi mode: season onujayi practical step, poriman ar sabdhanota shoho bolo."
    if any(w in low for w in ("weather", "আবহাও", "abohawa", "brishti", "বৃষ্টি")):
        return " Weather mode: live Open-Meteo data use koro; data na pele banano forecast bolbe na."
    return ""

def gemini_chat(message, history=None, system=None):
    key = CFG.get("gemini_api_key")
    if not key:
        return ("Bhai, Gemini API key ekhono bosano nai. Render-e GEMINI_API_KEY env "
                "ba config.json-e gemini_api_key bosale ami pura chat korte parbo. "
                "GUIDE-BN.md te step deya ache.")
    contents = []
    for h in (history or [])[-30:]:
        role = "user" if h.get("role") == "user" else "model"
        if h.get("text"): contents.append({"role": role, "parts": [{"text": h["text"][:2500]}]})
    contents.append({"role": "user", "parts": [{"text": message}]})
    fast = len(message) < 220 and not style_hint(message)
    try:
        return gemini_generate(contents, system=system or SYSTEM, timeout=45 if fast else 90,
                               fast=fast, max_tokens=1200 if fast else 4096)
    except Exception as e:
        return (f"Bhai, Gemini ekhon uttor dite parlo na. {_sanitize(e)} "
                "Render-e GEMINI_API_KEY thik ache kina, ar chaile GEMINI_MODEL env diye "
                "model bosiye dekho (jemon gemini-2.5-flash).")

# ---------------- Executors (run ONLY after permission) ----------------
def need(*keys):
    missing = [k for k in keys if not CFG.get(k)]
    return missing

def exec_facebook(p):
    miss = need("facebook_page_id", "facebook_page_access_token")
    if miss: return {"ok": False, "error": f"Config nai: {', '.join(miss)} (GUIDE-BN.md dekho)"}
    pid, tok = CFG["facebook_page_id"], CFG["facebook_page_access_token"]
    try:
        if p.get("image_url"):
            r = requests.post(f"https://graph.facebook.com/v21.0/{pid}/photos", timeout=60,
                              data={"url": p["image_url"], "caption": p.get("text", ""), "access_token": tok})
        else:
            r = requests.post(f"https://graph.facebook.com/v21.0/{pid}/feed", timeout=60,
                              data={"message": p.get("text", ""), "access_token": tok})
        d = r.json()
        if r.status_code == 200 and d.get("id"):
            return {"ok": True, "message": f"Facebook post hoye gese bhai! Post ID: {d['id']}"}
        return {"ok": False, "error": f"Facebook error: {d.get('error', {}).get('message', r.status_code)}"}
    except Exception as e: return {"ok": False, "error": str(e)}

def exec_instagram(p):
    miss = need("instagram_user_id", "facebook_page_access_token")
    if miss: return {"ok": False, "error": f"Config nai: {', '.join(miss)}"}
    if not p.get("image_url"):
        return {"ok": False, "error": "Instagram post-e public image URL lagbe."}
    ig, tok = CFG["instagram_user_id"], CFG["facebook_page_access_token"]
    try:
        r = requests.post(f"https://graph.facebook.com/v21.0/{ig}/media", timeout=60,
                          data={"image_url": p["image_url"], "caption": p.get("text", ""), "access_token": tok})
        d = r.json()
        if not d.get("id"):
            return {"ok": False, "error": f"Instagram container error: {d.get('error', {}).get('message', r.status_code)}"}
        time.sleep(3)
        r2 = requests.post(f"https://graph.facebook.com/v21.0/{ig}/media_publish", timeout=60,
                           data={"creation_id": d["id"], "access_token": tok})
        d2 = r2.json()
        if d2.get("id"): return {"ok": True, "message": f"Instagram post hoye gese! ID: {d2['id']}"}
        return {"ok": False, "error": f"Instagram publish error: {d2.get('error', {}).get('message', r2.status_code)}"}
    except Exception as e: return {"ok": False, "error": str(e)}

def exec_youtube(action):
    p = action["payload"]
    miss = need("youtube_access_token")
    if miss: return {"ok": False, "error": "Config nai: youtube_access_token (GUIDE-BN.md dekho)"}
    path = p.get("file_path", "")
    if not os.path.exists(path): return {"ok": False, "error": "Video file paoa jay nai, abar upload koro."}
    tok = CFG["youtube_access_token"]
    meta = {"snippet": {"title": p.get("title", "Untitled"), "description": p.get("description", ""),
                        "categoryId": "22"},
            "status": {"privacyStatus": p.get("privacy", "unlisted")}}
    try:
        r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos",
                          params={"uploadType": "resumable", "part": "snippet,status"},
                          headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                                   "X-Upload-Content-Type": "video/*",
                                   "X-Upload-Content-Length": str(os.path.getsize(path))},
                          json=meta, timeout=60)
        if r.status_code not in (200, 201):
            return {"ok": False, "error": f"YouTube start error {r.status_code}: {r.text[:200]}"}
        session = r.headers.get("Location")
        total = os.path.getsize(path); sent = 0; chunk = 256 * 1024
        with open(path, "rb") as f:
            while True:
                data = f.read(chunk)
                if not data: break
                end = sent + len(data) - 1
                rr = requests.put(session, data=data, timeout=300, headers={
                    "Content-Length": str(len(data)),
                    "Content-Range": f"bytes {sent}-{end}/{total}"})
                sent += len(data)
                action["progress"] = int(sent * 100 / total) if total else 100
                if rr.status_code in (200, 201):
                    vid = rr.json().get("id", "")
                    return {"ok": True, "message": f"YouTube upload shesh bhai! https://youtu.be/{vid}"}
                if rr.status_code not in (308,):
                    return {"ok": False, "error": f"YouTube upload error {rr.status_code}: {rr.text[:200]}"}
        return {"ok": False, "error": "Upload shesh hoilo na, abar try koro."}
    except Exception as e: return {"ok": False, "error": str(e)}

def gh_headers():
    return {"Authorization": f"Bearer {CFG.get('github_token','')}",
            "Accept": "application/vnd.github+json"}

def gh_owner():
    if CFG.get("github_username"): return CFG["github_username"]
    r = requests.get("https://api.github.com/user", headers=gh_headers(), timeout=30)
    return r.json().get("login", "") if r.status_code == 200 else ""

def exec_github_create_repo(p):
    if need("github_token"): return {"ok": False, "error": "Config nai: github_token"}
    try:
        r = requests.post("https://api.github.com/user/repos", headers=gh_headers(), timeout=60,
                          json={"name": p["name"], "private": bool(p.get("private")),
                                "description": p.get("description", ""), "auto_init": True})
        d = r.json()
        if r.status_code == 201: return {"ok": True, "message": f"Repo banano hoise: {d.get('html_url')}"}
        return {"ok": False, "error": f"GitHub error: {d.get('message', r.status_code)}"}
    except Exception as e: return {"ok": False, "error": str(e)}

def exec_github_file(p):
    if need("github_token"): return {"ok": False, "error": "Config nai: github_token"}
    owner = p.get("owner") or gh_owner()
    if not owner: return {"ok": False, "error": "GitHub username paoa jay nai, token check koro."}
    repo, path = p["repo"], p["path"].lstrip("/")
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"
    try:
        sha = None
        g = requests.get(url, headers=gh_headers(), timeout=30)
        if g.status_code == 200: sha = g.json().get("sha")
        body = {"message": p.get("commit", f"Add {path} via Personal Assistant"),
                "content": base64.b64encode(p.get("content", "").encode()).decode()}
        if sha: body["sha"] = sha
        r = requests.put(url, headers=gh_headers(), json=body, timeout=60)
        d = r.json()
        if r.status_code in (200, 201):
            return {"ok": True, "message": f"File commit hoye gese: {d.get('content', {}).get('html_url', '')}"}
        return {"ok": False, "error": f"GitHub error: {d.get('message', r.status_code)}"}
    except Exception as e: return {"ok": False, "error": str(e)}

def exec_github_delete_file(p):
    if need("github_token"): return {"ok": False, "error": "Config nai: github_token"}
    owner = p.get("owner") or gh_owner(); repo, path = p["repo"], p["path"].lstrip("/")
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"
    try:
        g = requests.get(url, headers=gh_headers(), timeout=30)
        if g.status_code != 200: return {"ok": False, "error": "File paoa jay nai."}
        r = requests.delete(url, headers=gh_headers(), timeout=60,
                            json={"message": f"Delete {path} via Personal Assistant",
                                  "sha": g.json().get("sha")})
        if r.status_code == 200: return {"ok": True, "message": f"Delete hoye gese: {repo}/{path}"}
        return {"ok": False, "error": f"GitHub error: {r.json().get('message', r.status_code)}"}
    except Exception as e: return {"ok": False, "error": str(e)}

EXECUTORS = {"facebook_post": lambda a: exec_facebook(a["payload"]),
             "instagram_post": lambda a: exec_instagram(a["payload"]),
             "youtube_upload": exec_youtube,
             "github_create_repo": lambda a: exec_github_create_repo(a["payload"]),
             "github_file": lambda a: exec_github_file(a["payload"]),
             "github_delete_file": lambda a: exec_github_delete_file(a["payload"])}

def run_action(action):
    action["status"] = "running"
    try: result = EXECUTORS[action["type"]](action)
    except Exception as e: result = {"ok": False, "error": str(e)}
    action["result"] = result
    action["status"] = "done" if result.get("ok") else "failed"
    if result.get("ok"): action["progress"] = 100
    log_action(action["type"], action["status"], result.get("message") or result.get("error", ""))
    return result

def confirm_action(aid, answer):
    action = PENDING.get(aid)
    if not action: return {"ok": False, "reply": "Ei kaj ta khuje pailam na bhai, abar bolo."}
    a = answer.strip().lower()
    if a in NO:
        action["status"] = "cancelled"
        log_action(action["type"], "cancelled_by_user", action["preview"])
        return {"ok": True, "reply": "Thik ache bhai, cancel kore dilam. Kichu kori nai.", "action": pub(action)}
    if a in YES:
        if action["type"] == "youtube_upload":
            threading.Thread(target=run_action, args=(action,), daemon=True).start()
            return {"ok": True, "reply": "Upload shuru kore dilam bhai, progress bar-e dekho.", "action": pub(action)}
        result = run_action(action)
        return {"ok": result.get("ok", False),
                "reply": result.get("message") or ("Problem hoise: " + result.get("error", "")),
                "action": pub(action)}
    return {"ok": False, "reply": ASK, "action": pub(action)}

def pub(action):
    return {k: action[k] for k in ("id", "type", "preview", "status", "progress", "result")}

def latest_pending():
    waiting = [a for a in PENDING.values() if a["status"] == "waiting_permission"]
    return waiting[-1] if waiting else None

# ---------------- Intent detection (Bangla / Banglish) ----------------
def extract_after(msg, markers):
    low = msg.lower()
    for m in markers:
        i = low.find(m)
        if i >= 0:
            rest = msg[i + len(m):].strip(" :：-")
            if rest: return rest
    q = re.findall(r'["“](.+?)["”]', msg, re.S)
    return q[0] if q else ""

def detect_intent(msg):
    low = msg.lower()
    # GitHub list (read-only, permission lagbe na)
    if "repo" in low and any(w in low for w in ("list", "dekhao", "dekha", "কয়টা", "list koro")):
        return ("github_list", {})
    if any(w in low for w in ("repo banao", "repo banaw", "create repo", "রিপো বানাও", "repo toiri")):
        name = extract_after(msg, ["repo banao", "repo banaw", "create repo", "রিপো বানাও", "repo toiri koro"])
        name = re.sub(r"[^A-Za-z0-9._-]", "-", name.split()[0]) if name.split() else ""
        return ("github_create_repo", {"name": name})
    if "facebook" in low or "fb " in low or low.startswith("fb") or "ফেসবুক" in msg:
        if any(w in low for w in ("post", "পোস্ট")):
            text = extract_after(msg, ["post de:", "post dao:", "post:", "পোস্ট দাও:", "পোস্ট:"])
            return ("facebook_post", {"text": text})
    if "instagram" in low or "ইনস্টাগ্রাম" in msg:
        if any(w in low for w in ("post", "পোস্ট")):
            text = extract_after(msg, ["post de:", "post dao:", "post:", "পোস্ট:"])
            return ("instagram_post", {"text": text})
    if any(w in low for w in ("headline", "খবর", "khabar", "news")) and any(w in low for w in ("dekhao", "দেখাও", "bolo", "বলো", "ki", "কী", "ajker", "আজকের")):
        return ("headlines_hint", {})
    if any(w in low for w in ("screen dekho", "স্ক্রিন দেখো", "screen dekha")):
        return ("screen_hint", {})
    if any(w in low for w in ("test fix", "error thik", "এরর ঠিক", "code thik")):
        return ("testfix_hint", {})
    if any(w in low for w in ("video banao", "ভিডিও বানাও", "video studio", "ভিডিও তৈরি")):
        return ("video_hint", {})
    if "youtube" in low and any(w in low for w in ("upload", "আপলোড")):
        return ("youtube_hint", {})
    if any(w in low for w in ("delete", "মুছে", "muche")) and "github" in low:
        return ("delete_hint", {})
    return (None, {})

PREVIEWS = {
    "facebook_post": lambda p: f"Facebook Page-e post:\n{p.get('text','')}" + (f"\nImage: {p['image_url']}" if p.get("image_url") else ""),
    "instagram_post": lambda p: f"Instagram post:\n{p.get('text','')}\nImage: {p.get('image_url','')}",
    "youtube_upload": lambda p: f"YouTube upload:\nTitle: {p.get('title')}\n{p.get('description','')}",
    "github_create_repo": lambda p: f"GitHub-e notun repo: {p.get('name')}",
    "github_file": lambda p: f"GitHub file commit: {p.get('repo')}/{p.get('path')}",
    "github_delete_file": lambda p: f"DELETE GitHub file: {p.get('repo')}/{p.get('path')}",
}

# ---------------- Routes ----------------
@app.route("/")
def home(): return send_from_directory(BASE, "index.html")

@app.route("/health")
def health(): return jsonify(ok=True, app="personal-assistant", version=APP_VERSION)

@app.route("/ping")
@app.route("/api/ping")
def ping():
    """Lightweight anti-sleep ping. Fast, no AI/token work.
    App pings on open, every 10 minutes while open, and before every chat text."""
    resp = jsonify(ok=True, pong=True, app="personal-assistant", version=APP_VERSION,
                   server_time=datetime.now(timezone.utc).isoformat())
    resp.headers["Cache-Control"] = "no-store"
    return resp

@app.route("/api/version")
def api_version():
    resp = jsonify(ok=True, app="personal-assistant", version=APP_VERSION,
        apk_url="https://github.com/mehebubhasanshimul/personal-assistant/releases/download/v2.0.0/app-debug.apk",
        notes="v3.6.7: স্ক্রিন accuracy ফিক্স — vision-first, পুরনো pair ধরে ভুল signal নয়, একই মেসেজ/ভয়েস রিপিট বন্ধ, evidence ছাড়া অনুমান নয়।")
    resp.headers["Cache-Control"] = "no-store"
    return resp

@app.route("/api/status")
def status():
    return jsonify(
        ai_provider=ai_provider_name(), ai_model=CFG.get("ai_model") or CFG.get("_gemini_model_used") or (gemini_models()[0] if CFG.get("gemini_api_key") else ""),
        open_source_ai=bool(CFG.get("ai_base_url") and CFG.get("ai_model")),
        vision=bool((CFG.get("ai_base_url") and (CFG.get("ai_vision_model") or CFG.get("ai_model"))) or CFG.get("gemini_api_key")),
        registration=False, screen=True, testfix=True, video_studio=True, remote=True, background=True, overlay=True, qutex_analyze=True, dev_studio=True, smc=True, premium_ui=True, fast_signal=True, update_popup_scroll=True, realtime_data=True, advanced_memory=True, file_editor=True, voice_gender=True, social_drafts=True, universal_screen_guide=True,
        bubble_code_copy=True, realtime_fix=True, native_voice_gender=True, no_api_key_realtime=True, chat_realtime_intent=True, internet_browse=True, chat_voice_capability=True, screen_signal_v364=True, screen_signal_v365=True, screen_accuracy_v367=True, no_repeat_message=True, vision_first=True, live_frame_buffer=True, frame_dead_fallback=True, decisive_signal=True, no_repeat_wait=True, inapp_update_install=True, screen_types=["trading","code","error","app","other"], version=APP_VERSION,
        gemini=bool(CFG.get("gemini_api_key")),
        facebook=bool(CFG.get("facebook_page_id") and CFG.get("facebook_page_access_token")),
        instagram=bool(CFG.get("instagram_user_id") and CFG.get("facebook_page_access_token")),
        youtube=bool(CFG.get("youtube_access_token")),
        github=bool(CFG.get("github_token")))

@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(force=True, silent=True) or {}
    msg = (data.get("message") or "").strip()
    if not msg: return jsonify(reply="Kichu bolo bhai?")
    # Permission answer first
    pending = latest_pending()
    if pending and msg.lower() in YES | NO:
        return jsonify(confirm_action(pending["id"], msg))
    realtime = realtime_chat_reply(msg)
    if realtime:
        return jsonify(reply=realtime, realtime=True)
    intent, payload = detect_intent(msg)
    if intent == "github_list":
        if need("github_token"):
            return jsonify(reply="GitHub token bosano nai bhai. GUIDE-BN.md dekhe GITHUB_TOKEN bosao.")
        try:
            r = requests.get("https://api.github.com/user/repos", headers=gh_headers(),
                             params={"per_page": 50, "sort": "updated"}, timeout=30)
            if r.status_code != 200: return jsonify(reply=f"GitHub error: {r.json().get('message', r.status_code)}")
            names = [x["full_name"] for x in r.json()]
            return jsonify(reply="Tomar repo gula:\n" + ("\n".join("• " + n for n in names) or "Kono repo nai."))
        except Exception as e: return jsonify(reply=f"Problem: {e}")
    if intent == "headlines_hint":
        return jsonify(reply="Bhai, niche TODAY HEADLINES card-e BBC Bangla-r asol khobor ache, tap kore poro. Fake khobor ami banai na.")
    if intent == "screen_hint":
        return jsonify(reply="Screen dekhte upore SHARE SCREEN button chap dao bhai, Android permission dialog-e Allow dao, screenshot niye Analyze chaplei ami dekhe step bole dibo. Stop notification thakbe.")
    if intent == "testfix_hint":
        return jsonify(reply="Code error thik korte niche Test & Fix button-e code paste koro bhai. Safe check + AI fix + diff pabe, GitHub-e apply korte Haa/Na permission lagbe.")
    if intent == "video_hint":
        return jsonify(reply="Video Studio kholo bhai (Tools-e 🎬 Video Studio): topic dile AI script+scene+voice diye MP4 banabe, preview dekhe chaile YouTube-e upload — upload-er age Haa/Na permission lagbe.")
    if intent == "youtube_hint":
        return jsonify(reply="YouTube upload-er jonno niche YouTube button-e video file, title, description dao bhai. Preview dekhiye permission chaibo.")
    if intent == "delete_hint":
        return jsonify(reply="Delete korte hole GitHub form-e repo ar file path dao. Permission chara kichu delete korbo na.")
    if intent:
        if intent in ("facebook_post", "instagram_post") and not payload.get("text"):
            return jsonify(reply="Post-e ki likhbo bhai? Evabe bolo: Facebook e post de: tomar lekha")
        if intent == "github_create_repo" and not payload.get("name"):
            return jsonify(reply="Repo-r naam ki hobe bhai? Evabe bolo: repo banao my-new-repo")
        action = prepare(intent, payload, PREVIEWS[intent](payload))
        return jsonify(reply=f"Draft ready bhai:\n\n{action['preview']}\n\n{ASK}", action=pub(action))
    # tiny reply cache for repeated short questions (fast reply)
    import hashlib
    ckey = hashlib.sha256((msg.lower() + "|" + str(data.get("lang","bn")) + "|" +
                           ";".join(map(str, data.get("memory") or []))).encode()).hexdigest()
    hit = _CHAT_CACHE.get(ckey)
    if hit and time.time() - hit[0] < 300 and len(msg) < 120:
        return jsonify(reply=hit[1], cached=True)
    reply = ai_chat(msg, data.get("history"), memory=data.get("memory"),
                    summary=data.get("summary", ""), soul=data.get("soul", ""),
                    lang=data.get("lang", "bn"), memory_profile=data.get("memory_profile"))
    if reply and len(msg) < 120 and "error" not in reply.lower()[:60]:
        _CHAT_CACHE[ckey] = (time.time(), reply)
        if len(_CHAT_CACHE) > 60: _CHAT_CACHE.pop(next(iter(_CHAT_CACHE)))
    return jsonify(reply=reply)


# ---------------- AI Developer Studio (v3.4.0) ----------------
DEV_STACKS = {
    "html": ("HTML/CSS/JavaScript", "একটি মাত্র index.html ফাইলে সুন্দর responsive ওয়েব অ্যাপ"),
    "react": ("React", "React component, hooks ও পরিষ্কার folder structure সহ ওয়েব অ্যাপ"),
    "node": ("Node.js + Express", "Node.js Express REST API, route, validation ও error handling সহ"),
    "mongo": ("Node.js + MongoDB", "Express + MongoDB/Mongoose CRUD API, schema ও validation সহ"),
    "llm": ("LLM + Prompt Engineering", "LLM chat অ্যাপ, ভালো system prompt ও streaming-ready API সহ"),
    "rag": ("RAG", "নিজের document থেকে উত্তর দেওয়া RAG অ্যাপ: chunk, embedding, vector search ও source সহ উত্তর"),
    "agent": ("AI Agent", "tool ব্যবহার করা AI Agent: plan, tool call, memory ও permission check সহ"),
    "mcp": ("MCP", "Model Context Protocol (MCP) server: tool, resource ও নিরাপদ permission সহ"),
    "langgraph": ("LangGraph", "LangGraph workflow: node, edge, state ও human approval সহ"),
    "saas": ("SaaS", "SaaS অ্যাপ: login, dashboard, plan/limit, payment-ready structure ও admin সহ"),
}
DEV_IDEAS = {
    "html": ["বাংলা টাইপিং প্র্যাকটিস অ্যাপ", "দৈনিক খরচ হিসাবের ওয়েব অ্যাপ", "ছবি থেকে রঙ বের করার টুল"],
    "react": ["কাজের তালিকা ও reminder dashboard", "বাংলা কুইজ অ্যাপ", "আবহাওয়া ও খবর একসাথে dashboard"],
    "node": ["নোট সেভ করার REST API", "URL shortener API", "OTP ছাড়া guest ticket API"],
    "mongo": ["ছাত্রদের হাজিরা সিস্টেম", "বই ধার দেওয়ার হিসাব", "ছোট দোকানের stock হিসাব"],
    "llm": ["বাংলা পড়া বুঝিয়ে দেওয়া শিক্ষক", "CV লিখতে সাহায্য করা সহকারী", "ব্যবসার পোস্ট লেখার সহকারী"],
    "rag": ["নিজের PDF থেকে প্রশ্নের উত্তর", "কোম্পানির নিয়ম বই থেকে উত্তর", "পড়ার নোট থেকে quiz বানানো"],
    "agent": ["খবর পড়ে সারাংশ দেওয়া agent", "কাজ ভাগ করে plan বানানো agent", "GitHub repo দেখে report দেওয়া agent"],
    "mcp": ["নিজের ফাইল খোঁজার MCP tool", "হিসাব করার MCP calculator tool", "নোট সেভ করার MCP tool"],
    "langgraph": ["গবেষণা করে report লেখার workflow", "email খসড়া ও অনুমতি workflow", "code লিখে test করার workflow"],
    "saas": ["ছোট ব্যবসার invoice SaaS", "কোর্স বিক্রির SaaS", "appointment booking SaaS"],
}
DEV_TEMPLATES = {
    "html": "<!doctype html>\n<html lang=\"bn\"><head><meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n<title>আমার অ্যাপ</title><style>body{font-family:system-ui;margin:20px}button{padding:12px 18px}</style></head>\n<body><h1>আমার অ্যাপ</h1><button id=\"btn\">চাপ দাও</button><p id=\"out\"></p>\n<script>btn.onclick=()=>out.textContent='কাজ হয়েছে!';</script></body></html>",
    "react": "import { useState } from 'react';\n\nexport default function App() {\n  const [count, setCount] = useState(0);\n  return <main><h1>আমার React অ্যাপ</h1>\n    <button onClick={() => setCount(count + 1)}>চাপ: {count}</button></main>;\n}",
    "node": "import express from 'express';\nconst app = express();\napp.use(express.json());\napp.get('/health', (req, res) => res.json({ ok: true }));\napp.listen(process.env.PORT || 3000);",
    "mongo": "import mongoose from 'mongoose';\nconst Note = mongoose.model('Note', new mongoose.Schema({\n  title: { type: String, required: true }, text: String\n}, { timestamps: true }));\n// app.post('/notes', async (req,res)=>res.json(await Note.create(req.body)));",
    "llm": "const system = 'তুমি পরিষ্কার সহজ বাংলায় ছোট বাক্যে উত্তর দাও। জানো না হলে বলো জানো না।';\n// নিজের API key কখনো code-এ লিখবে না, .env ফাইলে রাখবে।\nasync function ask(message) { /* LLM API call এখানে */ }",
    "rag": "# ধাপ: ১) document পড়ো ২) ছোট chunk করো ৩) embedding বানাও\n# ৪) প্রশ্নের কাছের chunk খোঁজো ৫) source সহ উত্তর দাও\ndef answer(question, chunks):\n    return 'উত্তর + কোন document থেকে এসেছে তা দেখাও'",
    "agent": "# Agent ধাপ: plan -> tool বাছাই -> অনুমতি দরকার হলে জিজ্ঞাসা -> tool চালানো -> ফল যাচাই\nTOOLS = {'search': 'খোঁজা', 'save_note': 'নোট সেভ'}\ndef run_agent(goal):\n    return {'goal': goal, 'steps': [], 'need_permission': True}",
    "mcp": "# MCP server-এ ছোট নিরাপদ tool দাও। গোপন তথ্য বা মুছে ফেলার tool অনুমতি ছাড়া দেবে না।\ndef register_tools(server):\n    @server.tool()\n    def add(a: int, b: int) -> int:\n        return a + b",
    "langgraph": "# LangGraph: state -> plan node -> কাজের node -> যাচাই node -> শেষ\n# মানুষের অনুমতি লাগলে মাঝখানে থামিয়ে জিজ্ঞাসা করো।\nworkflow = {'nodes': ['plan', 'work', 'check'], 'edges': [('plan','work'), ('work','check')]}",
    "saas": "# SaaS কাঠামো: auth, dashboard, plan limit, billing-ready, admin\nPLANS = {'free': {'limit': 20}, 'pro': {'limit': 1000}}\ndef can_use(user):\n    return user['used'] < PLANS[user['plan']]['limit']",
}
DEV_SYSTEM = ("তুমি AI Developer Studio-র শিক্ষক ও coding সহকারী। পরিষ্কার সহজ বাংলায় ছোট ছোট বাক্যে বলো। "
              "ভারী আঞ্চলিক ভাষা ও Banglish বলবে না। Code দিলে পুরো চলার মতো code code-block-এ দাও। "
              "তারপর ছোট করে বলো: কী বানালে, কীভাবে চালাবে, পরের ধাপ কী। বেশি লম্বা বক্তৃতা দেবে না। "
              "API key, password বা গোপন তথ্য code-এ লিখতে বলবে না, .env ব্যবহার করতে বলবে। "
              "hacking, অন্যের account বা network-এ ঢোকা, cheat বা গোপন নজরদারির code দেবে না।")

def _dev_prompt(stack, idea, features):
    name, desc = DEV_STACKS.get(stack, DEV_STACKS["html"])
    return (f"আমি {name} দিয়ে একটি প্রজেক্ট বানাতে চাই: {idea or 'একটি ছোট কাজের অ্যাপ'}।\n"
            f"ধরন: {desc}।\nফিচার: {features or 'মূল কাজ, সুন্দর design, মোবাইলে চলবে'}।\n"
            "আমাকে দাও: ১) পুরো চলার মতো code, ২) কোন ফাইলে কী রাখবো, "
            "৩) কীভাবে চালাবো, ৪) পরিষ্কার সহজ বাংলায় ছোট ব্যাখ্যা, ৫) পরের উন্নতির ধাপ। "
            "গোপন key code-এ লিখবে না, .env ব্যবহার করবে।")

@app.route("/api/devstudio", methods=["POST"])
def devstudio():
    data = request.get_json(force=True, silent=True) or {}
    mode = str(data.get("mode") or "generate").strip().lower()
    stack = str(data.get("stack") or "html").strip().lower()
    if stack not in DEV_STACKS: stack = "html"
    idea = str(data.get("idea") or "").strip()[:500]
    features = str(data.get("features") or "").strip()[:1000]
    prompt = str(data.get("prompt") or "").strip()[:4000]
    code = str(data.get("code") or "").strip()[:12000]
    error = str(data.get("error") or "").strip()[:4000]
    name, desc = DEV_STACKS[stack]
    built = _dev_prompt(stack, idea, features)
    if mode == "idea":
        ideas = DEV_IDEAS[stack]
        reply = (f"{name} দিয়ে এই প্রজেক্টগুলো বানাতে পারো:\n" +
                 "\n".join(f"{i+1}. {x}" for i, x in enumerate(ideas)) +
                 "\n\nএকটা বেছে নিয়ে উপরে লিখে 'Code বানাও' চাপ দাও।")
        return jsonify(ok=True, mode=mode, stack=stack, reply=reply, built_prompt=built)
    if mode == "template":
        reply = (f"{name} starter template:\n\n```\n{DEV_TEMPLATES[stack]}\n```\n\n"
                 f"এটা {desc}। এখান থেকে শুরু করে নিজের ফিচার যোগ করো।")
        return jsonify(ok=True, mode=mode, stack=stack, reply=reply, built_prompt=built)
    if mode == "prompt":
        return jsonify(ok=True, mode=mode, stack=stack,
                       reply="তোমার তৈরি prompt নিচের Prompt বাক্সে বসিয়ে দিলাম। চাইলে বদলে 'Code বানাও' চাপ দাও।",
                       built_prompt=built)
    if mode == "explain":
        if not code:
            return jsonify(ok=False, reply="আগে Code বাক্সে code বসাও, তারপর 'Code বুঝাও' চাপ দাও।"), 400
        ask = ("নিচের code পরিষ্কার সহজ বাংলায় ছোট করে বুঝাও। প্রথমে এক লাইনে বলো code-টা কী করে। "
               "তারপর মূল অংশগুলো নম্বর দিয়ে বলো। শেষে একটি ছোট উন্নতির পরামর্শ দাও।\n\n```\n" + code + "\n```")
    elif mode == "fix":
        if not code and not error:
            return jsonify(ok=False, reply="Code অথবা error লেখা বসাও, তারপর 'Error ঠিক করো' চাপ দাও।"), 400
        ask = ("নিচের সমস্যা ঠিক করো। পরিষ্কার সহজ বাংলায় বলো: ১) ভুলটা কী, ২) কেন হলো, "
               "৩) ঠিক করা পুরো code code-block-এ, ৪) কীভাবে test করবে।\n\nError:\n" + (error or "দেওয়া হয়নি") +
               "\n\nCode:\n```\n" + (code or "দেওয়া হয়নি") + "\n```")
    else:
        mode = "generate"
        ask = prompt or built
    reply = ai_chat(ask, [], system=DEV_SYSTEM, lang="bn")
    return jsonify(ok=True, mode=mode, stack=stack, reply=reply, built_prompt=built)



# ---------------- v3.6.0 Real-time data + advanced memory + file/social ----------------
import html as _html
from urllib.parse import quote_plus as _quote_plus
_RT_CACHE = {}

def _rt_cached(key, ttl, loader):
    now = time.time()
    hit = _RT_CACHE.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1], True
    try:
        data = loader()
    except Exception:
        if hit:
            return dict(hit[1], stale=True), True
        raise
    _RT_CACHE[key] = (now, data)
    return data, False

def _fetched_bd():
    from datetime import timedelta
    return (datetime.now(timezone.utc) + timedelta(hours=6)).strftime("%d %b %Y, %I:%M %p") + " (ঢাকা সময়)"

def _weather_code_text(code):
    return {0:"পরিষ্কার আকাশ",1:"প্রায় পরিষ্কার",2:"আংশিক মেঘলা",3:"মেঘলা",45:"কুয়াশা",48:"কুয়াশা",
            51:"হালকা গুঁড়ি বৃষ্টি",53:"গুঁড়ি বৃষ্টি",55:"বেশি গুঁড়ি বৃষ্টি",61:"হালকা বৃষ্টি",
            63:"বৃষ্টি",65:"ভারী বৃষ্টি",71:"হালকা তুষার",73:"তুষার",75:"ভারী তুষার",
            80:"হালকা বৃষ্টির ঝাপটা",81:"বৃষ্টির ঝাপটা",82:"ভারী বৃষ্টির ঝাপটা",
            95:"বজ্রঝড়",96:"শিলাসহ বজ্রঝড়",99:"শিলাসহ বজ্রঝড়"}.get(int(code or 0), "আবহাওয়া বদলাচ্ছে")

_PLACE_ALIASES={"ঢাকা":"Dhaka","চট্টগ্রাম":"Chattogram","খুলনা":"Khulna","রাজশাহী":"Rajshahi","সিলেট":"Sylhet","বরিশাল":"Barishal","রংপুর":"Rangpur","ময়মনসিংহ":"Mymensingh","নারায়ণগঞ্জ":"Narayanganj","নরসিংদী":"Narsingdi","মাধবদী":"Madhabdi","কুমিল্লা":"Cumilla","কক্সবাজার":"Cox's Bazar"}
def fetch_weather(place="Dhaka"):
    place = (place or "Dhaka").strip()[:80] or "Dhaka"
    place = _PLACE_ALIASES.get(place, place)
    def load():
        g = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                         params={"name": place, "count": 1, "language": "en", "format": "json"}, timeout=12)
        g.raise_for_status()
        results = (g.json() or {}).get("results") or []
        if not results:
            raise ValueError("জায়গাটা পাওয়া যায়নি")
        loc = results[0]
        r = requests.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": loc["latitude"], "longitude": loc["longitude"],
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation",
            "hourly": "precipitation_probability", "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "forecast_days": 2, "timezone": "auto"}, timeout=12)
        r.raise_for_status()
        d = r.json() or {}
        cur, daily = d.get("current") or {}, d.get("daily") or {}
        name = ", ".join(x for x in [loc.get("name"), loc.get("admin1"), loc.get("country")] if x)
        return {"place": name, "time": cur.get("time"), "temperature": cur.get("temperature_2m"),
                "feels_like": cur.get("apparent_temperature"), "humidity": cur.get("relative_humidity_2m"),
                "wind_kmh": cur.get("wind_speed_10m"), "precipitation": cur.get("precipitation"),
                "condition": _weather_code_text(cur.get("weather_code")),
                "today_max": (daily.get("temperature_2m_max") or [None])[0],
                "today_min": (daily.get("temperature_2m_min") or [None])[0],
                "rain_probability": (daily.get("precipitation_probability_max") or [None])[0],
                "source": "Open-Meteo"}
    data, cached = _rt_cached("weather:" + place.lower(), 600, load)
    return dict(data, cached=cached, fetched_at=datetime.now(timezone.utc).isoformat(), fetched_at_bd=_fetched_bd(), api_key_required=False)

def fetch_news(query="", limit=8):
    query = (query or "").strip()[:100]
    def load():
        import xml.etree.ElementTree as ET
        if query:
            url = "https://news.google.com/rss/search?q=" + _quote_plus(query + " Bangladesh") + "&hl=bn&gl=BD&ceid=BD:bn"
            source = "Google News RSS"
        else:
            url, source = "https://feeds.bbci.co.uk/bengali/rss.xml", "BBC Bangla RSS"
        try:
            r = requests.get(url, timeout=15, headers={"User-Agent": "PersonalAssistant/3.6"})
            r.raise_for_status()
        except Exception:
            if query: raise
            url = "https://news.google.com/rss?hl=bn&gl=BD&ceid=BD:bn"
            source = "Google News RSS"
            r = requests.get(url, timeout=15, headers={"User-Agent": "PersonalAssistant/3.6"})
            r.raise_for_status()
        root = ET.fromstring(r.content)
        items = []
        for it in root.iter("item"):
            title = _html.unescape((it.findtext("title") or "").strip())
            link = (it.findtext("link") or "").strip()
            published = (it.findtext("pubDate") or "").strip()
            if title:
                items.append({"title": title, "link": link, "published": published})
            if len(items) >= max(1, min(int(limit or 8), 12)):
                break
        if not items:
            raise ValueError("খবর পাওয়া যায়নি")
        return {"source": source, "query": query, "items": items}
    data, cached = _rt_cached("news:" + query.lower(), 300, load)
    return dict(data, cached=cached, fetched_at=datetime.now(timezone.utc).isoformat(), fetched_at_bd=_fetched_bd(), api_key_required=False)

_SPORT_PATHS = {
    "football": "soccer/all", "soccer": "soccer/all", "ফুটবল": "soccer/all",
    "cricket": "cricket/8044", "ক্রিকেট": "cricket/8044",
    "basketball": "basketball/nba", "nba": "basketball/nba",
    "tennis": "tennis/atp", "টেনিস": "tennis/atp",
}

def fetch_sports(sport="football", query="", limit=8):
    key = (sport or "football").strip().lower()
    path = _SPORT_PATHS.get(key, "soccer/all")
    query = (query or "").strip().lower()[:80]
    def load():
        paths = [path]
        if key in ("cricket", "ক্রিকেট"):
            # ESPN has no cricket/all scoreboard (404); aggregate live leagues.
            paths = ["cricket/8044", "cricket/8039", "cricket/8048", "cricket/8037", "cricket/8053"]
        raw_events = []
        for one_path in paths:
            try:
                r = requests.get(f"https://site.api.espn.com/apis/site/v2/sports/{one_path}/scoreboard",
                                 timeout=12, headers={"User-Agent": "PersonalAssistant/3.6"})
                r.raise_for_status()
                raw_events.extend((r.json() or {}).get("events") or [])
            except Exception:
                if len(paths) == 1:
                    raise
        events = []
        for ev in raw_events:
            comp = ((ev.get("competitions") or [{}])[0])
            teams = []
            for c in comp.get("competitors") or []:
                team = c.get("team") or {}
                teams.append({"name": team.get("displayName") or team.get("name") or "Team",
                              "score": c.get("score"), "home_away": c.get("homeAway")})
            status = ((ev.get("status") or {}).get("type") or {})
            item = {"name": ev.get("name") or ev.get("shortName") or "Match",
                    "date": ev.get("date"), "status": status.get("description") or status.get("detail") or "",
                    "state": status.get("state") or "", "teams": teams,
                    "league": ((ev.get("league") or {}).get("name") or "")}
            if key in ("cricket", "ক্রিকেট") and item.get("date"):
                try:
                    from datetime import timedelta as _td
                    ev_dt = datetime.fromisoformat(str(item["date"]).replace("Z", "+00:00"))
                    now_dt = datetime.now(timezone.utc)
                    if ev_dt < now_dt - _td(days=2) or ev_dt > now_dt + _td(days=1):
                        continue
                except Exception:
                    pass
            if not teams or not str(item.get("name") or "").strip():
                continue
            hay = (item["name"] + " " + " ".join(t["name"] for t in teams)).lower()
            if not query or query in hay:
                events.append(item)
            if len(events) >= max(1, min(int(limit or 8), 12)):
                break
        return {"source": "ESPN public scoreboard", "sport": key, "query": query, "events": events,
                "note": "" if events else "এই মুহূর্তে মিল পাওয়া ম্যাচ নেই। অন্য খেলা বা দলের নাম দিয়ে খুঁজো।"}
    data, cached = _rt_cached(f"sports:{path}:{query}", 120, load)
    return dict(data, cached=cached, fetched_at=datetime.now(timezone.utc).isoformat(), fetched_at_bd=_fetched_bd(), api_key_required=False)

def _norm_bn(text):
    """Normalize common Bengali spelling variants for intent matching."""
    t = str(text or "").lower().strip()
    # আবহাওয়া / আবহাওয়া / আবহাওয়ার -> আবহাওয়া canonical-ish token
    t = t.replace("আবহাওয়া", "আবহাওয়া").replace("আবহাওয়ার", "আবহাওয়া")
    t = t.replace("কণ্ঠ", "কন্ঠ").replace("হেডলাইনস", "হেডলাইন")
    t = re.sub(r"[।!?.,:;()\[\]{}'\"`~|/\\_-]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def _clean_query(text, remove=()):
    q = _norm_bn(text)
    for w in sorted(remove, key=len, reverse=True):
        q = q.replace(_norm_bn(w), " ")
    q = re.sub(r"(?<!\S)(দাও|দেখাও|বলো|জানাও|করো|করে|দিয়ে|নিয়ে|সম্পর্কে|বিষয়ে|আমাকে|তুমি|নিজে|এখন|আজ|আজকের|বর্তমান|লাইভ|তাজা|সর্বশেষ|please|tell me|show me|give me|ে)(?!\S)", " ", q)
    return re.sub(r"\s+", " ", q).strip(" -–—")

def fetch_web_search(query, limit=6):
    """Public web search without API key: DuckDuckGo HTML, Google News RSS fallback."""
    query = (query or "").strip()[:160]
    if not query:
        raise ValueError("খোঁজার বিষয় নেই")
    def load():
        items = []
        try:
            r = requests.get("https://html.duckduckgo.com/html/", params={"q": query}, timeout=15,
                             headers={"User-Agent": "Mozilla/5.0 PersonalAssistant/3.6"})
            r.raise_for_status()
            # Lightweight parse of result links/snippets (no extra dependency).
            blocks = re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)
            if not blocks:
                blocks = [(u, t, "") for u, t in re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', r.text, re.S)]
            from urllib.parse import unquote, parse_qs, urlparse
            for url, title, snippet in blocks[:limit]:
                url = _html.unescape(url)
                if "uddg=" in url:
                    try: url = unquote(parse_qs(urlparse(url).query).get("uddg", [url])[0])
                    except Exception: pass
                title = re.sub(r"<[^>]+>", "", _html.unescape(title)).strip()
                snippet = re.sub(r"<[^>]+>", "", _html.unescape(snippet)).strip()
                if title:
                    items.append({"title": title, "link": url, "snippet": snippet[:240]})
        except Exception:
            items = []
        if items:
            return {"source": "DuckDuckGo web search", "query": query, "items": items}
        # Fallback: fresh public RSS results for the same query.
        news = fetch_news(query, limit)
        return {"source": news.get("source", "Google News RSS"), "query": query,
                "items": [{"title": x.get("title", ""), "link": x.get("link", ""), "snippet": x.get("published", "")} for x in news.get("items", [])]}
    data, cached = _rt_cached("websearch:" + query.lower(), 300, load)
    return dict(data, cached=cached, fetched_at=datetime.now(timezone.utc).isoformat(),
                fetched_at_bd=_fetched_bd(), api_key_required=False)

def _weather_place(msg, low):
    # Known Bengali/English place names anywhere in the sentence.
    for bn, en in _PLACE_ALIASES.items():
        if bn in msg or en.lower() in low:
            return en
    patterns = [
        r"weather\s+(?:in|at|for)\s+([a-z][a-z ]{1,40})",
        r"([A-Za-z\u0980-\u09FF ]{2,40}?)(?:-এর|এর)?\s+(?:আবহাওয়া|আবহাওয়া|তাপমাত্রা)",
        r"(?:আবহাওয়া|আবহাওয়া|তাপমাত্রা)\s+(?:in\s+)?([A-Za-z\u0980-\u09FF ]{2,40})",
    ]
    stop = r"(কেমন|কত|বলো|দেখাও|দাও|আজ|এখন|তথ্য|খবর|হবে|কি|কী).*$"
    for pat in patterns:
        m = re.search(pat, msg, re.I)
        if m:
            place = re.sub(stop, "", m.group(1)).strip(" -–—")
            place = re.sub(r"(?<!\S)(তুমি|নিজে|এখন|আজ|আমাকে|তথ্য|খবর|দাও|বলো|দেখাও)(?!\S)", " ", place)
            place = re.sub(r"\s+", " ", place).strip(" -–—")
            if len(place) >= 2 and place not in ("তথ্য", "খবর"):
                return place
    return "Dhaka"

def realtime_chat_reply(msg):
    """Route live-data / capability questions BEFORE the LLM.

    Fixes v3.6.2 screenshot bug: 'আবহাওয়া তথ্য দাও' (spelling variant)
    missed the old exact 'আবহাওয়া' trigger and the LLM denied having
    realtime access. Deterministic tool answers carry source + Dhaka time.
    """
    raw = str(msg or "")
    low = _norm_bn(raw)
    if not low:
        return None
    # --- capability: voice ---
    if (any(w in low for w in ("ভয়েস", "কন্ঠ", "গলা", "voice", "কথা বলতে পার", "শোনাতে পার", "শুনতে পার"))
            and any(w in low for w in ("পার", "আছে", "হবে", "চাই", "বদল", "ছেলে", "মেয়ে", "নারী", "পুরুষ", "কেমন", "কীভাবে", "কিভাবে"))):
        return ("হ্যাঁ, আমার ভয়েস আছে। অ্যাপ Android TTS দিয়ে পরিষ্কার বাংলায় কথা বলতে পারে। "
                "নারী কণ্ঠ ও পুরুষ কণ্ঠ—দুটোই বেছে নেওয়া যায়। ভয়েস ট্যাব বা সেটিংসে গিয়ে "
                "“নারী ভয়েস” বা “পুরুষ ভয়েস” বেছে “ভয়েস শুনে দেখো” চাপলেই শুনতে পাবে। "
                "Floating Bubble-তেও একই কণ্ঠ ব্যবহার হবে।")
    # --- capability: internet / browse ---
    if (any(w in low for w in ("ইন্টারনেট", "ব্রাউজ", "internet", "browse", "অনলাইন"))
            and any(w in low for w in ("পার", "আছে", "অ্যাক্সেস", "পারমিশন", "permission"))
            and not any(w in low for w in ("খুঁজে দাও", "খুজে দাও", "সার্চ করো", "সার্চ করে দাও", "search করো", "ব্রাউজ করো"))):
        return ("হ্যাঁ, আমার ইন্টারনেট সুবিধা আছে। চ্যাটে লিখলেই আমি লাইভ আবহাওয়া, তাজা খবর, "
                "খেলার স্কোর, সময়-তারিখ আর ওয়েব সার্চের তথ্য এনে উৎস ও ঢাকা সময়সহ দেব। "
                "যেমন লেখো: “নরসিংদীর আবহাওয়া”, “আজকের খবর”, “ক্রিকেট স্কোর”, "
                "“ইন্টারনেটে খুঁজে দাও বাংলাদেশের সর্বশেষ প্রযুক্তি খবর”।")
    # --- time / date (Dhaka) ---
    if any(w in low for w in ("কয়টা বাজে", "কয়টা বাজে", "সময় কত", "সময় কত", "এখন সময়", "এখন সময়",
                              "আজ তারিখ", "আজকের তারিখ", "কী বার", "কি বার", "what time", "today date")):
        from datetime import timedelta
        now = datetime.now(timezone.utc) + timedelta(hours=6)
        days = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"]
        return (f"এখন ঢাকা সময় {now.strftime('%I:%M %p')}। আজ {days[now.weekday()]}, "
                f"{now.strftime('%d %B %Y')}।")
    try:
        # --- weather (broad spelling variants) ---
        if any(w in low for w in ("আবহাও", "weather", "তাপমাত্রা", "বৃষ্টি হবে", "বৃষ্টি কেমন",
                                  "গরম কেমন", "ঠান্ডা কেমন", "রোদ কেমন", "temperature")):
            place = _weather_place(raw, low)
            d = fetch_weather(place)
            return (f"{d['place']}-এর বর্তমান আবহাওয়া: {d['condition']}। তাপমাত্রা {d['temperature']}°C, "
                    f"অনুভূত {d['feels_like']}°C, আর্দ্রতা {d['humidity']}%, বাতাস {d['wind_kmh']} km/h। "
                    f"আজ সর্বোচ্চ {d['today_max']}°C, সর্বনিম্ন {d['today_min']}°C, বৃষ্টির সম্ভাবনা {d['rain_probability']}%।\n"
                    f"তথ্য: {d['source']} • {d.get('fetched_at_bd','ঢাকা সময়')}।")
        # --- sports before news ('খেলার খবর' is sports) ---
        if any(w in low for w in ("স্কোর", "score", "খেলার খবর", "ম্যাচের ফল", "লাইভ ম্যাচ",
                                  "ক্রিকেট ম্যাচ", "ফুটবল ম্যাচ", "cricket match", "football match")):
            sport = "cricket" if ("ক্রিকেট" in low or "cricket" in low) else \
                    "basketball" if ("বাস্কেটবল" in low or "nba" in low) else \
                    "tennis" if ("টেনিস" in low or "tennis" in low) else "football"
            q = ""
            for team in ("bangladesh", "বাংলাদেশ", "arsenal", "barcelona", "real madrid", "india", "pakistan", "australia"):
                if team in low:
                    q = "Bangladesh" if team == "বাংলাদেশ" else team.title(); break
            d = fetch_sports(sport, q)
            if not d["events"]:
                try:
                    nd = fetch_news("ক্রিকেট স্কোর" if sport == "cricket" else "ফুটবল স্কোর", 5)
                    return ("এই মুহূর্তে লাইভ স্কোরবোর্ডে ম্যাচ মেলেনি। সর্বশেষ খেলার খবর:\n" +
                            "\n".join(f"• {x['title']}" for x in nd["items"][:5]) +
                            f"\nতথ্য: {nd['source']} • {nd.get('fetched_at_bd','ঢাকা সময়')}।")
                except Exception:
                    return (f"এই মুহূর্তে {sport} লাইভ ম্যাচের স্কোর মেলেনি। একটু পরে আবার জিজ্ঞেস করো, "
                            f"আমি আবার লাইভ দেখে দেব।\nতথ্য: {d['source']} • {d.get('fetched_at_bd','ঢাকা সময়')}।")
            lines = []
            for e in d["events"][:6]:
                score = " বনাম ".join(f"{t['name']} {t['score'] if t['score'] is not None else ''}".strip() for t in e["teams"])
                lines.append(f"• {score} — {e['status']}")
            return ("সর্বশেষ খেলার স্কোর:\n" + "\n".join(lines) +
                    f"\nতথ্য: {d['source']} • {d.get('fetched_at_bd','ঢাকা সময়')}।")
        # --- explicit web search / browse ---
        search_triggers = ("ইন্টারনেটে খুঁজে", "ইন্টারনেটে দেখো", "ওয়েবে খুঁজে", "ওয়েবে খুঁজে", "সার্চ করো", "সার্চ করে দাও",
                           "খুঁজে দাও", "খুজে দাও", "search করো", "google করো", "browse করো", "ব্রাউজ করো", "অনলাইনে খুঁজে")
        if any(w in low for w in search_triggers):
            q = _clean_query(raw, search_triggers + ("ইন্টারনেটে", "ওয়েবে", "ওয়েবে", "অনলাইনে", "সার্চ", "search", "google", "browse", "ব্রাউজ"))
            if len(q) < 2:
                return "কী খুঁজবো বলো। যেমন: “ইন্টারনেটে খুঁজে দাও বাংলাদেশের সর্বশেষ প্রযুক্তি খবর”।"
            d = fetch_web_search(q)
            if not d["items"]:
                return f"“{q}” নিয়ে এই মুহূর্তে ওয়েব ফল পাওয়া যায়নি। একটু পরে আবার চেষ্টা করো।"
            lines = []
            for x in d["items"][:6]:
                lines.append(f"• {x['title']}" + (f"\n  {x['snippet']}" if x.get("snippet") else "") +
                             (f"\n  {x['link']}" if x.get("link") else ""))
            return (f"ইন্টারনেটে “{q}” খুঁজে পেলাম:\n" + "\n".join(lines) +
                    f"\nতথ্য: {d['source']} • {d.get('fetched_at_bd','ঢাকা সময়')}।")
        # --- news (broad) ---
        if any(w in low for w in ("খবর", "সংবাদ", "news", "হেডলাইন", "headline")):
            q = _clean_query(raw, ("খবর", "সংবাদ", "news", "হেডলাইন", "headline", "তাজা", "সর্বশেষ", "আজকের"))
            # Generic asks -> latest BBC; topic asks -> topic search.
            if q in ("", "বাংলাদেশ", "দেশ", "সব", "কী", "কি"):
                q = ""
            d = fetch_news(q)
            title = f"“{q}” নিয়ে সর্বশেষ খবর:" if q else "সর্বশেষ খবর:"
            return (title + "\n" + "\n".join(f"• {x['title']}" for x in d["items"][:6]) +
                    f"\nতথ্য: {d['source']} • {d.get('fetched_at_bd','ঢাকা সময়')}।")
    except Exception:
        return ("ইন্টারনেট থেকে লাইভ তথ্য আনতে এই মুহূর্তে সমস্যা হলো। আমার ইন্টারনেট সুবিধা আছে—"
                "একটু পরে আবার একই কথা লেখো, আমি আবার চেষ্টা করে উৎস ও সময়সহ দেব। বানানো তথ্য দিচ্ছি না।")
    return None

@app.route("/api/realtime/weather")
def realtime_weather():
    try:
        return jsonify(ok=True, weather=fetch_weather(request.args.get("place", "Dhaka")))
    except Exception as e:
        return jsonify(ok=False, error="আবহাওয়ার লাইভ তথ্য পাওয়া যায়নি। জায়গার নাম ঠিক করে আবার চেষ্টা করো।", detail=type(e).__name__), 502

@app.route("/api/realtime/news")
def realtime_news():
    try:
        return jsonify(ok=True, news=fetch_news(request.args.get("q", ""), request.args.get("limit", 8)))
    except Exception as e:
        return jsonify(ok=False, error="তাজা খবর পাওয়া যায়নি। একটু পরে আবার চেষ্টা করো।", detail=type(e).__name__), 502

@app.route("/api/realtime/sports")
def realtime_sports():
    try:
        return jsonify(ok=True, sports=fetch_sports(request.args.get("sport", "football"),
                                                    request.args.get("q", ""), request.args.get("limit", 8)))
    except Exception as e:
        return jsonify(ok=False, error="খেলার স্কোর পাওয়া যায়নি। একটু পরে আবার চেষ্টা করো।", detail=type(e).__name__), 502

@app.route("/api/realtime/search", methods=["POST"])
def realtime_search():
    data = request.get_json(force=True, silent=True) or {}
    kind = str(data.get("kind") or "news").lower()
    query = str(data.get("query") or "").strip()
    try:
        if kind == "weather":
            result = fetch_weather(query or "Dhaka")
        elif kind == "sports":
            result = fetch_sports(data.get("sport") or "football", query)
        else:
            kind, result = "news", fetch_news(query)
        return jsonify(ok=True, kind=kind, result=result)
    except Exception as e:
        return jsonify(ok=False, kind=kind, error="লাইভ তথ্য পাওয়া যায়নি। একটু পরে আবার চেষ্টা করো।", detail=type(e).__name__), 502

@app.route("/api/realtime/test")
def realtime_test():
    out={}
    for kind,fn in (("weather",lambda: fetch_weather(request.args.get("place","Dhaka"))),
                    ("news",lambda: fetch_news("",5)),
                    ("sports",lambda: fetch_sports(request.args.get("sport","football"),"",5))):
        t0=time.time()
        try:
            d=fn(); out[kind]={"ok":True,"source":d.get("source"),"fetched_at_bd":d.get("fetched_at_bd"),
                "latency_ms":int((time.time()-t0)*1000),
                "summary":(f"{d.get('place')} {d.get('temperature')}°C {d.get('condition')}" if kind=="weather" else
                           (d.get("items") or [{}])[0].get("title","") if kind=="news" else
                           ((d.get("events") or [{}])[0].get("name","") or d.get("note","")))}
        except Exception as e:
            out[kind]={"ok":False,"error":"লাইভ তথ্য পাওয়া যায়নি, আবার চেষ্টা করো।","detail":type(e).__name__}
    return jsonify(ok=any(x.get("ok") for x in out.values()), api_key_required=False,
                   fetched_at_bd=_fetched_bd(), results=out)

_MEMORY_KEYS = ("preferences", "likes", "dislikes", "projects", "goals", "facts")

def clean_memory_profile(profile, facts=None):
    profile = profile if isinstance(profile, dict) else {}
    clean = {}
    for key in _MEMORY_KEYS:
        vals, seen = [], set()
        raw = list(profile.get(key) or [])
        if key == "facts":
            raw += list(facts or [])
        for value in raw:
            text = re.sub(r"\s+", " ", str(value or "")).strip()[:220]
            marker = text.lower()
            if text and marker not in seen:
                seen.add(marker); vals.append(text)
            if len(vals) >= 40:
                break
        clean[key] = vals
    clean["updated_at"] = datetime.now(timezone.utc).isoformat()
    return clean

def memory_summary_text(profile):
    labels = {"preferences":"পছন্দ", "likes":"ভালো লাগে", "dislikes":"ভালো লাগে না",
              "projects":"প্রজেক্ট", "goals":"লক্ষ্য", "facts":"মনে রাখা তথ্য"}
    lines = [f"{labels[k]}: " + "; ".join(profile[k]) for k in _MEMORY_KEYS if profile.get(k)]
    return "\n".join(lines) if lines else "এখনো দীর্ঘমেয়াদি মেমরিতে কিছু সেভ হয়নি।"

@app.route("/api/memory/summary", methods=["POST"])
def memory_summary():
    data = request.get_json(force=True, silent=True) or {}
    profile = clean_memory_profile(data.get("memory_profile"), data.get("memory"))
    history = data.get("history") or []
    recent = [str(x.get("text") or "")[:160] for x in history[-12:] if isinstance(x, dict) and x.get("role") == "user"]
    return jsonify(ok=True, memory_profile=profile, summary=memory_summary_text(profile),
                   recent_topics=recent[-6:], storage="phone-localStorage",
                   note="মূল মেমরি ফোনে সেভ থাকে। Backend শুধু সামারি বানায়, স্থায়ীভাবে সেভ করে না।")

@app.route("/api/file/edit", methods=["POST"])
def file_edit():
    data = request.get_json(force=True, silent=True) or {}
    filename = re.sub(r"[^A-Za-z0-9._-]", "_", str(data.get("filename") or "edited.txt"))[:100]
    content = str(data.get("content") or "")[:60000]
    instruction = str(data.get("instruction") or "").strip()[:2000]
    mode = str(data.get("mode") or "improve").lower()
    if not content.strip():
        return jsonify(ok=False, reply="আগে ফাইল খুলো বা লেখা বসাও।"), 400
    if mode == "check":
        _lang, checks, hints = safe_checks(content, filename)
        return jsonify(ok=True, mode=mode, filename=filename, checks=checks, hints=hints,
                       reply="ফাইল চেক শেষ। " + ("সব ঠিক আছে।" if all(c.get("ok") for c in checks) else "কিছু সমস্যা পাওয়া গেছে, নিচে দেখো।"),
                       edited_content=content)
    prompts = {
        "improve": "লেখা/কোডের মূল অর্থ ঠিক রেখে পরিষ্কার, সুন্দর ও পেশাদার করে সম্পাদনা করো।",
        "fix": "ভুল ঠিক করে পুরো চলার মতো সংস্করণ দাও।",
        "explain": "পরিষ্কার সহজ বাংলায় ছোট করে বুঝাও। মূল ফাইল বদলাবে না।",
        "summarize": "পরিষ্কার সহজ বাংলায় মূল কথাগুলো ছোট সামারি আকারে দাও।",
        "custom": instruction or "ব্যবহারকারীর নির্দেশ অনুযায়ী সম্পাদনা করো।",
    }
    ask = (prompts.get(mode, prompts["improve"]) +
           "\nপ্রথমে শুধু সম্পাদিত পুরো content দাও। তারপর আলাদা লাইনে 'পরিবর্তন:' লিখে ছোট করে কী বদলালে বলো।"
           f"\nফাইলের নাম: {filename}\nনির্দেশ: {instruction or 'নেই'}\n\n---\n{content}\n---")
    reply = ai_chat(ask, [], system=DEV_SYSTEM, lang="bn")
    edited = reply
    m = re.search(r"```(?:[A-Za-z0-9_-]+)?\n(.*?)```", reply or "", re.S)
    if m and mode in ("improve", "fix", "custom"):
        edited = m.group(1).strip()
    return jsonify(ok=True, mode=mode, filename=filename, reply=reply, edited_content=edited)

@app.route("/api/social/draft", methods=["POST"])
def social_draft():
    data = request.get_json(force=True, silent=True) or {}
    platform = str(data.get("platform") or "facebook").lower()
    topic = str(data.get("topic") or "").strip()[:1000]
    tone = str(data.get("tone") or "বন্ধুসুলভ ও পেশাদার").strip()[:100]
    link = str(data.get("link") or "").strip()[:500]
    if platform not in ("facebook", "youtube", "instagram"):
        return jsonify(ok=False, reply="Platform ঠিক বাছো: Facebook, YouTube বা Instagram।"), 400
    if not topic:
        return jsonify(ok=False, reply="কী নিয়ে পোস্ট/ভিডিও হবে, আগে বিষয় লেখো।"), 400
    if platform == "youtube":
        ask = (f"YouTube ভিডিওর জন্য পরিষ্কার সহজ বাংলায় খসড়া বানাও। বিষয়: {topic}\nভঙ্গি: {tone}\nলিংক: {link or 'নেই'}\n"
               "দাও: ৩টি title, description, tag, pinned comment। লিংক থাকলে description-এর ভিতরে রাখো।")
    else:
        ask = (f"{platform.title()} পোস্টের খসড়া পরিষ্কার সহজ বাংলায় বানাও। বিষয়: {topic}\nভঙ্গি: {tone}\nলিংক: {link or 'নেই'}\n"
               "ছোট আকর্ষণীয় caption, দরকারি hashtag দাও। লিংক থাকলে caption-এর ভিতরে রাখো। মিথ্যা দাবি করবে না।")
    draft = ai_chat(ask, [], system=DEV_SYSTEM, lang="bn")
    configured = {
        "facebook": bool(CFG.get("facebook_page_id") and CFG.get("facebook_page_access_token")),
        "instagram": bool(CFG.get("instagram_user_id") and CFG.get("facebook_page_access_token")),
        "youtube": bool(CFG.get("youtube_access_token")),
    }
    return jsonify(ok=True, platform=platform, draft=draft, configured=configured[platform],
                   permission_required=True,
                   note="এটা শুধু খসড়া। পোস্ট/আপলোডের আগে Preview দেখে Haa বলতে হবে। Na বললে কিছু হবে না।")


@app.route("/api/action/prepare", methods=["POST"])
def action_prepare():
    data = request.get_json(force=True, silent=True) or {}
    t, p = data.get("type"), data.get("payload") or {}
    if t not in EXECUTORS: return jsonify(ok=False, reply="Unknown action"), 400
    action = prepare(t, p, PREVIEWS[t](p))
    return jsonify(ok=True, reply=f"Preview:\n\n{action['preview']}\n\n{ASK}", action=pub(action))

@app.route("/api/action/confirm", methods=["POST"])
def action_confirm():
    data = request.get_json(force=True, silent=True) or {}
    return jsonify(confirm_action(data.get("id", ""), str(data.get("answer", ""))))

@app.route("/api/action/<aid>")
def action_status(aid):
    a = PENDING.get(aid)
    if not a: return jsonify(ok=False, error="not found"), 404
    return jsonify(ok=True, action=pub(a))

@app.route("/api/youtube/prepare", methods=["POST"])
def youtube_prepare():
    f = request.files.get("video")
    if not f or not f.filename: return jsonify(ok=False, reply="Video file dao bhai."), 400
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", f.filename)
    path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex[:8]}-{safe}")
    f.save(path)
    payload = {"file_path": path, "title": request.form.get("title", "Untitled"),
               "description": request.form.get("description", ""),
               "privacy": request.form.get("privacy", "unlisted")}
    action = prepare("youtube_upload", payload, PREVIEWS["youtube_upload"](payload) + f"\nFile: {safe}")
    return jsonify(ok=True, reply=f"Preview:\n\n{action['preview']}\n\n{ASK}", action=pub(action))

@app.route("/api/github/repos")
def github_repos():
    if need("github_token"): return jsonify(ok=False, error="github_token nai"), 400
    r = requests.get("https://api.github.com/user/repos", headers=gh_headers(),
                     params={"per_page": 50, "sort": "updated"}, timeout=30)
    if r.status_code != 200: return jsonify(ok=False, error=r.json().get("message", "")), r.status_code
    return jsonify(ok=True, repos=[{"name": x["full_name"], "url": x["html_url"]} for x in r.json()])

# ================= v2: Open-source AI + Screen + Test&Fix =================
# No registration/login in this app. AI brain options:
#  1) Open-source via any OpenAI-compatible endpoint (Ollama/LM Studio/HF/OpenRouter)
#     config: ai_base_url (e.g. http://localhost:11434/v1), ai_model (qwen2.5:7b),
#             ai_vision_model (llava / qwen2-vl), ai_api_key (Ollama: "ollama")
#  2) Gemini fallback (gemini_api_key). ai_provider: auto|openai|gemini
import ast, difflib, subprocess, tempfile

def ai_provider_name():
    prov = (CFG.get("ai_provider") or "auto").lower()
    if prov == "gemini": return "gemini" if CFG.get("gemini_api_key") else "none"
    if CFG.get("ai_base_url") and CFG.get("ai_model"): return "open-source (OpenAI-compatible)"
    if CFG.get("gemini_api_key"): return "gemini"
    return "none"

def openai_chat(message, history=None, system=None, image_b64=None, mime="image/jpeg", vision=False):
    base = (CFG.get("ai_base_url") or "").rstrip("/")
    model = (CFG.get("ai_vision_model") if vision else None) or CFG.get("ai_model")
    if not base or not model: return None
    msgs = [{"role": "system", "content": system or SYSTEM}]
    for h in (history or [])[-30:]:
        if h.get("text"):
            msgs.append({"role": "user" if h.get("role") == "user" else "assistant",
                         "content": h["text"][:2500]})
    if image_b64:
        msgs.append({"role": "user", "content": [
            {"type": "text", "text": message},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}}]})
    else:
        msgs.append({"role": "user", "content": message})
    headers = {"Content-Type": "application/json"}
    if CFG.get("ai_api_key"): headers["Authorization"] = f"Bearer {CFG['ai_api_key']}"
    r = requests.post(base + "/chat/completions", headers=headers, timeout=180,
                      json={"model": model, "messages": msgs, "temperature": 0.7})
    if r.status_code != 200:
        raise RuntimeError(f"Open-source AI error {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"]

def gemini_vision(image_b64, mime, prompt):
    if not CFG.get("gemini_api_key"): return None
    contents = [{"role": "user", "parts": [
        {"text": prompt},
        {"inlineData": {"mimeType": mime, "data": image_b64}}]}]
    return gemini_generate(contents, system=SYSTEM, timeout=120)

NO_AI_MSG = ("Bhai, AI brain ekhono bosano nai. Registration charai open-source AI chalate paro: "
             "PC-te Ollama install kore `ollama pull qwen2.5:7b` chalao, tarpor config/env-e "
             "AI_BASE_URL=http://localhost:11434/v1, AI_MODEL=qwen2.5:7b, AI_API_KEY=ollama bosao. "
             "Ba Gemini key bosao. GUIDE-BN.md te step ache.")

def ai_chat(message, history=None, system=None, memory=None, summary="", soul="", lang="bn", memory_profile=None):
    prov = ai_provider_name()
    if prov == "none": return NO_AI_MSG
    errors = []
    order = ["openai", "gemini"] if prov.startswith("open") else ["gemini", "openai"]
    full_system = system or (build_system(memory, summary, soul, lang, memory_profile) + style_hint(message))
    for which in order:
        try:
            if which == "openai":
                out = openai_chat(message, history, full_system)
            else:
                out = _gemini_text(full_system, message) if system else gemini_chat(message, history, system=full_system)
            if out: return out
        except Exception as e:
            errors.append(str(e)[:200])
    return "AI connect hoilo na bhai: " + ("; ".join(errors) or "config check koro")

def _gemini_text(system, message):
    if not CFG.get("gemini_api_key"): return None
    return gemini_generate([{"role": "user", "parts": [{"text": message}]}],
                           system=system, timeout=120)


UNIVERSAL_SCREEN_RULES = (
    "তুমি professional deep-thinking screen assistant। নীরবে গভীরভাবে ভাবো: স্ক্রিনে ঠিক কী প্রমাণ দেখা যাচ্ছে, "
    "সমস্যার সবচেয়ে সম্ভাব্য মূল কারণ কী, অন্য সম্ভাবনা কী, সবচেয়ে নিরাপদ ও ছোট সমাধান কোনটা, আর কাজ শেষে কীভাবে যাচাই হবে। "
    "আগে স্ক্রিনের ধরন নিজে চেনো: trading, code, error, app বা other। Password, OTP, PIN, banking login, payment secret, private key বা recovery code দেখলে শুধু SKIP_SENSITIVE লিখবে। "
    "উত্তরের ঠিক প্রথম লাইনে লিখবে SCREEN_TYPE: trading/code/error/app/other-এর একটি। "
    "দ্বিতীয় লাইনে লিখবে EVIDENCE: স্ক্রিনে সরাসরি দেখা ৩-৬টি নির্দিষ্ট শব্দ/সংখ্যা/বোতামের নাম। Evidence না থাকলে অনুমান করবে না, পরিষ্কার নয় বলবে। "
    "তৃতীয় লাইনে লিখবে VOICE: তারপর পরিষ্কার সহজ বাংলায় সর্বোচ্চ ৪৫ শব্দে মূল সমস্যা ও এখনকার কাজ। VOICE লাইনে code, secret, balance বা লম্বা তালিকা রাখবে না। "
    "তারপর SOLUTION: লিখে বিস্তারিত টেক্সট সমাধান দেবে। "
    "Code বা error স্ক্রিন হলে: ১) দৃশ্যমান error/সমস্যা, ২) মূল কারণ, ৩) কোন file-এর কোন জায়গায় বদলাতে হবে, "
    "৪) পুরো ঠিক করা code বা দরকারি সম্পূর্ণ অংশ একটি code-block-এ, ৫) কীভাবে test করবে, ৬) backup/rollback সতর্কতা। "
    "Code-এর যে অংশ দেখা যাচ্ছে না তা বানাবে না; দরকার হলে কোন অংশের screenshot/file লাগবে পরিষ্কার বলবে। Secret code-এ লিখতে বলবে না, .env ব্যবহার বলবে। "
    "App বা other স্ক্রিন হলে: কী দেখা যাচ্ছে, সমস্যা কী, ঠিক কোন বোতাম/সেটিংসে যেতে হবে তা দৃশ্যমান নামসহ নম্বর ধাপে বলো, প্রত্যাশিত ফল ও যাচাই বলো, না হলে পরের নিরাপদ check বলো। "
    "Trading স্ক্রিন হলে SOLUTION-এর প্রথম লাইনে শুধু আপ/ডাউন/অপেক্ষা সাজেশন, দ্বিতীয় লাইনে 'স্ক্রিনে দেখছি:' দিয়ে pair, timeframe ও chart-এ যা চলছে, তারপর candle হিসাব, trend, support/resistance, SMC/pattern, কারণ ও ঝুঁকি। Pair-এর নাম যেমন EURUSD/EUR/USD OTC দেখা গেলেই শেষে Pair: EUR/USD লিখবে। Trend উপরে/নিচে থাকলে অপেক্ষা নয়, সেই দিকেই আপ/ডাউন দেবে; শুধু একদম flat ও দিকহীন হলে অপেক্ষা। নিশ্চিত বা guarantee বলবে না। "
    "Hacking, cheat, covert monitoring, অন্যের account/network, password/OTP বের করা বা নিরাপত্তা bypass-এর সমাধান দেবে না; নিরাপদ বৈধ বিকল্প দেবে। "
    "যা দেখা যাচ্ছে না তা নিশ্চিত বলে বলবে না। Generic কথা নয়, এই স্ক্রিনের নির্দিষ্ট সমাধান দাও। ")

SCREEN_PROMPT = (UNIVERSAL_SCREEN_RULES + 
    "তুমি ফোনের সরাসরি স্ক্রিন দেখছো। ব্যবহারকারী নিজে অনুমতি দিয়ে ছবি পাঠিয়েছে। "
    "পরিষ্কার ও সহজ বাংলায় ছোট ছোট বাক্যে বলো। ভারী আঞ্চলিক ভাষা ও Banglish বলবে না। "
    "১) স্ক্রিনে কী আছে। ২) সমস্যা থাকলে সমস্যা কী। ৩) এখন কী করতে হবে। "
    "৪) কোথায় গিয়ে ঠিক করতে হবে, ধাপের নম্বর দিয়ে বলো। কোন বোতামে চাপ দিতে হবে তা পরিষ্কার বলো। "
    "৫) শেষে বলো, ধাপগুলো করে আবার bubble চাপতে। তুমি আবার দেখে বলবে। "
    "ভয়েসে পড়া হবে, তাই উত্তর ছোট ও পরিষ্কার রাখো। Password বা OTP দেখলে কখনো আবার বলবে না। "
    "যা দেখছো শুধু তাই বলো। বানানো কথা বলবে না।")

QUTEX_PROMPT = (
    "তুমি Qutex trading chart-এর এই মুহূর্তের লাইভ স্ক্রিন দেখছো। আগের স্ক্রিন মনে রাখবে না। "
    "শুধু এই ছবির শেষ ক্যান্ডেলগুলো হিসাব করো। ব্যবহারকারী নিজে অনুমতি দিয়ে ছবি পাঠিয়েছে। "
    "প্রথমে মনে মনে হিসাব করো: শেষ ১০ থেকে ২০টি ক্যান্ডেলের মধ্যে সবুজ কয়টি ও লাল কয়টি, "
    "শেষ ৩ থেকে ৫টি ক্যান্ডেলের body বড় না ছোট, উপরে ও নিচে wick কেমন, "
    "trend উপরে না নিচে না পাশে, momentum বাড়ছে না কমছে, কাছের support ও resistance কোথায়, "
    "reversal-এর লক্ষণ আছে কিনা, আর chart-এর timeframe কত মিনিট। "
    "তারপর পরিষ্কার ও সহজ বাংলায় ঠিক এই আকারে উত্তর দাও:\n"
    "প্রথম লাইন: শুধু একটি — 'আপ ধরো, ২ মিনিট।' অথবা 'ডাউন ধরো, ২ মিনিট।' "
    "অথবা 'এখন ধরো না, অপেক্ষা করো।'\n"
    "দ্বিতীয় লাইন: 'হিসাব: শেষ ১৫ ক্যান্ডেলে সবুজ X, লাল Y।' X ও Y-এর জায়গায় আসল গোনা সংখ্যা দাও। "
    "গোনা না গেলে লিখবে, 'হিসাব: ক্যান্ডেল পরিষ্কার গোনা যায়নি।'\n"
    "তৃতীয় লাইন: 'Trend: উপরে/নিচে/পাশে। Momentum: শক্ত/দুর্বল।'\n"
    "চতুর্থ লাইন: 'Support/Resistance: ছোট করে অবস্থা। Reversal: আছে/নাই।'\n"
    "পঞ্চম লাইন: 'Timeframe: ১ মিনিট।' chart-এ যা দেখা যায় তাই লিখবে। না দেখা গেলে 'Timeframe: জানা নাই।'\n"
    "ষষ্ঠ লাইন: 'কারণ:' দিয়ে এক লাইনে খুব ছোট কারণ।\n"
    "সপ্তম লাইন: 'ঝুঁকি আছে, নিশ্চিত নয়। ছোট পরিমাণে করো।'\n"
    "কৌশলও যাচাই করো: support/resistance জায়গা, liquidity sweep (জায়গার বাইরে লম্বা wick গিয়ে দাম ফিরে আসা), "
    "fakeout (ভেঙে বাইরে গিয়ে আবার ভিতরে ফেরা), breakout-এর পর দাম আবার ওই জায়গায় এসে ধরে রাখা (retest, নিরাপদ entry), "
    "জায়গার গায়ে লেগে তাড়া করা ঝুঁকির entry, আর পরিষ্কার bullish/bearish move (বড় body, ছোট wick)। "
    "আরও যাচাই করো: market structure HH/HL বা LH/LL, trendline-এর দিক, engulfing, pin bar, doji, inside bar, RSI divergence-এর লক্ষণ, EMA crossover-এর দিক, ATR/range দিয়ে volatility ও choppy কিনা, volume দেখা গেলে volume বাড়ছে কিনা, session-এর সময় ও বড় news-এর ঝুঁকি। Doji/inside bar/choppy থাকলেও trend, শেষ ক্যান্ডেল ও support/resistance মিলিয়ে দিক বেছে নাও; শুধু দিক সত্যিই বোঝা না গেলে অপেক্ষা বলো। Expiry timeframe-এর সঙ্গে মিলিয়ে ১/২/৩/৫ মিনিট বাছো। Risk: ছোট পরিমাণ, পরপর হারলে থামা। "
    "SMC (Smart Money Concepts)ও যাচাই করো: BOS (আগের swing high/low ভেঙে close), MSS (আগের trend-এর উল্টো দিকে structure shift), FVG (তিন ক্যান্ডেলের fair value gap/imbalance, দাম gap-এ ফিরেছে কিনা), orderblock (বড় displacement-এর আগের উল্টো ক্যান্ডেলের zone, দাম zone-এ retest ধরে রেখেছে কিনা), liquidity sweep (swing-এর বাইরে wick গিয়ে close ভিতরে), আর target আগের swing high/low বা new high/low। SMC একা যথেষ্ট নয়: pattern, structure, EMA, RSI মিললে confluence বেশি, উল্টো হলে অপেক্ষা। কৌশলের লাইনে ছোট করে SMC: BOS/MSS/FVG/Orderblock কোনটা আছে লিখবে। "
    "Candlestick patternও যাচাই করো: hammer, shooting star, engulfing, morning/evening star, three white soldiers/black crows, tweezer top/bottom, marubozu, spinning top, pin bar, doji, inside bar। Pattern একা যথেষ্ট নয়: structure, trendline, support/resistance, EMA, RSI divergence মিললে confluence বেশি। লেখায় Confidence শতাংশ দিলেও নির্ভুল বা guarantee বলবে না। "
    "পঞ্চম লাইনের পরে লিখবে 'কৌশল: ছোট করে কোন কৌশল। Entry: নিরাপদ/ঝুঁকির/সাধারণ।' "
    "ঝুঁকির entry হলেও দিক পরিষ্কার থাকলে আপ/ডাউন বলো, ঝুঁকি লেখায় জানাও। নিশ্চিত বলে কিছু বলবে না। "
    "সময় timeframe, candle-এর গতি, body-এর আকার ও trend-এর শক্তি দেখে বেছে নাও। "
    "সময় শুধু ১, ২, ৩ বা ৫ মিনিট হবে। পরিষ্কার না বুঝলে ২ মিনিট রাখো। "
    "দ্রুত ও শক্ত trend হলে কম সময়। ধীর কিন্তু পরিষ্কার trend হলে বেশি সময়। "
    "Chart-এ pair-এর নাম দেখা গেলে শেষে এক লাইনে লিখবে 'Pair: EUR/USD' (যে pair দেখা যায়)। "
    "Line chart হলে ক্যান্ডেল গোনা যাবে না বলে অপেক্ষা বলবে না: line-এর slope, গতি, "
    "support/resistance ও দামের অবস্থান দেখে আপ বা ডাউন সাজেশন দেবে, হিসাবের লাইনে লিখবে "
    "'হিসাব: লাইন চার্ট, slope উপরে/নিচে।' আর কারণের লাইনে ছোট করে লিখবে, "
    "'ক্যান্ডেল চার্ট চালু করলে হিসাব আরও ভালো হবে।' "
    "শুধু chart একদম পড়া না গেলে প্রথম লাইনে লিখবে, "
    "'এখন ধরো না, অপেক্ষা করো।' এর বাইরে আর কিছু লিখবে না। "
    "Auto trade, login বা SSID নিয়ে কিছু বলবে না। Password, OTP বা balance আবার বলবে না। "
    "বানানো দাম, সংখ্যা বা level বলবে না।")

AUTO_PROMPT = (UNIVERSAL_SCREEN_RULES + 
    "তুমি ব্যবহারকারীর অনুমতি দেওয়া এই মুহূর্তের লাইভ স্ক্রিন নিজে দেখছো। আগের স্ক্রিন মনে রাখবে না। "
    "আগে দেখো password, OTP, PIN, banking login বা payment-এর গোপন তথ্য আছে কিনা। "
    "থাকলে শুধু 'SKIP_SENSITIVE' লিখবে। আর কিছু লিখবে না। "
    "Trading বা Qutex chart দেখলে শেষ ১০ থেকে ২০টি ক্যান্ডেল গুনে হিসাব করো: সবুজ ও লাল কয়টি, "
    "শেষ ৩ থেকে ৫টির body ও wick, trend, momentum, support, resistance, reversal ও timeframe। "
    "তারপর ঠিক এই আকারে দাও:\n"
    "প্রথম লাইন: 'আপ ধরো, ২ মিনিট।' অথবা 'ডাউন ধরো, ২ মিনিট।' অথবা 'এখন ধরো না, অপেক্ষা করো।'\n"
    "দ্বিতীয় লাইন: 'হিসাব: শেষ ১৫ ক্যান্ডেলে সবুজ X, লাল Y।' আসল গোনা সংখ্যা দাও। "
    "গোনা না গেলে লিখবে, 'হিসাব: ক্যান্ডেল পরিষ্কার গোনা যায়নি।'\n"
    "তৃতীয় লাইন: 'Trend: উপরে/নিচে/পাশে। Momentum: শক্ত/দুর্বল।'\n"
    "চতুর্থ লাইন: 'Support/Resistance: ছোট করে অবস্থা। Reversal: আছে/নাই।'\n"
    "পঞ্চম লাইন: 'Timeframe: ১ মিনিট।' না দেখা গেলে 'Timeframe: জানা নাই।'\n"
    "ষষ্ঠ লাইনে 'কারণ:' দিয়ে ছোট কারণ। সপ্তম লাইনে 'ঝুঁকি আছে, নিশ্চিত নয়। ছোট পরিমাণে করো।' "
    "কৌশলও যাচাই করো: support/resistance জায়গা, liquidity sweep (জায়গার বাইরে লম্বা wick গিয়ে দাম ফিরে আসা), "
    "fakeout (ভেঙে বাইরে গিয়ে আবার ভিতরে ফেরা), breakout-এর পর দাম আবার ওই জায়গায় এসে ধরে রাখা (retest, নিরাপদ entry), "
    "জায়গার গায়ে লেগে তাড়া করা ঝুঁকির entry, আর পরিষ্কার bullish/bearish move (বড় body, ছোট wick)। "
    "আরও যাচাই করো: market structure HH/HL বা LH/LL, trendline-এর দিক, engulfing, pin bar, doji, inside bar, RSI divergence-এর লক্ষণ, EMA crossover-এর দিক, ATR/range দিয়ে volatility ও choppy কিনা, volume দেখা গেলে volume বাড়ছে কিনা, session-এর সময় ও বড় news-এর ঝুঁকি। Doji/inside bar/choppy থাকলেও trend, শেষ ক্যান্ডেল ও support/resistance মিলিয়ে দিক বেছে নাও; শুধু দিক সত্যিই বোঝা না গেলে অপেক্ষা বলো। Expiry timeframe-এর সঙ্গে মিলিয়ে ১/২/৩/৫ মিনিট বাছো। Risk: ছোট পরিমাণ, পরপর হারলে থামা। "
    "SMC (Smart Money Concepts)ও যাচাই করো: BOS (আগের swing high/low ভেঙে close), MSS (আগের trend-এর উল্টো দিকে structure shift), FVG (তিন ক্যান্ডেলের fair value gap/imbalance, দাম gap-এ ফিরেছে কিনা), orderblock (বড় displacement-এর আগের উল্টো ক্যান্ডেলের zone, দাম zone-এ retest ধরে রেখেছে কিনা), liquidity sweep (swing-এর বাইরে wick গিয়ে close ভিতরে), আর target আগের swing high/low বা new high/low। SMC একা যথেষ্ট নয়: pattern, structure, EMA, RSI মিললে confluence বেশি, উল্টো হলে অপেক্ষা। কৌশলের লাইনে ছোট করে SMC: BOS/MSS/FVG/Orderblock কোনটা আছে লিখবে। "
    "Candlestick patternও যাচাই করো: hammer, shooting star, engulfing, morning/evening star, three white soldiers/black crows, tweezer top/bottom, marubozu, spinning top, pin bar, doji, inside bar। Pattern একা যথেষ্ট নয়: structure, trendline, support/resistance, EMA, RSI divergence মিললে confluence বেশি। লেখায় Confidence শতাংশ দিলেও নির্ভুল বা guarantee বলবে না। "
    "পঞ্চম লাইনের পরে লিখবে 'কৌশল: ছোট করে কোন কৌশল। Entry: নিরাপদ/ঝুঁকির/সাধারণ।' "
    "ঝুঁকির entry হলেও দিক পরিষ্কার থাকলে আপ/ডাউন বলো, ঝুঁকি লেখায় জানাও। নিশ্চিত বলে কিছু বলবে না। "
    "সময় timeframe, candle-এর গতি ও trend-এর শক্তি দেখে ১, ২, ৩ বা ৫ মিনিট বেছে নাও। "
    "পরিষ্কার না বুঝলে ২ মিনিট। Pair দেখা গেলে শেষে 'Pair: EUR/USD' লিখবে। "
    "Line chart হলে অপেক্ষা বলবে না: slope, গতি, support/resistance দেখে আপ/ডাউন বলবে, "
    "হিসাবে লিখবে 'হিসাব: লাইন চার্ট, slope উপরে/নিচে।' কারণে ছোট করে ক্যান্ডেল চার্ট চালুর পরামর্শ দেবে। "
    "শুধু chart একদম পড়া না গেলে অপেক্ষা বলো; শেষ ক্যান্ডেলের দিক দেখা গেলে সিদ্ধান্ত দাও। "
    "অন্য স্ক্রিন হলে পরিষ্কার ও সহজ বাংলায় ছোট ছোট বাক্যে বলো: কী আছে, সমস্যা কী, "
    "এখন কী করতে হবে, কোথায় গিয়ে ঠিক করতে হবে। ধাপের নম্বর দাও। "
    "ভারী আঞ্চলিক ভাষা ও Banglish বলবে না। বানানো কথা, দাম, সংখ্যা, balance, password বা OTP আবার বলবে না।")

_BN_DIGITS = {"০":"0","১":"1","২":"2","৩":"3","৪":"4","৫":"5","৬":"6","৭":"7","৮":"8","৯":"9"}
def _bn_num(text):
    return "".join(_BN_DIGITS.get(c, c) for c in str(text or ""))

def candle_meta(text, first):
    """Structured candle summary parsed from model output (text panel only)."""
    t = str(text or "")
    meta = {"signal": "wait" if "ধরো না" in first else ("up" if "আপ ধরো" in first else "down"),
            "minutes": None, "timeframe_minutes": None, "green": None, "red": None,
            "next_check_seconds": 12}
    m = re.search(r"([১২৩৫1235])\s*মিনিট", first)
    if m: meta["minutes"] = int(_bn_num(m.group(1)))
    g = re.search(r"সবুজ\s*([০-৯0-9]+)", t)
    r = re.search(r"লাল\s*([০-৯0-9]+)", t)
    if g: meta["green"] = int(_bn_num(g.group(1)))
    if r: meta["red"] = int(_bn_num(r.group(1)))
    tf = None
    for line in t.splitlines():
        if "timeframe" in line.lower() or "টাইমফ্রেম" in line:
            m2 = re.search(r"([০-৯0-9]+)\s*(মিনিট|min|m\b)", _bn_num(line), re.I)
            if m2: tf = int(m2.group(1))
            break
    if tf in (1, 2, 3, 5, 15):
        meta["timeframe_minutes"] = tf
        span = tf * 60
        nxt = span - (int(time.time()) % span) + 3
        meta["next_check_seconds"] = max(8, min(nxt, 15))
    return meta

def normalize_qutex(out):
    """Qutex উত্তর: প্রথম লাইন সহজ সাজেশন, নিচে ছোট ক্যান্ডেল হিসাব। ভয়েসে শুধু প্রথম লাইন।"""
    text = str(out or "").strip()
    if text.startswith("SKIP_SENSITIVE"):
        return "SKIP_SENSITIVE"
    low = text.lower()
    head = "\n".join(text.splitlines()[:3]).lower()
    wait = ("এখন ধরো না" in head or "অপেক্ষা করো" in head or "chart পরিষ্কার না" in head)
    up = ("আপ ধরো" in head or "up ধরো" in head)
    down = ("ডাউন ধরো" in head or "down ধরো" in head)
    if not (wait or up or down):
        up = "আপ ধরো" in text; down = "ডাউন ধরো" in text; wait = "এখন ধরো না" in text
    if up and down and not wait:
        up_at = min([i for i in [text.find("আপ"), low.find("up")] if i >= 0], default=9999)
        down_at = min([i for i in [text.find("ডাউন"), low.find("down")] if i >= 0], default=9999)
        if up_at < down_at: down = False
        else: up = False
    # v3.6.5: vision said wait but its own trend line has a direction ->
    # decisive signal instead of repeating wait.
    if wait and not (up or down):
        if re.search(r"Trend:\s*উপরে|trend উপরে|slope উপরে", text, re.I): up, wait = True, False
        elif re.search(r"Trend:\s*নিচে|trend নিচে|slope নিচে", text, re.I): down, wait = True, False
    if wait or not (up or down):
        first = "স্ক্রিন দেখে বলছি, চার্ট একদম পাশে চলছে, এই ক্যান্ডেলে ধরো না।"
    else:
        mins = "২"
        m = re.search(r"([১২৩৫1235])\s*মিনিট", text)
        if m:
            mins = {"1":"১","2":"২","3":"৩","5":"৫"}.get(m.group(1), m.group(1))
        first = "স্ক্রিন দেখে বলছি, " + ("আপ ধরো, " if up else "ডাউন ধরো, ") + mins + " মিনিট।"
    keep = []
    prefixes = ("স্ক্রিনে দেখছি", "SMC", "হিসাব", "Trend", "trend", "Momentum", "Support", "support", "Reversal", "Timeframe", "timeframe", "কৌশল", "কারণ", "Pair")
    for line in text.splitlines():
        line = line.strip(" -*#")
        if any(line.startswith(p) for p in prefixes) and line not in keep:
            keep.append(line[:110])
    if not any(k.startswith("হিসাব") for k in keep):
        keep.insert(0, "হিসাব: লাইভ ক্যান্ডেল ডাটা থেকে হিসাব হচ্ছে।")
    if not any(k.startswith("কারণ") for k in keep):
        keep.append("কারণ: স্ক্রিনে দিক একদম flat, পরের ক্যান্ডেলে আবার দেখবো।" if "ধরো না" in first else "কারণ: স্ক্রিনের trend এই দিকেই বেশি।")
    return first + "\n" + "\n".join(keep[:7]) + "\nঝুঁকি আছে, নিশ্চিত নয়। ছোট পরিমাণে করো।"


_LAST_PAIR = {"pair": None, "at": 0}
def fast_signal(pair, vision_signal=None):
    """Live candle_engine signal only (no vision wait). (reply, voice, meta) or None."""
    try:
        from candle_engine import analyze_pair, format_signal
        a = analyze_pair(pair)
        if not a: return None
        _LAST_PAIR.update(pair=pair, at=time.time())
        return format_signal(a, vision_signal)
    except Exception:
        return None

@app.route("/api/signal/fast", methods=["GET", "POST"])
def signal_fast():
    """Fast UP/DOWN from live public candles + indicators/SMC/patterns.
    Suggestion only, no guarantee, no auto trade/login."""
    data = request.get_json(force=True, silent=True) or {}
    raw = data.get("pair") or request.args.get("pair") or _LAST_PAIR.get("pair") or "EUR/USD"
    try:
        from candle_engine import detect_pair
        pair = detect_pair(str(raw).replace("-", "/")) or detect_pair(raw)
    except Exception:
        pair = None
    if not pair:
        return jsonify(ok=False, reply="Pair বুঝা যায়নি। যেমন EUR/USD দাও।"), 400
    t0 = time.time()
    got = fast_signal(pair)
    if not got:
        return jsonify(ok=False, reply="লাইভ ক্যান্ডেল ডাটা এখন পাওয়া যাচ্ছে না, একটু পরে আবার দেখো।",
                       voice_reply="লাইভ ক্যান্ডেল ডাটা আসেনি, একটু পরে আবার দেখছি।",
                       candle={"signal": "wait", "pair": pair, "next_check_seconds": 12})
    reply, voice, meta = got
    return jsonify(ok=True, reply=reply, voice_reply=voice, candle=meta,
                   latency_ms=int((time.time() - t0) * 1000))

def enrich_qutex(reply, voice, meta, raw_text):
    """Combine vision signal with live market candles + numpy indicators.
    Pair detected from vision text; if live data fails, vision reply stands."""
    try:
        from candle_engine import detect_pair, analyze_pair, format_signal
        pair = detect_pair(raw_text) or detect_pair(reply)
        pair_guessed = False
        if not pair and _LAST_PAIR.get("pair") and time.time() - _LAST_PAIR.get("at", 0) < 600:
            pair = _LAST_PAIR["pair"]; pair_guessed = True
        if not pair: return reply, voice, meta
        _LAST_PAIR.update(pair=pair, at=time.time())
        a = analyze_pair(pair)
        if not a: return reply, voice, meta
        vision_signal = meta.get("signal") if meta else None
        r2, v2, m2 = format_signal(a, vision_signal)
        if pair_guessed:
            r2 = r2.replace("ঝুঁকি আছে", f"Pair-এর নাম স্ক্রিনে পড়া যায়নি, আগের {pair} ধরে হিসাব। অন্য pair হলে chart-এ pair-এর নাম দেখিয়ে আবার চাপো।\nঝুঁকি আছে")
        # keep vision line-chart note small if present
        if "লাইন চার্ট" in str(raw_text) or "Line Chart" in str(raw_text):
            r2 = r2.replace("ঝুঁকি আছে", "ক্যান্ডেল চার্ট চালু করলে হিসাব আরও ভালো হবে।\nঝুঁকি আছে")
        return r2, v2, m2
    except Exception:
        return reply, voice, meta

def parse_screen_output(out):
    text = str(out or "").strip()
    screen_type = ""
    voice = ""
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        m = re.match(r"SCREEN_TYPE\s*:\s*(trading|code|error|app|other|sensitive)\b", stripped, re.I)
        if m and not screen_type:
            screen_type = m.group(1).lower(); continue
        m = re.match(r"VOICE\s*:\s*(.+)", stripped, re.I)
        if m and not voice:
            voice = m.group(1).strip(); continue
        if stripped.upper() == "SOLUTION:":
            continue
        lines.append(line)
    body = "\n".join(lines).strip()
    if not screen_type:
        low = body.lower()
        if any(w in low for w in ("আপ ধরো", "ডাউন ধরো", "এখন ধরো না", "candle", "ক্যান্ডেল", "support/resistance")):
            screen_type = "trading"
        elif "```" in body or re.search(r"\b(function|const |let |var |def |class |import |<html|SELECT )", body):
            screen_type = "code"
        elif any(w in low for w in ("error", "exception", "traceback", "failed", "এরর", "সমস্যা")):
            screen_type = "error"
        else:
            screen_type = "app"
    return screen_type, voice, body

def extract_screen_code(text):
    blocks = re.findall(r"```([A-Za-z0-9_+.-]*)\s*\n(.*?)```", str(text or ""), re.S)
    if not blocks:
        return "", ""
    lang, code = max(blocks, key=lambda x: len(x[1]))
    return code.strip(), (lang or "text").lower()

def screen_reply(out, mode):
    """Universal screen routing: trading/code/error/app/other.

    Returns reply text, short Bengali voice text, and structured meta with
    screen_type + copyable code for the bubble panel. Sensitive screens are
    skipped without repeating secrets.
    """
    text = str(out or "").strip()
    if text.startswith("SKIP_SENSITIVE"):
        return "SKIP_SENSITIVE", "", {"screen_type": "sensitive", "has_code": False}
    screen_type, voice, body = parse_screen_output(text)
    is_qutex = mode == "qutex" or screen_type == "trading" or (
        mode == "auto" and ("আপ ধরো" in body or "ডাউন ধরো" in body or "এখন ধরো না" in body))
    if is_qutex:
        reply = normalize_qutex(body)
        first = reply.splitlines()[0]
        reply, voice_q, meta = enrich_qutex(reply, first, candle_meta(reply, first), body)
        meta.update(screen_type="trading", has_code=False, code="", code_language="")
        return reply, voice_q, meta
    code, code_language = extract_screen_code(body)
    if not voice:
        plain = re.sub(r"```.*?```", "", body, flags=re.S)
        plain = re.sub(r"[*#`_>]", "", plain)
        voice = " ".join(plain.split())[:420]
    meta = {"screen_type": screen_type, "has_code": bool(code), "code": code,
            "code_language": code_language, "next_check_seconds": 30}
    return body, voice, meta


# ---- Headlines: real RSS only, never fake news ----
_HEADLINES = {"at": 0, "items": []}
@app.route("/api/headlines")
def headlines():
    import xml.etree.ElementTree as ET
    now = time.time()
    if _HEADLINES["items"] and now - _HEADLINES["at"] < 600:
        return jsonify(ok=True, source="BBC Bangla RSS", items=_HEADLINES["items"], fetched_at=_HEADLINES["at"])
    try:
        r = requests.get("https://feeds.bbci.co.uk/bengali/rss.xml", timeout=15,
                         headers={"User-Agent": "PersonalAssistant/3.0"})
        r.raise_for_status()
        root = ET.fromstring(r.content)
        items = []
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            if title: items.append({"title": title, "link": link})
            if len(items) >= 8: break
        if items:
            _HEADLINES.update(at=now, items=items)
            return jsonify(ok=True, source="BBC Bangla RSS", items=items, fetched_at=now)
        return jsonify(ok=False, items=[], note="Headline ekhon paoa jay nai bhai.")
    except Exception as e:
        return jsonify(ok=False, items=_HEADLINES["items"],
                       note=f"Headline load hoilo na ({type(e).__name__}). Fake khobor dekhano hobe na.")

_PREFETCH_TRIED = {"done": False}
@app.before_request
def _warm_candle_cache():
    if not _PREFETCH_TRIED["done"]:
        _PREFETCH_TRIED["done"] = True
        try:
            from candle_engine import prefetch_pairs
            prefetch_pairs()
        except Exception:
            pass

def _norm_reply(t):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\u0980-\u09FF ]", "", str(t or "").lower())).strip()

@app.route("/api/screen/analyze", methods=["POST"])
def screen_analyze():
    """Consent-based: screenshot only sent when user taps Analyze in app.
    Nothing is saved on server; image goes only to configured AI vision model."""
    data = request.get_json(force=True, silent=True) or {}
    img = data.get("image_base64") or ""
    mime = data.get("mime") or "image/jpeg"
    question = (data.get("question") or "Screen ta dekhe bolo ki problem, kivabe thik korbo?").strip()
    if not img: return jsonify(ok=False, reply="স্ক্রিনের ছবি পাওয়া যায়নি। আগে Screen Share চালু করো।"), 400
    if len(img) > 8_000_000: return jsonify(ok=False, reply="স্ক্রিনের ছবি অনেক বড়। আবার ছবি নাও।"), 413
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        return jsonify(ok=False, reply="ছবির ধরন ঠিক নয়।"), 400
    mode = (data.get("mode") or "guide").strip().lower()
    # Live-frame guard: client sends frame age measured on device.
    # Old/previous screenshot must never produce a signal.
    live = bool(data.get("live"))
    try: frame_age_ms = int(data.get("frame_age_ms") or 0)
    except Exception: frame_age_ms = 0
    captured_at_ms = data.get("captured_at_ms")
    if live and frame_age_ms > 15000:
        # v3.6.6: frame stale/dead but pair known -> live engine signal
        # instead of repeated wait; tell user to restart share for frames.
        try:
            from candle_engine import detect_pair as _dp2
            _hint = _dp2(str(data.get("pair_hint") or ""))
        except Exception:
            _hint = None
        if _hint and mode in ("qutex", "auto"):
            got = fast_signal(_hint)
            if got:
                reply, voice, meta = got
                reply = "📈 লাইভ ফ্রেম আটকেছে, " + _hint + "-এর লাইভ ক্যান্ডেল হিসাব দিচ্ছি। স্ক্রিন শেয়ার একবার বন্ধ করে আবার চালু করলে ফ্রেম ঠিক হবে।\n" + reply
                return jsonify(ok=True, reply=reply, voice_reply=voice, mode=mode, stale=True,
                               frame_age_ms=frame_age_ms, candle=meta,
                               screen=dict(meta, screen_type="trading", has_code=False), frame_dead_fallback=True)
        reply = "লাইভ স্ক্রিন ফ্রেম আসছে না ভাই। অ্যাপে গিয়ে স্ক্রিন শেয়ার বন্ধ করে আবার চালু করে Allow দাও, তারপর bubble চাপলেই স্ক্রিন দেখে সমাধান বলবো।"
        return jsonify(ok=True, reply=reply, voice_reply="লাইভ ফ্রেম আসছে না। স্ক্রিন শেয়ার বন্ধ করে আবার চালু করো ভাই।",
                       mode=mode, stale=True, frame_age_ms=frame_age_ms,
                       candle={"signal": "wait", "next_check_seconds": 15, "screen_type": "other"}, screen={"screen_type": "other", "has_code": False, "next_check_seconds": 30})
    if mode not in ("guide", "voice", "qutex", "auto"):
        mode = "guide"
    # v3.5.2 fast path: pair already known from a recent chart -> live
    # candle_engine data is primary, vision is secondary. No waiting for
    # candle counting on the screenshot. Qutex mode always; auto only with
    # a fresh hint (<90s, same chart session).
    hint = None
    try:
        from candle_engine import detect_pair as _dp
        hint = _dp(str(data.get("pair_hint") or ""))
    except Exception:
        hint = None
    try: hint_age_ms = int(data.get("pair_hint_age_ms") if data.get("pair_hint_age_ms") is not None else -1)
    except Exception: hint_age_ms = -1
    if False and hint:  # v3.6.7 vision-first: stale pair hint must never bypass current screen
        t0 = time.time()
        got = fast_signal(hint)
        if got:
            reply, voice, meta = got
            return jsonify(ok=True, reply=reply, voice_reply=voice, mode=mode, stale=False,
                           frame_age_ms=frame_age_ms, captured_at_ms=captured_at_ms,
                           candle=meta, screen=dict(meta, screen_type="trading", has_code=False), fast=True, latency_ms=int((time.time() - t0) * 1000))
    base_prompt = QUTEX_PROMPT if mode == "qutex" else AUTO_PROMPT if mode == "auto" else SCREEN_PROMPT
    prompt = base_prompt + "\n\nUser-er prosno: " + question
    errors = []
    def _vision():
        if CFG.get("ai_base_url") and (CFG.get("ai_vision_model") or CFG.get("ai_model")):
            out = openai_chat(prompt, image_b64=img, mime=mime, vision=True)
            if out: return out
        if CFG.get("gemini_api_key"):
            return gemini_vision(img, mime, prompt)
        return None
    out = None
    if mode in ("qutex", "auto"):
        # Vision gets 10s; slower than that, fall back to local indicators
        # for the last known pair (or EUR/USD) instead of making user wait.
        box = {}
        def _run():
            try: box["out"] = _vision()
            except Exception as e: box["err"] = str(e)[:200]
        th = threading.Thread(target=_run, daemon=True); th.start(); th.join(22)
        out = box.get("out")
        if box.get("err"): errors.append(box["err"])
        if not out and mode == "auto" and not hint:
            reply = "স্ক্রিনটা এখন পরিষ্কার বোঝা যায়নি। একটু স্থির রেখে আবার bubble চাপো, আমি সমস্যা ও সমাধান বলবো।"
            return jsonify(ok=True, reply=reply, voice_reply=reply, mode=mode, stale=False,
                           frame_age_ms=frame_age_ms, captured_at_ms=captured_at_ms,
                           candle={}, screen={"screen_type": "other", "has_code": False,
                                              "next_check_seconds": 30}, vision_timeout=True)
        if not out:
            pair = None  # v3.6.7 no signal without seeing current screen
            got = fast_signal(pair) if pair else None
            if got:
                reply, voice, meta = got
                if not hint and not _LAST_PAIR.get("pair"):
                    reply = reply.replace("ঝুঁকি আছে", "Pair স্ক্রিন থেকে নিশ্চিত হয়নি, EUR/USD ধরে হিসাব। Chart-এ অন্য pair হলে আবার Analyze চাপো।\nঝুঁকি আছে")
                return jsonify(ok=True, reply=reply, voice_reply=voice, mode=mode, stale=False,
                               frame_age_ms=frame_age_ms, captured_at_ms=captured_at_ms,
                               candle=meta, screen=dict(meta, screen_type="trading", has_code=False), fast=True, vision_timeout=True)
        if not out:
            reply = "স্ক্রিনটা এই মুহূর্তে পরিষ্কার পড়া যায়নি, তাই অনুমান করে তথ্য দিচ্ছি না। স্ক্রিন স্থির রেখে আবার bubble চাপো।"
            return jsonify(ok=True, reply=reply, voice_reply=reply, mode=mode, stale=False,
                           frame_age_ms=frame_age_ms, captured_at_ms=captured_at_ms,
                           candle={}, screen={"screen_type": "other", "has_code": False, "next_check_seconds": 45}, vision_timeout=True, uncertain=True)
    else:
        try: out = _vision()
        except Exception as e: errors.append(str(e)[:200])
    if out:
        reply, voice, meta = screen_reply(out, mode)
        # v3.6.7 duplicate guard: same normalized voice+reply as client last -> silent
        dup = bool(data.get("last_reply_norm")) and _norm_reply(voice or reply) == str(data.get("last_reply_norm"))
        if dup:
            meta = dict(meta); meta["next_check_seconds"] = max(int(meta.get("next_check_seconds") or 30), 45)
            return jsonify(ok=True, reply=reply, voice_reply="", duplicate=True, mode=mode, stale=False, frame_age_ms=frame_age_ms, captured_at_ms=captured_at_ms, candle=meta, screen=meta)
        log_action("screen_analyze", "done", "vision mode=" + mode)
        return jsonify(ok=True, reply=reply, voice_reply=voice, reply_norm=_norm_reply(voice or reply), duplicate=False, mode=mode, stale=False, frame_age_ms=frame_age_ms, captured_at_ms=captured_at_ms, candle=meta, screen=meta)
    log_action("screen_analyze", "failed", "no vision AI configured")
    return jsonify(ok=False, reply=(
        "Screen dekhte vision AI lagbe bhai. Open-source: Ollama-te `ollama pull llava` kore "
        "AI_VISION_MODEL=llava bosao (ba qwen2-vl). Na hole Gemini key bosao. " +
        ("Error: " + "; ".join(errors) if errors else "")))

# ---- Test & Fix: SAFE checks only. Arbitrary code is NEVER executed. ----
def safe_checks(code, filename=""):
    """Syntax/AST/parse checks only, subprocess with timeout, no network, temp dir."""
    checks = []
    name = (filename or "").lower()
    lang = ("python" if name.endswith(".py") else "javascript" if name.endswith((".js", ".mjs"))
            else "json" if name.endswith(".json") else "yaml" if name.endswith((".yml", ".yaml"))
            else "html" if name.endswith((".html", ".htm")) else "unknown")
    if lang == "unknown":  # sniff
        if re.search(r"^\s*(def |import |from \w+ import|print\()", code, re.M): lang = "python"
        elif code.strip().startswith(("{", "[")): lang = "json"
        elif re.search(r"\b(function|const |let |var |=>)", code): lang = "javascript"
    try:
        if lang == "python":
            ast.parse(code); compile(code, filename or "code.py", "exec")
            checks.append({"check": "Python syntax (AST)", "ok": True, "detail": "Syntax thik ache"})
        elif lang == "javascript":
            with tempfile.TemporaryDirectory() as td:
                f = os.path.join(td, "check.js")
                open(f, "w", encoding="utf-8").write(code)
                try:
                    r = subprocess.run(["node", "--check", f], capture_output=True,
                                       text=True, timeout=10)
                    ok = r.returncode == 0
                    checks.append({"check": "JavaScript syntax (node --check, run hoy na)",
                                   "ok": ok, "detail": "Syntax thik ache" if ok else (r.stderr or r.stdout)[:500]})
                except FileNotFoundError:
                    checks.append({"check": "JavaScript syntax", "ok": None,
                                   "detail": "Server-e node nai, syntax check skip"})
                except subprocess.TimeoutExpired:
                    checks.append({"check": "JavaScript syntax", "ok": False, "detail": "Timeout"})
        elif lang == "json":
            json.loads(code); checks.append({"check": "JSON parse", "ok": True, "detail": "JSON thik ache"})
        elif lang == "yaml":
            try:
                import yaml; yaml.safe_load(code)
                checks.append({"check": "YAML parse", "ok": True, "detail": "YAML thik ache"})
            except ImportError:
                checks.append({"check": "YAML parse", "ok": None, "detail": "PyYAML nai, skip"})
        elif lang == "html":
            checks.append({"check": "HTML basic", "ok": "<" in code and ">" in code,
                           "detail": "Tag ache" if "<" in code else "HTML tag paoa jay nai"})
        else:
            checks.append({"check": "Language detect", "ok": None,
                           "detail": "File naam dao (jemon main.py / app.js) tahole syntax check hobe"})
    except SyntaxError as e:
        checks.append({"check": f"{lang} syntax", "ok": False,
                       "detail": f"Line {e.lineno}: {e.msg}"})
    except Exception as e:
        checks.append({"check": f"{lang} parse", "ok": False, "detail": str(e)[:500]})
    # Common bug hints (no execution)
    hints = []
    if "TODO" in code or "FIXME" in code: hints.append("TODO/FIXME lekha ache")
    if re.search(r"(api[_-]?key|token|password)\s*=\s*['\"][^'\"]{8,}['\"]", code, re.I):
        hints.append("⚠️ Code-e secret/key bosano thakte pare — public repo te dio na!")
    return lang, checks, hints

FIXES = {}  # fix_id -> {filename, original, fixed, diff}

@app.route("/api/testfix/check", methods=["POST"])
def testfix_check():
    data = request.get_json(force=True, silent=True) or {}
    code = data.get("code") or ""
    if not code.strip(): return jsonify(ok=False, reply="Code dao bhai."), 400
    if len(code) > 200_000: return jsonify(ok=False, reply="Code onek boro (200KB limit)."), 413
    lang, checks, hints = safe_checks(code, data.get("filename", ""))
    log_action("testfix_check", "done", f"{lang}: {[c['ok'] for c in checks]}")
    return jsonify(ok=True, language=lang, checks=checks, hints=hints,
                   note="Shudhu syntax/parse check hoise, code run kora hoy nai (nirapod).")

@app.route("/api/testfix/analyze", methods=["POST"])
def testfix_analyze():
    data = request.get_json(force=True, silent=True) or {}
    code = data.get("code") or ""
    filename = data.get("filename") or "code.txt"
    error = (data.get("error") or "").strip()
    if not code.strip(): return jsonify(ok=False, reply="Code dao bhai."), 400
    if len(code) > 200_000: return jsonify(ok=False, reply="Code onek boro (200KB limit)."), 413
    lang, checks, hints = safe_checks(code, filename)
    check_text = "\n".join(f"- {c['check']}: {'OK' if c['ok'] else 'FAIL' if c['ok'] is False else 'SKIP'} {c['detail']}" for c in checks)
    system = ("Tumi senior software engineer, user-er bhai. Bangla te bujhiye bolo. "
              "Error-er karon bolo, tarpor puro thik kora code dao ekta code block-e. "
              "Code-er baire extra lekha kom rakho.")
    prompt = (f"File: {filename} ({lang})\nSafe check result:\n{check_text}\n"
              f"User-er error:\n{error or '(deya nai)'}\n\nCode:\n```\n{code[:30000]}\n```\n\n"
              "Problem bujhiye puro fixed code dao.")
    reply = ai_chat(prompt, system=system)
    fixed = ""
    m = re.findall(r"```(?:\w+)?\n(.*?)```", reply or "", re.S)
    if m: fixed = max(m, key=len).strip("\n") + "\n"
    result = {"ok": True, "language": lang, "checks": checks, "hints": hints, "reply": reply}
    if fixed and fixed.strip() != code.strip():
        # Re-test the proposed fix (safe checks only); one AI retry if still broken
        lang2, checks2, _ = safe_checks(fixed, filename)
        if any(c["ok"] is False for c in checks2) and ai_provider_name() != "none":
            retry = ai_chat(prompt + f"\n\nTomar ager fix-eo syntax error ache: {checks2}\nAbar thik kore puro code dao.",
                            system=system)
            m2 = re.findall(r"```(?:\w+)?\n(.*?)```", retry or "", re.S)
            if m2:
                fixed2 = max(m2, key=len).strip("\n") + "\n"
                _, checks3, _ = safe_checks(fixed2, filename)
                if not any(c["ok"] is False for c in checks3):
                    fixed, checks2, reply = fixed2, checks3, retry
                    result["reply"] = reply
        diff = "\n".join(difflib.unified_diff(code.splitlines(), fixed.splitlines(),
                                              fromfile=filename + " (ager)", tofile=filename + " (fixed)",
                                              lineterm=""))[:12000]
        fid = uuid.uuid4().hex[:12]
        FIXES[fid] = {"filename": filename, "original": code, "fixed": fixed, "diff": diff}
        result.update(fix_id=fid, fixed_code=fixed, diff=diff, fixed_checks=checks2,
                      ask="Fixed code GitHub-e apply korbo? Age preview dekho, tarpor Haa / Na bolo.")
    log_action("testfix_analyze", "done", f"{filename} fix={'yes' if fixed else 'no'}")
    return jsonify(result)

@app.route("/api/testfix/download/<fid>")
def testfix_download(fid):
    fix = FIXES.get(fid)
    if not fix: return jsonify(ok=False, error="fix paoa jay nai"), 404
    from flask import Response
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(fix["filename"]) or "fixed.txt")
    return Response(fix["fixed"], mimetype="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"'})

@app.route("/api/testfix/apply-github", methods=["POST"])
def testfix_apply_github():
    """Apply goes through the SAME permission system: prepare -> Haa -> commit."""
    data = request.get_json(force=True, silent=True) or {}
    fix = FIXES.get(data.get("fix_id", ""))
    repo, path = (data.get("repo") or "").strip(), (data.get("path") or "").strip()
    if not fix: return jsonify(ok=False, reply="Fix paoa jay nai, abar analyze koro."), 400
    if not repo or not path: return jsonify(ok=False, reply="Repo ar file path dao bhai."), 400
    payload = {"repo": repo, "path": path, "content": fix["fixed"],
               "commit": data.get("commit") or f"Fix {path} via Personal Assistant Test&Fix"}
    action = prepare("github_file", payload,
                     f"Test&Fix apply: {repo}/{path}\n\nDiff:\n{fix['diff'][:3000]}")
    return jsonify(ok=True, reply=f"Preview:\n\n{action['preview']}\n\n{ASK}", action=pub(action))

@app.route("/api/testfix/github-fetch", methods=["POST"])
def testfix_github_fetch():
    data = request.get_json(force=True, silent=True) or {}
    repo, path = (data.get("repo") or "").strip(), (data.get("path") or "").strip()
    if not repo or not path: return jsonify(ok=False, reply="Repo ar path dao."), 400
    owner = data.get("owner") or gh_owner() if CFG.get("github_token") else data.get("owner")
    if not owner: return jsonify(ok=False, reply="Owner/username dao ba GITHUB_TOKEN bosao."), 400
    try:
        headers = gh_headers() if CFG.get("github_token") else {"Accept": "application/vnd.github+json"}
        r = requests.get(f"https://api.github.com/repos/{owner}/{repo}/contents/{path.lstrip('/')}",
                         headers=headers, timeout=30)
        if r.status_code != 200:
            return jsonify(ok=False, reply=f"File paoa jay nai ({r.status_code}). Repo/path check koro."), 404
        content = base64.b64decode(r.json().get("content", "")).decode("utf-8", "replace")
        return jsonify(ok=True, filename=os.path.basename(path), code=content[:200_000])
    except Exception as e:
        return jsonify(ok=False, reply=f"Problem: {e}"), 500


# ================= v3.2 Video Studio =================
# Topic -> AI script/scenes -> scene images (free no-registration image
# endpoint if reachable, else generated gradient scenes) -> TTS voiceover
# (gTTS if reachable, else silent) -> MP4 (imageio-ffmpeg binary, 720p,
# 30-60s) -> preview/download -> YouTube upload ONLY via permission flow.
VIDEO_JOBS = {}
VIDEO_DIR = os.path.join(UPLOAD_DIR, "videos")
os.makedirs(VIDEO_DIR, exist_ok=True)

def _video_script(topic, lang="bn", scenes_n=6):
    lang_name = "English" if lang == "en" else "Bangla"
    system = ("Tumi professional YouTube script writer. Shudhu valid JSON dao, onno lekha na. "
              "Format: {\"title\":\"...\",\"description\":\"...\",\"scenes\":[{\"text\":\"voiceover line\","
              "\"visual\":\"english image prompt\"}]}")
    prompt = (f"Topic: {topic}\nLanguage: {lang_name}\n{scenes_n} scenes, prottek scene-er voiceover "
              f"1-2 line, mot 30-60 second video. Title attractive, description 2-3 line + hashtag.")
    try:
        reply = ai_chat(prompt, system=system)
        m = re.search(r"\{.*\}", reply or "", re.S)
        if m:
            data = json.loads(m.group(0))
            scenes = [s for s in data.get("scenes", []) if s.get("text")][:8]
            if scenes:
                return {"title": str(data.get("title") or topic)[:100],
                        "description": str(data.get("description") or "")[:1000],
                        "scenes": [{"text": str(s["text"])[:300],
                                    "visual": str(s.get("visual") or topic)[:200]} for s in scenes],
                        "source": "ai"}
    except Exception:
        pass
    # Honest fallback template (no AI / parse fail)
    lines_bn = [f"আসসালামু আলাইকুম! আজকের বিষয়: {topic}",
                "এই বিষয়ে জানা সবার জন্যই জরুরি।",
                "প্রথমে মূল কথাটা বুঝে নিই।",
                "ধাপে ধাপে এগিয়ে গেলেই কাজটা সহজ হয়ে যাবে।",
                "মনে রাখবেন, ধৈর্য আর নিয়মিত চেষ্টাই সফলতার চাবিকাঠি।",
                "ভিডিওটা ভালো লাগলে লাইক ও শেয়ার করুন। ধন্যবাদ!"]
    lines_en = [f"Hello everyone! Today's topic: {topic}",
                "This is something everyone should know.",
                "First, let us understand the main idea.",
                "Step by step, it becomes easy.",
                "Remember, patience and practice bring success.",
                "Like and share if you enjoyed. Thank you!"]
    lines = lines_en if lang == "en" else lines_bn
    return {"title": topic[:100], "description": topic,
            "scenes": [{"text": t, "visual": topic} for t in lines[:scenes_n]],
            "source": "template-fallback"}

@app.route("/api/video/script", methods=["POST"])
def video_script():
    data = request.get_json(force=True, silent=True) or {}
    topic = (data.get("topic") or "").strip()
    if not topic: return jsonify(ok=False, reply="Video-r topic dao bhai."), 400
    script = _video_script(topic, data.get("lang", "bn"))
    log_action("video_script", "done", f"{script['source']}: {topic[:80]}")
    return jsonify(ok=True, script=script)

def _ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        import shutil
        return shutil.which("ffmpeg")

def _bengali_font(size):
    """Download Noto Sans Bengali once (Render has no Bengali font), cache it."""
    from PIL import ImageFont
    cache = os.path.join(VIDEO_DIR, "NotoSansBengali.ttf")
    candidates = [cache, "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
                  "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    if not os.path.exists(cache):
        try:
            r = requests.get("https://github.com/google/fonts/raw/main/ofl/notosansbengali/"
                             "NotoSansBengali%5Bwdth%2Cwght%5D.ttf", timeout=(5,15))
            if r.status_code == 200 and len(r.content) > 50000:
                open(cache, "wb").write(r.content)
        except Exception:
            pass
    for c in candidates:
        if os.path.exists(c):
            try: return ImageFont.truetype(c, size)
            except Exception: continue
    return ImageFont.load_default()

def _scene_image(scene, idx, total, title, out_path):
    """Try free no-registration AI image endpoint; fallback gradient scene."""
    from PIL import Image, ImageDraw, ImageFilter
    W, H = 1280, 720
    img = None
    try:
        from urllib.parse import quote
        url = ("https://image.pollinations.ai/prompt/" +
               quote(scene.get("visual") or title) +
               f"?width={W}&height={H}&seed={idx*7+3}&nologo=true")
        r = requests.get(url, timeout=(5,12), headers={"User-Agent": "PersonalAssistant/3.2"})
        if r.status_code == 200 and len(r.content) > 20000:
            import io
            img = Image.open(io.BytesIO(r.content)).convert("RGB").resize((W, H))
    except Exception:
        img = None
    source = "ai-image" if img is not None else "gradient-fallback"
    if img is None:
        palettes = [((8,20,60),(124,58,237)), ((4,47,46),(14,116,144)),
                    ((59,7,100),(219,39,119)), ((12,30,70),(37,99,235)),
                    ((69,10,10),(234,88,12)), ((6,40,30),(5,150,105))]
        c1, c2 = palettes[idx % len(palettes)]
        img = Image.new("RGB", (W, H))
        px = img.load()
        for y in range(H):
            t = y / H
            row = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
            for x in range(0, W, 4):
                for dx in range(4): px[x+dx, y] = row
        d = ImageDraw.Draw(img, "RGBA")
        for gx in range(0, W, 64): d.line([(gx, 0), (gx, H)], fill=(103,232,249,28))
        for gy in range(0, H, 64): d.line([(0, gy), (W, gy)], fill=(103,232,249,28))
        d.ellipse([W//2-190, 60, W//2+190, 440], outline=(103,232,249,160), width=3)
        d.ellipse([W//2-150, 100, W//2+150, 400], outline=(232,121,249,140), width=2)
    # dark bottom band + subtitle text (Bengali/English)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle([0, H-215, W, H], fill=(2, 6, 20, 205))
    od.rectangle([0, 0, W, 74], fill=(2, 6, 20, 160))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(img)
    title_font = _bengali_font(34)
    d.text((36, 18), (title or "")[:60], font=title_font, fill=(165, 243, 252))
    d.text((W-150, 18), f"{idx+1}/{total}", font=title_font, fill=(250, 204, 21))
    font = _bengali_font(46)
    # wrap by pixel width
    words, lines, cur = scene["text"].split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if d.textlength(trial, font=font) > W - 140 and cur:
            lines.append(cur); cur = w
        else: cur = trial
    if cur: lines.append(cur)
    y = H - 200
    for line in lines[:3]:
        tw = d.textlength(line, font=font)
        d.text(((W-tw)/2, y), line, font=font, fill=(255, 255, 255),
               stroke_width=2, stroke_fill=(0, 0, 0))
        y += 60
    img.save(out_path, quality=90)
    return source

def _tts_audio(text, lang, out_path):
    # gTTS can hang on slow networks: hard 25s cap in a daemon thread
    result = {}
    def run():
        try:
            from gtts import gTTS
            gTTS(text=text, lang="en" if lang == "en" else "bn").save(out_path)
            result["ok"] = os.path.exists(out_path) and os.path.getsize(out_path) > 1000
        except Exception:
            result["ok"] = False
    t = threading.Thread(target=run, daemon=True); t.start(); t.join(25)
    return bool(result.get("ok"))

def _render_video(job):
    import subprocess as sp
    ff = _ffmpeg_exe()
    if not ff:
        job.update(status="failed", error="Server-e ffmpeg nai bhai (imageio-ffmpeg install lagbe).")
        return
    scenes, lang, title = job["scenes"], job["lang"], job["title"]
    work = os.path.join(VIDEO_DIR, job["id"])
    os.makedirs(work, exist_ok=True)
    try:
        seg_files, sources, voice_ok = [], [], 0
        for i, scene in enumerate(scenes):
            job["progress"] = int(i * 80 / max(len(scenes), 1))
            job["stage"] = f"Scene {i+1}/{len(scenes)} banacche…"
            png = os.path.join(work, f"scene{i}.jpg")
            sources.append(_scene_image(scene, i, len(scenes), title, png))
            mp3 = os.path.join(work, f"scene{i}.mp3")
            has_voice = _tts_audio(scene["text"], lang, mp3)
            voice_ok += 1 if has_voice else 0
            seg = os.path.join(work, f"seg{i}.mp4")
            if has_voice:
                cmd = [ff, "-y", "-loop", "1", "-i", png, "-i", mp3,
                       "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                       "-r", "24", "-vf", "scale=1280:720,zoompan=z='min(zoom+0.0006,1.08)':d=1:s=1280x720",
                       "-c:a", "aac", "-shortest", "-movflags", "+faststart", seg]
            else:
                cmd = [ff, "-y", "-loop", "1", "-i", png, "-f", "lavfi",
                       "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                       "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                       "-r", "24", "-t", "5", "-c:a", "aac", "-shortest", seg]
            r = sp.run(cmd, capture_output=True, text=True, timeout=180)
            if r.returncode != 0 or not os.path.exists(seg):
                # retry without zoompan (older ffmpeg)
                cmd2 = [ff, "-y", "-loop", "1", "-i", png] + \
                       (["-i", mp3] if has_voice else
                        ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100", "-t", "5"]) + \
                       ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
                        "-vf", "scale=1280:720", "-c:a", "aac", "-shortest", seg]
                r = sp.run(cmd2, capture_output=True, text=True, timeout=180)
                if r.returncode != 0:
                    raise RuntimeError(f"Scene {i+1} render fail: {r.stderr[-300:]}")
            seg_files.append(seg)
        job["stage"] = "Sob scene jora dicche…"; job["progress"] = 88
        listf = os.path.join(work, "list.txt")
        open(listf, "w").write("\n".join(f"file '{os.path.abspath(f)}'" for f in seg_files))
        out = os.path.join(VIDEO_DIR, job["id"] + ".mp4")
        r = sp.run([ff, "-y", "-f", "concat", "-safe", "0", "-i", listf,
                    "-c", "copy", "-movflags", "+faststart", out],
                   capture_output=True, text=True, timeout=180)
        if r.returncode != 0:  # re-encode concat fallback
            r = sp.run([ff, "-y", "-f", "concat", "-safe", "0", "-i", listf,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", out],
                       capture_output=True, text=True, timeout=300)
            if r.returncode != 0:
                raise RuntimeError("Concat fail: " + r.stderr[-300:])
        job.update(status="done", progress=100, stage="Video ready!", file=out,
                   size=os.path.getsize(out),
                   image_source=("ai-image" if "ai-image" in sources else "gradient-fallback"),
                   voice=("gTTS" if voice_ok else "silent-fallback"))
        log_action("video_create", "done", f"{title[:60]} {job['size']} bytes img={job['image_source']} voice={job['voice']}")
    except Exception as e:
        job.update(status="failed", error=str(e)[:400])
        log_action("video_create", "failed", str(e)[:200])

@app.route("/api/video/create", methods=["POST"])
def video_create():
    data = request.get_json(force=True, silent=True) or {}
    topic = (data.get("topic") or "").strip()
    script = data.get("script") or {}
    if not topic and not script.get("scenes"):
        return jsonify(ok=False, reply="Topic dao bhai, ba age script banao."), 400
    lang = data.get("lang", "bn")
    if not script.get("scenes"):
        script = _video_script(topic, lang)
    scenes = [{"text": str(s.get("text", ""))[:300], "visual": str(s.get("visual", topic))[:200]}
              for s in script["scenes"] if s.get("text")][:8]
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "status": "rendering", "progress": 0, "stage": "Shuru hocche…",
           "title": (data.get("title") or script.get("title") or topic)[:100],
           "description": script.get("description", ""), "scenes": scenes, "lang": lang,
           "script_source": script.get("source", "user")}
    VIDEO_JOBS[jid] = job
    threading.Thread(target=_render_video, args=(job,), daemon=True).start()
    return jsonify(ok=True, job_id=jid, title=job["title"],
                   reply="Video banano shuru bhai! Progress dekho, ready hole preview + download pabe.")

@app.route("/api/video/job/<jid>")
def video_job(jid):
    job = VIDEO_JOBS.get(jid)
    if not job: return jsonify(ok=False, error="job paoa jay nai"), 404
    return jsonify(ok=True, job={k: job.get(k) for k in
        ("id", "status", "progress", "stage", "title", "description", "size",
         "image_source", "voice", "script_source", "error")},
        preview_url=f"/api/video/file/{jid}" if job.get("status") == "done" else None)

@app.route("/api/video/file/<jid>")
def video_file(jid):
    job = VIDEO_JOBS.get(jid)
    if not job or job.get("status") != "done" or not os.path.exists(job.get("file", "")):
        return jsonify(ok=False, error="video ready nai"), 404
    return send_from_directory(VIDEO_DIR, jid + ".mp4", mimetype="video/mp4",
                               as_attachment=request.args.get("dl") == "1",
                               download_name="personal-assistant-video.mp4")

@app.route("/api/video/youtube-prepare", methods=["POST"])
def video_youtube_prepare():
    """YouTube upload of a rendered video goes through Haa/Na permission."""
    data = request.get_json(force=True, silent=True) or {}
    job = VIDEO_JOBS.get(data.get("job_id", ""))
    if not job or job.get("status") != "done":
        return jsonify(ok=False, reply="Age video ready hok bhai."), 400
    payload = {"file_path": job["file"],
               "title": (data.get("title") or job["title"])[:100],
               "description": data.get("description") or job.get("description", ""),
               "privacy": data.get("privacy", "unlisted")}
    action = prepare("youtube_upload", payload, PREVIEWS["youtube_upload"](payload))
    return jsonify(ok=True, reply=f"Preview:\n\n{action['preview']}\n\n{ASK}", action=pub(action))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
