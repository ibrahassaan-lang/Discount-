"""Send one connection confirmation to the only private /start recipient."""
import json,os,urllib.request,urllib.parse
token=os.environ.get('TELEGRAM_BOT_TOKEN')
if not token:
    raise SystemExit('Add TELEGRAM_BOT_TOKEN to repository Actions secrets first.')
def call(method,fields):
    try:
        req=urllib.request.Request('https://api.telegram.org/bot'+token+'/'+method,data=urllib.parse.urlencode(fields).encode())
        with urllib.request.urlopen(req,timeout=25) as r: result=json.load(r)
        if not result.get('ok'): raise ValueError()
        return result['result']
    except Exception:
        raise SystemExit('Telegram request failed. Check bot configuration; no credentials logged.')
updates=call('getUpdates',{'timeout':0,'allowed_updates':json.dumps(['message'])})
recipients=set()
for entry in updates:
    m=entry.get('message',{}); chat=m.get('chat',{})
    if chat.get('type')=='private' and m.get('text','').split(' ')[0]=='/start':
        recipients.add(str(chat['id']))
configured=os.environ.get('TELEGRAM_CHAT_ID')
if configured:
    target=configured
elif len(recipients)==1:
    target=next(iter(recipients))
else:
    raise SystemExit('Open your bot and send /start. If several people started it, configure TELEGRAM_CHAT_ID explicitly.')
call('sendMessage',{'chat_id':target,'text':'تم ربط Telegram بتخدير الأسعار بنجاح ✅\nدي رسالة اختبار اتصال فقط. البحث عن العروض المتحققة والإرسال الدوري لم يكتمل تفعيلهما بعد.'})
print('Connection confirmation sent. Recipient and credentials are not logged.')
