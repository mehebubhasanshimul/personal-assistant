import app as A
c=A.app.test_client()
assert c.get('/health').json['version']=='3.6.2'
d=c.get('/api/realtime/test').json
print(d)
assert d['api_key_required'] is False and d['results']['weather']['ok']
assert c.get('/api/status').json['native_voice_gender'] is True
print('v362 ok')
