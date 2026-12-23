import os,sys
os.environ['GEMINI_API_KEY']='test'
sys.path.insert(0,'.')
import app as A
c=A.app.test_client(); assert c.get('/api/version').json['version']=='3.6.1'
st=c.get('/api/status').json; assert st['universal_screen_guide'] and st['bubble_code_copy']
cases={
 'code':"SCREEN_TYPE: code\nVOICE: এই লাইনে ভুল আছে, ঠিক করা code panel থেকে copy করো।\nSOLUTION:\nসমস্যা: print বন্ধনী নাই।\n```python\nprint('hello')\n```\nTest: python main.py",
 'error':"SCREEN_TYPE: error\nVOICE: File পাওয়া যাচ্ছে না, path ঠিক করো।\nSOLUTION:\n১) file নাম দেখো। ২) একই folder-এ রাখো।",
 'app':"SCREEN_TYPE: app\nVOICE: Settings থেকে permission allow করো।\nSOLUTION:\n১) Settings চাপো। ২) Apps চাপো। ৩) Allow দাও।",
 'trading':"SCREEN_TYPE: trading\nVOICE: আপ ধরো, ২ মিনিট।\nSOLUTION:\nআপ ধরো, ২ মিনিট।\nহিসাব: শেষ ১৫ ক্যান্ডেলে সবুজ ৯, লাল ৬।\nTrend: উপরে। Momentum: শক্ত।\nঝুঁকি আছে, নিশ্চিত নয়।",
 'sensitive':"SKIP_SENSITIVE"}
for mode in ('auto','guide'):
 for kind,out in cases.items():
  A.gemini_vision=lambda img,mime,prompt,out=out: out
  d=c.post('/api/screen/analyze',json={'image_base64':'abc','mime':'image/jpeg','mode':mode,'question':'x'}).json
  assert d['ok'],d
  if kind=='sensitive': assert d['reply']=='SKIP_SENSITIVE' and d['screen']['screen_type']=='sensitive'
  else:
   assert d['screen']['screen_type']==kind,(mode,kind,d)
   assert d['voice_reply']
   assert 'SCREEN_TYPE' not in d['reply']
  if kind=='code': assert d['screen']['has_code'] and "print('hello')" in d['screen']['code'] and 'print' not in d['voice_reply']
print('v3.6.1 universal screen tests PASS')
