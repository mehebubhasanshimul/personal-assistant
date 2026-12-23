# Personal Assistant — বাংলা গাইড (ধাপে ধাপে)

এই অ্যাপে পাসওয়ার্ড / OTP / 2FA কখনো লাগবে না। শুধু API Token লাগবে।
টোকেন কখনো GitHub-এ পাবলিক করবে না — `config.json` ফাইল `.gitignore`-এ আছে,
আর Render-এ Environment Variable হিসেবে বসানোই সবচেয়ে নিরাপদ।

---

## ১) Gemini API Key (চ্যাটের ব্রেইন) — ফ্রি
1. https://aistudio.google.com/apikey -তে যাও, Google অ্যাকাউন্টে লগইন করো।
2. **Create API key** চাপো, key কপি করো।
3. Render-এ env বসাও: `GEMINI_API_KEY = তোমার key`
   (অথবা লোকালে `config.json`-এ `"gemini_api_key"`)

## ২) Facebook Page Access Token + Instagram
1. https://developers.facebook.com -এ App বানাও (Business টাইপ)।
2. তোমার Facebook Page-এর সাথে Instagram Business/Creator অ্যাকাউন্ট লিংক করো
   (Page Settings → Linked Accounts)।
3. Graph API Explorer (https://developers.facebook.com/tools/explorer/) -এ
   permission দাও: `pages_manage_posts`, `pages_read_engagement`,
   `instagram_basic`, `instagram_content_publish`।
4. Explorer-এ `me/accounts` চালালে তোমার Page-এর **Page Access Token** আর **Page ID** পাবে।
5. Instagram User ID: `/{page-id}?fields=instagram_business_account` চালালে পাবে।
6. Render env: `FB_PAGE_ID`, `FB_PAGE_ACCESS_TOKEN`, `IG_USER_ID`
7. লম্বা মেয়াদের token চাইলে Access Token Tool দিয়ে long-lived token বানাও।
   ⚠️ Instagram পোস্টে **public image URL** লাগবে (নিজের ছবি কোথাও হোস্ট করে লিংক দাও)।

## ৩) YouTube OAuth2 Token
1. https://console.cloud.google.com -এ প্রজেক্ট বানাও।
2. **YouTube Data API v3** Enable করো।
3. OAuth consent screen সেট করো, তারপর Credentials → OAuth Client ID (Web) বানাও।
4. https://developers.google.com/oauthplayground -এ নিজের Client ID/Secret বসিয়ে
   scope দাও: `https://www.googleapis.com/auth/youtube.upload`
5. Authorize করে **Access Token** কপি করো।
6. Render env: `YOUTUBE_ACCESS_TOKEN = token`
   ⚠️ এই token প্রায় ১ ঘণ্টা থাকে। মেয়াদ শেষ হলে আবার নিতে হবে।
   স্থায়ী সমাধান চাইলে refresh token দিয়ে backend আপগ্রেড করা যাবে।

## ৪) GitHub Personal Access Token
1. GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens**
2. Generate new token: Repository access = All (বা নির্দিষ্ট), Permissions:
   **Contents: Read and write**, **Administration: Read and write** (repo বানাতে লাগে)।
3. Token কপি করো (একবারই দেখায়)।
4. Render env: `GITHUB_TOKEN = token`, `GITHUB_USERNAME = তোমার-username`

## ৫) Render-এ Backend Deploy (ফ্রি)
1. এই কোড GitHub repo-তে push করো (`config.json` push হবে না, .gitignore আছে)।
2. https://render.com → New → Web Service → repo সিলেক্ট করো।
3. `render.yaml` থাকলে Render নিজেই সেটিং নেবে। না হলে:
   - Build: `pip install -r requirements.txt`
   - Start: `gunicorn app:app --bind 0.0.0.0:$PORT --timeout 300`
   - Plan: Free
4. Environment-এ উপরের সব env বসাও।
5. Deploy শেষে লিংক পাবে। তোমার live backend: `https://personal-assistant-g8s7.onrender.com` (strings.xml-এ বসানো আছে)
   - ব্রাউজারে খুললে চ্যাট UI আসবে। Free tier ঘুমিয়ে থাকে, প্রথমবার খুলতে ৩০-৬০ সেকেন্ড লাগতে পারে।

## ৬) Android APK Build (5MB-এর নিচে)
1. `android/app/src/main/res/values/strings.xml`-এ `backend_url`-এ তোমার Render লিংক বসাও।
2. GitHub-এ push করলেই `.github/workflows/build.yml` অটো APK বানাবে।
3. GitHub repo → **Actions** ট্যাব → শেষ run → **Artifacts** থেকে APK নামাও,
   অথবা **Releases** থেকে `app-debug.apk` নামাও।
4. ফোনে ইনস্টল করো (Unknown apps allow করতে হতে পারে)।

## ৭) ব্যবহার
- চ্যাট: "একটা কবিতা লেখো", "Python code dao", "ধান চাষের পরামর্শ দাও"
- Facebook: চ্যাটে লেখো `Facebook e post de: তোমার লেখা`
  → Agent draft দেখাবে → **Haa** বললেই post, **Na** বললে cancel।
- GitHub: `repo banao my-repo`, `Amar repo list dekhao`
- YouTube/Facebook/GitHub ফর্ম: উপরের বাটনগুলো থেকে।
- প্রতিটা post/upload/delete-এর আগে Agent জিজ্ঞেস করবে: **"Ei kaj ta korbo? Haa / Na?"**
- সব কাজ `actions.log` ফাইলে সময়সহ লেখা থাকে (টোকেন লেখা হয় না)।
  ⚠️ Render free tier-এ ফাইল স্থায়ী নয়, restart-এ log মুছে যেতে পারে।

## নিরাপত্তা
- টোকেন শুধু Render env / `config.json`-এ। `index.html`-এ কোনো টোকেন নেই।
- কেউ পাসওয়ার্ড/OTP চাইলে দেবে না — এই অ্যাপ কখনো চাইবে না।
- টোকেন ফাঁস হলে সাথে সাথে ওই সার্ভিস থেকে revoke করে নতুন বানাও।

---

## v2 — Open-Source AI (Registration ছাড়া) + Screen Dekho + Test & Fix

অ্যাপে কোনো registration/login নেই। AI brain দুইভাবে চলবে:

### ক) Open-source AI — Ollama (ফ্রি, নিজের PC-তে)
1. PC-তে Ollama install করো: https://ollama.com/download
2. Terminal-এ চালাও: `ollama pull qwen2.5:7b` (chat/code) আর screen দেখার জন্য `ollama pull llava`
   - হালকা PC হলে `qwen2.5:3b`, শক্তিশালী হলে `llama3.1:8b` / `qwen2.5-coder:7b`।
3. `ollama serve` চালু রাখো (সাধারণত নিজেই চালু থাকে)।
4. Backend-এর config/env-এ বসাও:
   - `AI_BASE_URL=http://localhost:11434/v1`
   - `AI_MODEL=qwen2.5:7b`
   - `AI_VISION_MODEL=llava`
   - `AI_API_KEY=ollama` (Ollama-তে আসল key লাগে না, এই লেখাটাই যথেষ্ট)
   - `AI_PROVIDER=auto`
5. ⚠️ সৎ কথা: backend যদি Render-এ থাকে, Render তোমার PC-র `localhost` দেখতে পাবে না।
   তখন হয় backend নিজের PC-তে চালাও (`python app.py`), নয়তো Ollama-কে
   tunnel/public endpoint দিয়ে reachable করো, নয়তো OpenRouter/HuggingFace-এর
   OpenAI-compatible endpoint ব্যবহার করো (সেখানে তাদের key লাগতে পারে —
   কিন্তু এই অ্যাপে registration নেই)। Gemini key থাকলে সেটা fallback হিসেবে চলবে।

### খ) 📱 Screen Dekho (সম্মতিতে, গোপনে নয়)
1. অ্যাপে **📱 Screen Dekho** → **Screen Share Shuru** চাপো।
2. Android system permission dialog আসবে — তুমি Allow দিলেই কেবল screen capture হবে।
3. উপরে notification + **Stop** button সবসময় থাকবে। যেকোনো সময় বন্ধ করা যাবে।
4. Screenshot preview দেখবে। **Analyze** চাপলেই কেবল ছবিটা AI vision model-এ যাবে,
   server-এ save হয় না।
5. AI বাংলায় problem + tap-by-tap step বলবে। Step করে আবার **Abar Screenshot Nao** →
   Analyze, AI check করে দেবে।
6. Accessibility দিয়ে নিজে নিজে tap করানো হয়নি — সেটা ঝুঁকিপূর্ণ/covert হতে পারে,
   তাই AI step বলবে, tap তুমি নিজে করবে। এটাই নিরাপদ।

### গ) 🛠️ Test & Fix (Error নিজে ঠিক করা)
1. **🛠️ Test & Fix** sheet খোলো। Code paste করো, বা GitHub repo/path দিয়ে file আনো।
2. **Shudhu Test** = safe syntax/parse check (Python AST, JS node --check, JSON/YAML)।
   ⚠️ তোমার code server-এ run করা হয় না — শুধু syntax check, তাই নিরাপদ।
3. **AI Analyze + Fix** = AI error-এর কারণ + fixed code + diff দেবে, fixed code আবার
   safe check দিয়ে re-test হবে।
4. Fixed file download করতে পারো, বা **GitHub-e Apply** চাপলে preview দেখিয়ে
   **"Ei kaj ta korbo? Haa / Na?"** জিজ্ঞেস করবে — Haa বললেই commit হবে।


## v3.0.0 আপডেট
- Gemini 404 fix: model fallback chain `gemini-2.5-flash` → `gemini-2.5-flash-lite` → `gemini-2.0-flash`।
  চাইলে Render env-এ `GEMINI_MODEL=gemini-2.5-flash` বসাতে পারো (না বসালেও চলবে)।
- নতুন neon UI: live clock, ছেলে/মেয়ে avatar + voice pitch, LIVE CAMERA/FRONT/SHARE SCREEN,
  TRANSCRIPT, MEMORY/CHAT/SOUL/SETTINGS, headlines (BBC Bangla RSS), tasks (ফোনে সেভ)।
- Voice: 🎤 চাপলে বাংলা শুনবে, উত্তর speaker-এ বলবে (🔊/🔇)। STOP সব বন্ধ করে।

## v3.1.0 পাওয়ারফুল আপডেট
- নতুন প্রিমিয়াম ব্রেইন-সার্কিট আইকন (adaptive, সব ফোনে ক্রিস্প) + স্প্ল্যাশ স্ক্রিন।
- বড় রঙিন anime ছেলে/মেয়ে মডেল: কথা বললে মুখ নড়ে, শুনলে glow pulse, blink/float।
- MEMORY: চ্যাটে "মনে রাখো, আমার নাম …" বললে ফোনেই fact সেভ হয়; MEMORY বাটনে দেখা/যোগ/মোছা যায়। লম্বা চ্যাটের summary-ও ব্রেইন মনে রাখে।
- শক্তিশালী ব্রেইন: Gemini model fallback chain, লম্বা context (30 মেসেজ), কোড/কবিতা/কৃষি/আবহাওয়া mode বুঝে উত্তর, খবর/স্ক্রিন/Test&Fix-এ সঠিক বাটনে পাঠায়।
- অ্যাপের ভিতর আপডেট পপআপ + Download APK আগের মতোই আছে।

## v3.1.1 anti-sleep ping আপডেট
- AI সার্ভার (Render free) অনেকক্ষণ অ্যাপ বন্ধ থাকলে ঘুমিয়ে যায়। এখন অ্যাপ খুললেই
  সাথে সাথে ping, অ্যাপ খোলা/সামনে থাকলে **প্রতি ১০ মিনিটে অটো ping**, আর
  **প্রতিটা টেক্সট পাঠানোর আগেও ping** যাবে।
- উপরে status dot: 🟢 online / 🟡 সার্ভার জাগতেছে / 🔴 ঘুমন্ত, সাথে শেষ ping-এর সময়।
- সার্ভার ঘুমন্ত থাকলে মেসেজ হারাবে না: "সার্ভার জাগতেছে…" দেখিয়ে অপেক্ষা করে
  জাগলেই মেসেজ অটো পাঠিয়ে দেবে। Tools-এ **Wake / Ping** বাটনও আছে।
- সৎ সীমা: অ্যাপ অনেকক্ষণ বন্ধ থাকলে Render free সার্ভার আবার ঘুমাবে, তাই প্রথম
  খোলায় ৩০-৬০ সেকেন্ড লাগতে পারে। বাইরের ২৪/৭ ping সার্ভিস বসানো হয়নি;
  অ্যাপ খোলা থাকলেই ping সার্ভারকে জাগা রাখবে।

## v3.1.2 প্যানেল বন্ধ + রোবোটিক hologram + safety brain
- প্রতিটা প্যানেলে (MEMORY/Facebook/YouTube/GitHub/Screen/Test & Fix) উপরে **✕ বন্ধ বাটন**;
  একই বাটন আবার চাপলেও প্যানেল বন্ধ হবে (toggle)। প্যানেল খোলা থাকলে নিচে
  **✕ সব প্যানেল বন্ধ** বাটন আসবে। প্যানেল চ্যাট লেখার জায়গা আটকাবে না।
- ছেলে/মেয়ে avatar এখন রোবোটিক anime hologram লুক: জ্বলজ্বলে circuit line,
  hologram ring, scanline, ear-pod, বুকের AI core, header-এ live animated icon।
- Safety brain: hacking/router block bypass/MAC spoofing/wlan0 injection জাতীয়
  কাজ শেখাবে না — legal নিজের-network সাহায্য দেবে।
- Registration আগের মতোই নাই।

## v3.1.3 bottom navigation
- নিচে fixed navigation bar: **🏠 হোম/চ্যাট · 🎤 ভয়েস · 🧰 টুলস · 🧠 মেমোরি · ⚙️ সেটিংস**।
  যেটা খোলা সেটা জ্বলজ্বলে highlight হবে, একই বাটন আবার চাপলে প্যানেল বন্ধ।
- টুলস-এ Facebook/Instagram/YouTube/GitHub/Screen/Test & Fix/Repo List/Wake-Ping,
  সেটিংস-এ Check Update/Wake-Ping/Speaker/Version/Chat Clear।
- চ্যাট লেখার জায়গা navigation-এর উপরে থাকে, আটকায় না।

## v3.2.0 ব্যাকগ্রাউন্ড + রিমোট + Video Studio + ফাস্ট রিপ্লাই
- **ব্যাকগ্রাউন্ড সার্ভিস (Kotlin Foreground Service, Android 11-14):** সেটিংসে
  "🌙 ব্যাকগ্রাউন্ড সার্ভিস চালু/বন্ধ" চাপলে উপরে দৃশ্যমান notification থাকবে
  (⏹ Stop সহ), প্রতি ১০ মিনিটে ping + আপডেট চেক হবে, coroutine-এ চলবে।
  HyperOS-এ Battery → No restrictions + Autostart ON না করলে ফোন মেরে ফেলতে পারে
  (সেটিংসে দুটো বাটনই আছে)। লুকানো কিছু না — notification সবসময় দেখা যাবে।
- **রিমোট কন্ট্রোল (Kotlin Accessibility Service):** Tools → 🕹️ Remote → ধাপ মেনে
  Android Settings → Accessibility → Installed apps → Personal Assistant Remote চালু করো।
  প্রতিটা tap/swipe/back/home-এর আগে অ্যাপে Haa চাপলেই কেবল কাজ হবে।
  স্ক্রিনের লেখা/password/OTP পড়া বা পাঠানো হয় না (canRetrieveWindowContent=false)।
  বন্ধ করতে একই Settings থেকে অফ করো। শুধু নিজের ফোনের জন্য।
- **🎬 Video Studio:** Tools → Video Studio → topic দাও → AI স্ক্রিপ্ট (বাংলা/English) →
  🎬 ভিডিও বানাও। Scene ছবি free AI image endpoint থেকে (না পেলে gradient scene),
  voiceover gTTS (না পেলে silent), 720p MP4 সার্ভারে render হবে। Preview/Download,
  তারপর চাইলে YouTube আপলোড — আপলোডের আগে preview + Haa/Na permission।
  Render free-তে render-এ ১-৩ মিনিট লাগতে পারে, সার্ভার ঘুমন্ত থাকলে আগে Wake/Ping।
- **ফাস্ট রিপ্লাই:** ছোট প্রশ্নে lite model আগে, typing indicator, ছোট উত্তরের cache।
- **ভাষা:** সেটিংসে 🇧🇩 বাংলা / 🇬🇧 English টগল।
- Overlay (SYSTEM_ALERT_WINDOW) দরকার হলে সেটিংসের বাটনে system settings খুলবে —
  তুমি নিজে Allow না দিলে কিছু হবে না।

## v3.2.5 — Overlay Bubble + Live Screen Voice Guide + Qutex Analyze

1. অ্যাপে 📱 Screen Dekho → **🫧 Overlay Bubble চালু** চাপো।
2. প্রথমে **Overlay permission** (অন্য অ্যাপের উপরে দেখানো) Allow দাও, তারপর **Screen Share permission** Allow দাও।
3. অন্য অ্যাপে (যেমন Qutex) যাও — উপরে **🧠 AI bubble** থাকবে। Bubble টেনে সরানো যায়।
4. Bubble চাপলে মেনু: **🔍 স্ক্রিন দেখো** / **🎙️ ভয়েস গাইড** / **📈 Qutex Analyze** / **🏠 অ্যাপ খোলো** / **⏹ Stop**।
5. AI লাইভ স্ক্রিন দেখে ওই অ্যাপের উপরেই টেক্সট প্যানেল + ভয়েসে বলবে: কি সমস্যা, কি করতে হবে, কোথায় গিয়ে ঠিক করতে হবে (ধাপে ধাপে)।
6. Qutex chart-এ **📈 Qutex Analyze** চাপলে trend/candle/support-resistance দেখে UP/DOWN probability + কারণ + risk warning বলবে। **Guarantee নাই, auto trade/login হবে না** — নিজের risk-এ সিদ্ধান্ত নাও।
7. বন্ধ করতে bubble মেনুতে **⏹ Stop** চাপো (screen share + bubble দুটোই বন্ধ হবে)।
8. GIF background picker ঠিক করা হয়েছে; ছেলে/মেয়ে avatar এখন normal সুন্দর anime ছবি (অ্যাপের ভিতরে, offline-ও চলবে)।

## v3.2.6 Floating Bubble + Auto Screen
1. অ্যাপে 📱 Screen Dekho → 🫧 Overlay Bubble চালু চাপো।
2. Overlay permission না থাকলে সেটিংস খুলবে → Display over other apps → Allow দাও। অ্যাপে ফিরলেই নিজে Screen Share permission চাইবে → Allow দাও।
3. অন্য অ্যাপে যাও — 🧠 bubble উপরে থাকবে, AI নিজে স্ক্রিন দেখে (২৫ সেকেন্ডে, Saver-এ ৪৫ সেকেন্ডে) ভয়েস+টেক্সট গাইড দেবে। Analyze চাপতে হবে না। Qutex chart হলে UP/DOWN analysis + risk warning।
4. Bubble চাপলে Pause/Resume, Saver, Stop। Password/OTP স্ক্রিনে AI চুপ থাকবে। একই স্ক্রিন বারবার বলবে না।
5. HyperOS: Battery → No restrictions, Autostart ON রাখো।
6. সেটিংসে Auto Screen, Saver, Auto Update Download toggle আছে। Update এলে popup জিজ্ঞেস করবে; Auto Download চালু থাকলে নিজে download করে Install confirm চাইবে।


## v3.2.7 পরিষ্কার বাংলা + সহজ Qutex
- সব ভয়েস ও লেখা পরিষ্কার, সহজ বাংলায়। ভয়েস ধীরে ও পরিষ্কার করে বলবে।
- Qutex-এ বেশি কথা নয়। শুধু বলবে: "আপ ধরো, ২ মিনিট।" বা "ডাউন ধরো, ২ মিনিট।"
- সময় chart দেখে ১, ২, ৩ বা ৫ মিনিট হতে পারে। পরিষ্কার না হলে বলবে: "এখন ধরো না, অপেক্ষা করো।"
- ভয়েসে শুধু মূল সাজেশন শোনাবে। ছোট কারণ ও ঝুঁকির কথা লেখায় থাকবে।

## v3.2.8 পপআপ বার্তা
- সেটিংস ও টুলস চালু-বন্ধের বার্তা চ্যাটে থাকবে না।
- বার্তা পপআপে আসবে, ২ সেকেন্ড পর নিজে চলে যাবে।
- চ্যাটে শুধু তোমার ও AI-এর কথা থাকবে।

## v3.2.9 Floating Bubble বাটন
- হোম পেজের উপরে বড় Floating Bubble চালু-বন্ধ বাটন আছে।
- একবার চাপ দাও। প্রথমে Overlay অনুমতি, তারপর স্ক্রিন শেয়ার অনুমতি দাও।
- বাবল আগে চালু হবে। তারপর অন্য অ্যাপে গেলে বাবল উপরে থাকবে।

## v3.3.0 লাইভ স্ক্রিন ক্যান্ডেল হিসাব
- আগের স্ক্রিন ব্যবহার হবে না। প্রতিবার bubble/Analyze-এর সময় এই মুহূর্তের লাইভ ফ্রেম নেওয়া হয়, পুরনো buffered ফ্রেম ফেলে দেওয়া হয়।
- Qutex-এ শেষ ১০-২০ ক্যান্ডেল গুনে সবুজ/লাল, trend, momentum, support/resistance, reversal ও timeframe হিসাব টেক্সট প্যানেলে দেখাবে।
- ভয়েসে শুধু সহজ সাজেশন: "আপ ধরো, ২ মিনিট।" / "ডাউন ধরো, ২ মিনিট।" / "এখন ধরো না, অপেক্ষা করো।" সময় ১/২/৩/৫ মিনিট অ্যানালাইসিস অনুযায়ী।
- লাইভ ফ্রেম না পেলে বা পুরনো হলে সিগনাল দেবে না, অপেক্ষা করতে বলবে। পরের auto check ক্যান্ডেল শেষ হওয়ার সময়ের সাথে মিলিয়ে হবে।

## v3.3.1 ছোট overlay panel + Python candle library
- Overlay panel এখন ছোট কার্ড (248dp, লেখা scroll) — chart আর BUY/SELL বোতাম ঢাকবে না। উপরে — চাপলে ছোট হবে, ✕ চাপলে বন্ধ, bubble টেনে সরানো যায়।
- Line chart হলেও আপ/ডাউন সাজেশন দেবে (slope, গতি, support/resistance দেখে)। ক্যান্ডেল চার্ট চালু করলে হিসাব আরও ভালো হবে — ছোট করে লেখা থাকবে।
- Backend-এ Python candle library: numpy দিয়ে EMA, RSI, MACD, Stochastic, ATR, Bollinger + সবুজ/লাল ক্যান্ডেল হিসাব। Chart-এর pair (যেমন EUR/USD) বুঝে live market-এর ১ মিনিটের candle এনে হিসাব করে, স্ক্রিনের ছবির সাথে মিলিয়ে সিগনাল দেয়। ভয়েসে শুধু "আপ ধরো, ২ মিনিট।" / "ডাউন ধরো, ২ মিনিট।"
- Update popup শুধু পুরনো version-এ আসবে। Latest version থাকলে popup আসবে না।
- এটা analysis সাজেশন, guarantee নয়। Auto trade/login নাই।


## AI Developer Studio (v3.4.0)
1. হোমে **AI Developer Studio** বাটন চাপো।
2. HTML/React/Node/Mongo/LLM/RAG/Agent/MCP/LangGraph/SaaS থেকে একটি বাছো।
3. **প্রজেক্ট ধারণা** বা **Template নাও** চাপলে সাথে সাথে শুরু করার জিনিস পাবে।
4. ধারণা ও ফিচার লিখে **Prompt বানাও**, তারপর **Code বানাও** চাপলে AI পুরো code দেবে।
5. Code বসিয়ে **Code বুঝাও** চাপলে পরিষ্কার সহজ বাংলায় ছোট ব্যাখ্যা পাবে।
6. Code ও error বসিয়ে **Error ঠিক করো** চাপলে কারণ ও ঠিক করা code পাবে।
7. Roadmap-এ শেষ করা ধাপে টিক দাও, অগ্রগতি ফোনেই সেভ থাকবে।


## Expert Candle Techniques (v3.4.3)
Qutex/ExpertOption লাইভ স্ক্রিনে AI এখন এই কৌশলগুলো যাচাই করে:
liquidity sweep, fakeout, support/resistance জায়গা, breakout-এর পর retest
(নিরাপদ entry), জায়গার গায়ে তাড়া করা ঝুঁকির entry, পরিষ্কার bullish/bearish move।
ভয়েসে আগের মতোই শুধু "আপ ধরো, ২ মিনিট" / "ডাউন ধরো, ২ মিনিট" /
"এখন ধরো না, অপেক্ষা করো" শোনাবে। লেখায় ছোট করে কৌশল ও entry-র ঝুঁকি থাকবে।
কোনো সাজেশনই নিশ্চিত নয়, guarantee নাই।


## Professional Candle Expert (v3.4.3)
সাধারণ প্রফেশনাল কৌশল যোগ হয়েছে (কোনো বই/ডকুমেন্টের লেখা কপি নয়):
market structure HH/HL ও LH/LL, trendline, engulfing, pin bar, doji,
inside bar, RSI divergence, EMA crossover, ATR volatility/choppy filter,
volume/range গতি, session ও news সতর্কতা, confirmation candle ছাড়া
অপেক্ষা, timeframe অনুযায়ী expiry (১/২/৩/৫ মিনিট)।
ভয়েসে শুধু "আপ ধরো, ২ মিনিট" / "ডাউন ধরো, ২ মিনিট" /
"এখন ধরো না, অপেক্ষা করো"। লেখায় ছোট কৌশল ও ঝুঁকি থাকবে।
কোনো সাজেশনই নিশ্চিত নয়, guarantee নাই। ছোট পরিমাণে করো,
পরপর হারলে থামো।


## Candlestick Patterns + Backtest (v3.4.3)
সাধারণ pattern যোগ হয়েছে: hammer, shooting star, engulfing,
morning/evening star, three white soldiers/black crows, tweezer,
marubozu, spinning top, pin bar, doji, inside bar।
Pattern-এর সঙ্গে structure/trendline/EMA/RSI মিললে confluence ও
confidence লেখায় দেখাবে। আগের ক্যান্ডেলে backtest করে জয়/হার/winrate
দেখাবে। এটা আগের ফল, ভবিষ্যৎ নির্ভুল বা guarantee নয়।
ভয়েসে শুধু সহজ আপ/ডাউন/অপেক্ষা শোনাবে।


## SMC Expert + Premium UI (v3.5.0)
Smart Money Concepts যোগ হয়েছে: BOS (break of structure — আগের swing
high/low ভেঙে close), MSS (market structure shift — আগের trend-এর উল্টো
দিকে structure বদল), FVG (fair value gap — তিন ক্যান্ডেলের imbalance,
দাম gap-এ ফিরলে), Orderblock (বড় displacement-এর আগের উল্টো
ক্যান্ডেলের zone, retest ধরে রাখলে), liquidity sweep, আর target
আগের swing high/low বা new high/low।
এগুলো pattern/structure/EMA/RSI-এর সঙ্গে confluence score ও backtest-এ
যোগ হয়। ভয়েসে শুধু "আপ ধরো, ২ মিনিট" / "ডাউন ধরো, ২ মিনিট" /
"এখন ধরো না, অপেক্ষা করো"। লেখায় SMC কৌশল ও target থাকবে।
কোনো সাজেশনই নিশ্চিত নয়, guarantee নাই। ছোট পরিমাণে করো।
নতুন premium UI: হোমে hero, Floating Bubble ও AI Developer Studio
বড় বাটন, SMC Signal card, glass card, সুন্দর bottom navigation।
Avatar আগের static anime ছেলে/মেয়েই আছে, GIF background হালকা।


## আপডেট ইনস্টল গাইড (v3.5.1)
নতুন version এলে অ্যাপে আপডেট পপআপ আসবে। **Download APK** চেপে
download শেষ হলে APK খুলে **Install / Update** চাপো।
সাধারণত পুরনো অ্যাপ **uninstall করতে হবে না** — একই package
(`com.mehebub.personalassistant`), বাড়তি versionCode আর একই signing
key থাকায় in-place update হবে, ফোনে সেভ করা ডাটা থাকবে।
যদি **"app already exists / package conflicts with an existing
package / signature mismatch"** দেখায়, তাহলে পুরনো build-এর signing
key আলাদা ছিল। তখন **একবার** পুরনো Personal Assistant uninstall করে
নতুন APK install করো। সাবধান: uninstall-এ ফোনে সেভ করা
memory/task/chat history মুছে যেতে পারে।
v3.5.1 থেকে প্রতিটা build-এ একই স্থায়ী signing key ব্যবহার হবে,
তাই এরপরের আপডেটগুলো uninstall ছাড়াই install হওয়ার কথা।


## v3.5.2 Fast Signal
- Overlay panel এখন অনেক ছোট (196dp), chart ঢাকবে না; উপরের অংশ টেনে সরানো যায়, — চাপলে ছোট, ✕ চাপলে বন্ধ।
- Pair একবার চেনা হলে পরের সিগনাল vision-এর অপেক্ষা ছাড়া লাইভ ক্যান্ডেল ডাটা থেকে আসে; auto check ১২ সেকেন্ডে (saver ৩০ সেকেন্ডে)।
- ভয়েসে শুধু "আপ ধরো, X মিনিট" / "ডাউন ধরো, X মিনিট"; WAIT শুধু শক্ত conflict/choppy হলে। Guarantee নাই।

## v3.5.3 Update Popup + Fast Qutex
- আপডেট পপআপ এখন ফুল স্ক্রিন হবে না: সর্বোচ্চ ৮০% উচ্চতা, ভিতরের লেখা স্ক্রল করা যাবে।
- Download APK আর পরে (Later) বাটন নিচে স্থির থাকবে; পপআপের বাইরে চাপলে বা ✕ চাপলে বন্ধ হবে।
- Notes-এ শুধু সর্বশেষ version-এর ছোট বিবরণ থাকবে।
- Qutex ফাস্ট সিগনাল আগের মতোই: pair cache, auto ১২ সেকেন্ড, ছোট overlay প্যানেল,
  ভয়েসে শুধু পরিষ্কার বাংলায় “আপ ধরো, X মিনিট” / “ডাউন ধরো, X মিনিট”। Guarantee নয়।


## v3.6.0 রিয়েল-টাইম ডাটা, মেমরি, ফাইল এডিটর, ভয়েস ও সোশ্যাল ড্রাফট

- **রিয়েল-টাইম ডাটা:** হোমের “রিয়েল-টাইম ডাটা” কার্ড থেকে আবহাওয়া (Open-Meteo), তাজা খবর (BBC Bangla/Google News RSS) ও খেলার স্কোর (ESPN public scoreboard) দেখা যাবে। API key লাগে না। লাইভ তথ্য না পেলে অ্যাপ বানানো তথ্য দেখাবে না।
- **অ্যাডভান্সড মেমরি:** পছন্দ, ভালো লাগে, ভালো লাগে না, প্রজেক্ট, লক্ষ্য ও গুরুত্বপূর্ণ তথ্য ফোনের localStorage-এ দীর্ঘ সময় সেভ থাকবে। মেমরি Export/Import করা যাবে। Backend শুধু সামারি বানায়, স্থায়ীভাবে মেমরি সেভ করে না।
- **ফাইল এডিটর:** Tools → ফাইল এডিটর থেকে text/code/document ফাইল খুলে সরাসরি এডিট, খসড়া সেভ ও Export করা যাবে। AI সুন্দর করা/ভুল ঠিক/বুঝিয়ে দেওয়া/সামারি চাপলে ফাইলের লেখা backend AI-তে যাবে।
- **নারী/পুরুষ ভয়েস:** Settings বা Tools → ভয়েস চ্যাট থেকে নারী/পুরুষ বাংলা ভয়েস বাছো। ফোনে উপযুক্ত বাংলা voice না থাকলে কাছাকাছি voice ও pitch বদলে শোনাবে।
- **সোশ্যাল ড্রাফট:** Tools → সোশ্যাল ড্রাফট থেকে Facebook/YouTube/Instagram খসড়া বানাও। পোস্ট/আপলোডের আগে Preview ও **Haa/Na** অনুমতি লাগবে। Facebook/Instagram-এর জন্য `FB_PAGE_ID`, `FB_PAGE_ACCESS_TOKEN`, `IG_USER_ID` এবং YouTube-এর জন্য `YOUTUBE_ACCESS_TOKEN` Render env-এ বসাতে হবে। Password/OTP কখনো দেবে না।

## v3.6.1 Universal Screen Guide
- Bubble/Auto Screen শুধু Qutex নয়: trading, code, error, app বা অন্য স্ক্রিন নিজে চিনে route করে।
- Trading স্ক্রিনে আগের ফাস্ট Qutex/SMC signal; code/error স্ক্রিনে মূল কারণ, ঠিক করা code, test ধাপ; app স্ক্রিনে exact বোতাম/সেটিংস ধাপ।
- ভয়েসে পরিষ্কার বাংলায় ছোট মূল কাজ, bubble panel-এ বিস্তারিত টেক্সট। Code থাকলে আলাদা code box, **Code Copy** ও **সব Copy** বোতাম।
- Password/OTP/PIN/banking/payment secret স্ক্রিন skip; secret আবার বলা হয় না।
- Screen share শুধু তোমার permission-এ, visible bubble/notification/Stop সহ। Registration নাই।

## v3.6.2 রিয়েল-টাইম ও ভয়েস
- আবহাওয়া/খবর/স্কোরে কোনো API key লাগবে না। হোমে "সব লাইভ টেস্ট" চাপলে সময়সহ ফল আসবে।
- নারী/পুরুষ ভয়েস বেছে "ভয়েস শুনে দেখো" চাপো। না বদলালে "বাংলা TTS সেটিংস" থেকে বাংলা (বাংলাদেশ) ভয়েস ডাটা নামাও।

## v3.6.3 চ্যাটে রিয়েল-টাইম ও ইন্টারনেট
- চ্যাটে সরাসরি লেখো: "নরসিংদীর আবহাওয়া", "আজকের খবর", "ক্রিকেট স্কোর", "এখন কয়টা বাজে" — লাইভ তথ্য উৎস ও ঢাকা সময়সহ আসবে।
- "ইন্টারনেটে খুঁজে দাও ..." লিখলে ওয়েব সার্চ করে ফল ও লিংক দেবে। Android INTERNET permission অ্যাপে আছে।
- AI আর বলবে না যে ইন্টারনেট/রিয়েল-টাইম বা ভয়েস নেই; নারী/পুরুষ বাংলা TTS ভয়েস ট্যাব থেকে বাছা যাবে।
- লাইভ তথ্য আনতে সাময়িক সমস্যা হলে আবার চেষ্টা করতে বলবে, বানানো তথ্য দেবে না।
