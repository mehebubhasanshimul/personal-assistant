# Personal Assistant v2 — AI Agent App
Developer: MEHEBUB HASAN SHIMUL · CYBER TEAM HELP

Small Android AI Agent, **no registration/login**: Bengali/English WhatsApp-like chat,
open-source AI brain (Ollama/LM Studio/HuggingFace/OpenRouter via OpenAI-compatible
endpoint, Qwen/Llama; Gemini fallback), Facebook/Instagram post, YouTube upload,
GitHub repo/file — every post/upload/delete only after user permission (Haa/Na),
logged in actions.log.

v2:
- 📱 **Screen Dekho** — consent-based MediaProjection screen capture (system dialog,
  visible notification + Stop, no covert/background capture, screenshot not saved;
  sent to AI vision only when user taps Analyze), AI explains problem + tap-by-tap
  Bengali fix steps. No accessibility auto-tap (manual steps, safer).
- 🛠️ **Test & Fix** — paste code/error or fetch GitHub file; safe syntax/parse checks
  only (Python AST, JS `node --check`, JSON/YAML — arbitrary code is never executed),
  AI proposes fixed code + diff, re-tests fix, apply to GitHub only after Haa/Na permission,
  or download fixed file.
- 🤖 Open-source AI config: `AI_BASE_URL`, `AI_MODEL`, `AI_VISION_MODEL`, `AI_API_KEY`,
  `AI_PROVIDER` (see GUIDE-BN.md for free Ollama setup + Render localhost limit).

- `index.html` — single-file chat UI (Tailwind CDN + fallback CSS, dark mode, localStorage)
- `app.py` — Flask backend (Render free), tokens only from config.json/env
- `config.example.json` — config format (no real keys); `config.json` is gitignored
- `android/` — minimal WebView wrapper + MediaProjection service (<5MB APK, no Flutter/RN)
- `.github/workflows/build.yml` — builds APK artifact + Release on push
- `GUIDE-BN.md` — Bengali step-by-step: Ollama, tokens, Render deploy, APK build

Never asks for password/OTP/2FA. See GUIDE-BN.md.
