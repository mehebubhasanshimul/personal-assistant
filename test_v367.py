import app
c=app.app.test_client()
print(c.get('/health').json)
print(c.get('/api/status').json.get('screen_accuracy_v367'))
# duplicate logic unit
assert app._norm_reply('আপ ধরো, ২ মিনিট।')==app._norm_reply('আপ ধরো ২ মিনিট')
# vision-first: hint alone must not bypass - monkeypatch vision to None, expect uncertain not EUR signal
app.CFG['gemini_api_key']=''; app.CFG['ai_base_url']=''
r=c.post('/api/screen/analyze',json={'image_base64':'AAAA','mode':'auto','live':True,'frame_age_ms':100,'pair_hint':'EUR/USD','pair_hint_age_ms':1000})
print(r.json); assert r.json.get('uncertain') or 'EUR' not in r.json.get('reply','')
print('PASS')
