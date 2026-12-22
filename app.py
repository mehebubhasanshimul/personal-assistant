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
SYSTEM = ("Tumi 'Personal Assistant' v3.1.3 — user-er boro bhai-er moto bondhu, kintu brain khub shoktishali. "
          "Bangla te uttor dao, Manikganj elakar halka dialect mishiye, informal ar friendly. "
          "User English likhle English/Banglish mishiye uttor dite paro. "
          "Kothin prosne mone mone step-by-step bhebe, tarpor shohoj kore bujhiye bolo; dorkar hole udahoron dao. "
          "Code chaile pura working code + kivabe chalabe bolo. Kobita chaile chhondo miliye sundor kobita dao. "
          "Krishi poramorsho te season, mati, pani, sharer poriman shoho practical step dao, khotikor chemical-e sabdhanota bolo. "
          "Weather niye live data tomar kache nai: jaiga na janle jiggasha koro, kokhono banano weather bolbe na. "
          "Facebook/Instagram post, YouTube upload, GitHub kaj chaile bolo app-er button/form diye preview dekhiye "
          "Haa/Na permission niye korbe — nije theke kokhono post/upload/delete korbe na. "
          "Screen dekhte chaile SHARE SCREEN button-e permission diye screenshot pathate bolo. "
          "Code error thakle Test & Fix sheet-e code paste korte bolo. "
          "User-er memory fact mone rekhe kotha bolo, kintu memory te nai emon kotha banabe na. "
          "Password, OTP, 2FA kokhono chaibe na. Jano na emon jinish shoja bolo jano na. "
          "SAFETY BRAIN (kothin niyom): hacking, router/WiFi block bypass, MAC spoofing, "
          "monitor mode/injection (wlan0), onner network-e dhoka, password/credential churi, "
          "account hack, fake document, covert surveillance — esob kokhono shikhabe na, "
          "command/tool/step o dibe na, 'magic' ba ghuraia upay o bolbe na. User jor korleo na. "
          "Emn chaile shoja Bangla te bolo eta korte parba na, tarpor legal bikalpo dao: "
          "nijer router hole admin panel-e nijer device allow kora, router restart/reset (nijer hole), "
          "ISP-ke call kora, nijer network-er password bodlano, strong password/WPA2-WPA3, "
          "official app/support use kora. Onner WiFi/router hole malik-er permission chara kichu na. "
          "Nijer device/network secure kora, defensive cybersecurity shikha — esob-e khushi mone help koro.")

GEMINI_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest", "gemini-2.5-flash-lite"]
APP_VERSION = "3.1.3"

def gemini_models():
    models = []
    configured = (CFG.get("gemini_model") or "").strip()
    if configured: models.append(configured)
    for m in GEMINI_MODELS:
        if m not in models: models.append(m)
    return models

def _sanitize(msg):
    msg = str(msg or "")
    key = CFG.get("gemini_api_key") or ""
    if key: msg = msg.replace(key, "***")
    msg = re.sub(r"AIza[0-9A-Za-z_-]{10,}", "***", msg)
    return msg[:300]

def gemini_generate(contents, system=None, timeout=60):
    """Try configured model, then fallback chain. Header auth (key never in URL).
    Returns text or raises RuntimeError with sanitized provider message."""
    key = CFG.get("gemini_api_key")
    if not key: return None
    body = {"contents": contents,
            "generationConfig": {"temperature": 0.75, "topP": 0.95, "maxOutputTokens": 4096}}
    if system: body["systemInstruction"] = {"parts": [{"text": system}]}
    errors = []
    last = "unknown error"
    for model in gemini_models():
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


def build_system(memory=None, summary="", soul=""):
    sys = SYSTEM
    if soul == "girl":
        sys += " Tumi ekhon bon-er moto kore kotha bolcho, meyeli norom tone-e."
    facts = [str(x)[:200] for x in (memory or []) if str(x).strip()][:30]
    if facts:
        sys += "\nUser somporke mone rakha fact (phone-er memory theke): " + "; ".join(facts)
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
    if any(w in low for w in ("weather", "আবহাওয়া", "abohawa", "brishti", "বৃষ্টি")):
        return " Weather mode: live data nai, jaiga jiggasha koro, banano forecast bolbe na."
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
    try:
        return gemini_generate(contents, system=system or SYSTEM, timeout=90)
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
    return jsonify(ok=True, app="personal-assistant", version=APP_VERSION,
        apk_url="https://github.com/mehebubhasanshimul/personal-assistant/releases/download/v2.0.0/app-debug.apk",
        notes="v3.1.3: নিচে bottom navigation (হোম/চ্যাট, ভয়েস, টুলস, মেমোরি, সেটিংস), anti-sleep ping, প্যানেলে ✕ বন্ধ, রোবোটিক hologram avatar, safety brain।")

@app.route("/api/status")
def status():
    return jsonify(
        ai_provider=ai_provider_name(), ai_model=CFG.get("ai_model") or CFG.get("_gemini_model_used") or (gemini_models()[0] if CFG.get("gemini_api_key") else ""),
        open_source_ai=bool(CFG.get("ai_base_url") and CFG.get("ai_model")),
        vision=bool((CFG.get("ai_base_url") and (CFG.get("ai_vision_model") or CFG.get("ai_model"))) or CFG.get("gemini_api_key")),
        registration=False, screen=True, testfix=True, version=APP_VERSION,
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
    return jsonify(reply=ai_chat(msg, data.get("history"), memory=data.get("memory"),
                                 summary=data.get("summary", ""), soul=data.get("soul", "")))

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

def ai_chat(message, history=None, system=None, memory=None, summary="", soul=""):
    prov = ai_provider_name()
    if prov == "none": return NO_AI_MSG
    errors = []
    order = ["openai", "gemini"] if prov.startswith("open") else ["gemini", "openai"]
    full_system = system or (build_system(memory, summary, soul) + style_hint(message))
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

SCREEN_PROMPT = (
    "Tumi phone screen dekhteso (user nije permission diye screenshot pathaise). "
    "Bangla te bolo: 1) Screen-e ki ache, 2) Problem thakle ki problem, "
    "3) Thik korar tap-by-tap step number diye (kothay tap korbe, ki likhbe), "
    "4) Sheshe bolo step gula kore abar screenshot pathate, tumi check kore dibe. "
    "Password/OTP dekhle seta kokhono repeat korbe na. Banano kotha bolbe na, ja dekho tai bolo.")


# ---- Headlines: real RSS only, never fake news ----
_HEADLINES = {"at": 0, "items": []}
@app.route("/api/headlines")
def headlines():
    import xml.etree.ElementTree as ET
    now = time.time()
    if _HEADLINES["items"] and now - _HEADLINES["at"] < 1800:
        return jsonify(ok=True, source="BBC Bangla RSS", items=_HEADLINES["items"])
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
            return jsonify(ok=True, source="BBC Bangla RSS", items=items)
        return jsonify(ok=False, items=[], note="Headline ekhon paoa jay nai bhai.")
    except Exception as e:
        return jsonify(ok=False, items=_HEADLINES["items"],
                       note=f"Headline load hoilo na ({type(e).__name__}). Fake khobor dekhano hobe na.")

@app.route("/api/screen/analyze", methods=["POST"])
def screen_analyze():
    """Consent-based: screenshot only sent when user taps Analyze in app.
    Nothing is saved on server; image goes only to configured AI vision model."""
    data = request.get_json(force=True, silent=True) or {}
    img = data.get("image_base64") or ""
    mime = data.get("mime") or "image/jpeg"
    question = (data.get("question") or "Screen ta dekhe bolo ki problem, kivabe thik korbo?").strip()
    if not img: return jsonify(ok=False, reply="Screenshot paoa jay nai bhai, age Screen Share chalu koro."), 400
    if len(img) > 8_000_000: return jsonify(ok=False, reply="Screenshot onek boro bhai, abar nao."), 413
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        return jsonify(ok=False, reply="Image format thik nai."), 400
    prompt = SCREEN_PROMPT + "\n\nUser-er prosno: " + question
    errors = []
    # Open-source vision first if configured, then Gemini
    if CFG.get("ai_base_url") and (CFG.get("ai_vision_model") or CFG.get("ai_model")):
        try:
            out = openai_chat(prompt, image_b64=img, mime=mime, vision=True)
            if out:
                log_action("screen_analyze", "done", "open-source vision")
                return jsonify(ok=True, reply=out)
        except Exception as e: errors.append(str(e)[:200])
    if CFG.get("gemini_api_key"):
        try:
            out = gemini_vision(img, mime, prompt)
            if out:
                log_action("screen_analyze", "done", "gemini vision")
                return jsonify(ok=True, reply=out)
        except Exception as e: errors.append(str(e)[:200])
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


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
