# v3.6.4 screen signal: wait only truly unclear
import re
src=open('app.py',encoding='utf-8').read()
assert 'APP_VERSION = "3.6.4"' in src and 'screen_signal_v364=True' in src
assert 'head = "\\n".join(text.splitlines()[:3]).lower()' in src
assert 'স্ক্রিন দেখে বলছি, ' in src
eng=open('candle_engine.py',encoding='utf-8').read()
assert 'score >= 0.62' in eng and 'unclear = choppy' in eng
print('v3.6.4 PASS')
