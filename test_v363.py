import app as A
c = A.app.test_client()
assert c.get('/health').json['version'] == '3.6.3'
st = c.get('/api/status').json
assert st['chat_realtime_intent'] and st['internet_browse'] and st['chat_voice_capability']
assert 'ইন্টারনেট' in A.SYSTEM and 'নারী ও পুরুষ' in A.SYSTEM and 'কখনো বলবে না' in A.SYSTEM
cases = [
    'তুমি নিজে এখন আবহাওয়া তথ্য দাও',          # exact screenshot spelling
    'নরসিংদীর আবহাওয়া কেমন',
    'ঢাকার আবহাওয়া কত',
    'আজকের খবর দাও',
    'ক্রিকেট স্কোর দাও',
    'এখন কয়টা বাজে',
    'তোমার ভয়েস আছে? ছেলে মেয়ে কন্ঠ বদল হবে?',
    'তুমি ইন্টারনেট ব্রাউজ করতে পারো?',
    'ইন্টারনেটে খুঁজে দাও বাংলাদেশ প্রযুক্তি',
]
for msg in cases:
    d = c.post('/api/chat', json={'message': msg}).json
    print('\nQ:', msg, '\nA:', d.get('reply', '')[:500])
    assert d.get('reply'), msg
    assert 'অ্যাক্সেস নেই' not in d['reply'] and 'সুযোগ নেই' not in d['reply'] and 'কানেক্ট করা নেই' not in d['reply'], msg
print('\nv363 ok')
