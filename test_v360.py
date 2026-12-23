import app as pa

class Resp:
    def __init__(self, data=None, content=b""):
        self._data = data or {}
        self.content = content
    def raise_for_status(self):
        pass
    def json(self):
        return self._data

def fake_get(url, **kwargs):
    if "geocoding-api" in url:
        return Resp({"results": [{"name": "Dhaka", "admin1": "Dhaka", "country": "Bangladesh",
                                  "latitude": 23.81, "longitude": 90.41}]})
    if "api.open-meteo" in url:
        return Resp({"current": {"time": "2026-12-23T11:00", "temperature_2m": 27,
                                 "apparent_temperature": 29, "relative_humidity_2m": 61,
                                 "weather_code": 2, "wind_speed_10m": 8, "precipitation": 0},
                     "daily": {"temperature_2m_max": [29], "temperature_2m_min": [19],
                               "precipitation_probability_max": [10]}})
    if "rss" in url:
        return Resp(content=b"""<rss><channel><item><title>Test headline</title>
        <link>https://example.com/news</link><pubDate>Wed, 23 Dec 2026</pubDate></item></channel></rss>""")
    if "espn.com" in url:
        return Resp({"events": [{"name": "Bangladesh vs India", "date": "2026-12-23T12:00Z",
                                  "status": {"type": {"description": "Live", "state": "in"}},
                                  "competitions": [{"competitors": [
                                      {"team": {"displayName": "Bangladesh"}, "score": "120/2"},
                                      {"team": {"displayName": "India"}, "score": "119"}]}]}]})
    raise AssertionError(url)

pa.requests.get = fake_get
pa._RT_CACHE.clear()
client = pa.app.test_client()

assert client.get("/health").get_json()["version"] == "3.6.0"
status = client.get("/api/status").get_json()
assert status["realtime_data"] and status["advanced_memory"] and status["file_editor"]
assert status["voice_gender"] and status["social_drafts"]

weather = client.get("/api/realtime/weather?place=Dhaka").get_json()
assert weather["ok"] and weather["weather"]["temperature"] == 27, weather
news = client.post("/api/realtime/search", json={"kind": "news", "query": "Bangladesh"}).get_json()
assert news["ok"] and news["result"]["items"][0]["title"] == "Test headline", news
sports = client.get("/api/realtime/sports?sport=cricket&q=Bangladesh").get_json()
assert sports["ok"] and sports["sports"]["events"][0]["teams"][0]["score"] == "120/2", sports
assert "ঢাকা" not in pa.realtime_chat_reply("Dhaka weather কেমন")  # formatted live reply, no fake fallback
assert "27" in pa.realtime_chat_reply("Dhaka weather কেমন")

memory = client.post("/api/memory/summary", json={
    "memory_profile": {"preferences": ["পরিষ্কার বাংলা", "পরিষ্কার বাংলা"],
                       "projects": ["Personal Assistant"], "goals": ["AI Developer হওয়া"]},
    "memory": ["নাম মেহবুব"], "history": [{"role": "user", "text": "আমার প্রজেক্ট আপডেট করো"}]}).get_json()
assert memory["ok"] and memory["memory_profile"]["preferences"] == ["পরিষ্কার বাংলা"]
assert "Personal Assistant" in memory["summary"] and memory["storage"] == "phone-localStorage"

pa.ai_chat = lambda *a, **k: "```python\nprint('hello')\n```\nপরিবর্তন: কোড পরিষ্কার করা হয়েছে।"
edited = client.post("/api/file/edit", json={"mode": "fix", "filename": "main.py",
                                             "content": "print('hello')", "instruction": "ঠিক করো"}).get_json()
assert edited["ok"] and edited["edited_content"] == "print('hello')", edited
checked = client.post("/api/file/edit", json={"mode": "check", "filename": "main.py",
                                              "content": "print('hello')"}).get_json()
assert checked["ok"] and checked["checks"], checked

pa.ai_chat = lambda *a, **k: "আমার নতুন অ্যাপ এসেছে।\nhttps://example.com/app\n#AI #Bangladesh"
draft = client.post("/api/social/draft", json={"platform": "facebook", "topic": "নতুন অ্যাপ",
                                                "link": "https://example.com/app"}).get_json()
assert draft["ok"] and draft["permission_required"] and "Haa" in draft["note"], draft

# Social action must wait for Haa; Na cancels without executing.
prepared = client.post("/api/action/prepare", json={
    "type": "facebook_post", "payload": {"text": draft["draft"]}}).get_json()
assert prepared["action"]["status"] == "waiting_permission", prepared
cancelled = client.post("/api/action/confirm", json={
    "id": prepared["action"]["id"], "answer": "Na"}).get_json()
assert "cancel" in cancelled["reply"].lower() or "বাতিল" in cancelled["reply"], cancelled

print("v3.6.0 tests PASS: weather/news/sports/memory/file/social-permission")
