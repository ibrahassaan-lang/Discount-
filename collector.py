"""Conservative discovery prototype. Search-index records never verify discounts."""
import argparse, datetime as dt, hashlib, json, math, os, pathlib, tempfile, urllib.parse, urllib.request
ROOT=pathlib.Path(__file__).parent
UTC=dt.timezone.utc

def now(): return dt.datetime.now(UTC)
def atomic(path,obj):
    fd,name=tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd,'w') as f: json.dump(obj,f,ensure_ascii=False,indent=2)
    os.replace(name,path)
def safe_url(url,host):
    try:
        p=urllib.parse.urlsplit(url)
        return p.scheme=='https' and not p.username and (p.hostname==host or (p.hostname or '').endswith('.'+host)) and (('/dp/' in p.path or '/gp/product/' in p.path) if host=='amazon.sa' else ('/saudi-' in p.path and '/p/' in p.path))
    except (ValueError,TypeError): return False

def request_json(url):
    with urllib.request.urlopen(url,timeout=35) as response: return json.load(response)

def eligible(obs,clock=None):
    clock=clock or now()
    try:
        age=(clock-dt.datetime.fromisoformat(obs['observedAt'])).total_seconds()
        return (obs.get('sourceType')=='direct-evidence' and bool(obs.get('evidence')) and bool(obs.get('identity')) and obs.get('available') is True and obs.get('currency')=='SAR' and 0<=age<=43200 and isinstance(obs.get('price'),(int,float)) and math.isfinite(obs['price']) and obs['price']>0)
    except (KeyError,ValueError,TypeError): return False

def deals(observations,clock=None):
    clock=clock or now(); out=[]
    fields=('identity','store','seller','variant','condition','purchaseConditions')
    latest={}
    for o in observations:
        if all(o.get(k) is not None for k in fields):
            key=tuple(o[k] for k in fields)
            if key not in latest or o.get('observedAt','')>latest[key].get('observedAt',''): latest[key]=o
    for key,o in latest.items():
        if not eligible(o,clock): continue
        t=dt.datetime.fromisoformat(o['observedAt']); previous=[]
        for p in observations:
            try:
                when=dt.datetime.fromisoformat(p['observedAt'])
                if tuple(p.get(k) for k in fields)==key and p.get('sourceType')=='direct-evidence' and p.get('evidence') and p.get('currency')=='SAR' and isinstance(p.get('price'),(int,float)) and math.isfinite(p['price']) and p['price']>0 and 0<(t-when).total_seconds()<=30*86400: previous.append(p)
            except (ValueError,KeyError,TypeError): continue
        if not previous: continue
        ref=min(previous,key=lambda p:p['price'])
        discount=math.floor((ref['price']-o['price'])/ref['price']*100+0.5)
        if discount>=30: out.append(dict(o,refPrice=ref['price'],refPriceAt=ref['observedAt'],discount=discount))
    return sorted(out,key=lambda o:o['discount'],reverse=True)

def publish(state):
    template=(ROOT/'template.html').read_text()
    public={'updated':now().isoformat(),'candidates':state['candidates'],'deals':deals(state['observations']),'health':state['health'],'usage':state['usage']}
    embedded=json.dumps(public,ensure_ascii=False).replace('<','\\u003c')
    (ROOT/'index.html').write_text(template.replace('/*DATA*/',embedded))

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--live',action='store_true'); parser.add_argument('--send',action='store_true'); args=parser.parse_args()
    state=json.loads((ROOT/'data/state.json').read_text()); config=json.loads((ROOT/'config.json').read_text())
    if args.live:
        token=os.environ.get('SERPAPI_KEY')
        if not token: raise SystemExit('Missing SERPAPI_KEY. No live request made.')
        month=now().strftime('%Y-%m'); jobs=[(s,c) for s in config['stores'] for c in config['categories']]
        state['health']=[]
        for _ in range(config['queries_per_run']):
            if state['usage'].get(month,0)>=config['monthly_attempt_cap']: break
            store,category=jobs[state['cursor']%len(jobs)]; state['cursor']+=1
            state['usage'][month]=state['usage'].get(month,0)+1
            atomic(ROOT/'data/state.json',state) # reserve before network, including failures
            spec=config['stores'][store]
            params={'engine':'google_shopping','q':config['categories'][category]['query'].split()[0],'gl':'sa','hl':'ar','api_key':token}
            try:
                result=request_json('https://serpapi.com/search.json?'+urllib.parse.urlencode(params))
                if result.get('error'):
                    message=str(result['error']).lower()
                    reason='no-results' if "hasn't returned any results" in message else 'authentication' if any(w in message for w in ('key','unauthorized','invalid')) else 'quota' if any(w in message for w in ('limit','credit','quota')) else 'provider-error'
                    safe_message=str(result['error']).replace(token,'[redacted]')
                    print(json.dumps({'providerReason':reason,'message':safe_message[:240]},ensure_ascii=False))
                    raise ValueError(reason)
                count=0
                for item in result.get('shopping_results',[]):
                    url=item.get('product_link') or item.get('link'); price=item.get('extracted_price')
                    # Currency is not inferred from locale or bare numeric fields.
                    shown=item.get('price','')
                    if not safe_url(url,spec['host']) or not isinstance(price,(float,int)) or isinstance(price,bool) or not math.isfinite(price) or price<=0 or not any(x in shown for x in ('SAR','ر.س','ر.س.','ريال')): continue
                    uid=hashlib.sha256(url.encode()).hexdigest()[:20]
                    record={'id':uid,'title':item.get('title') or 'منتج بلا عنوان','store':store,'category':category,'url':url,'price':price,'currency':'SAR','checkedAt':now().isoformat(),'sourceType':'search-index','reason':'سعر في نتائج البحث، لم يُتحقق من صفحة المتجر','expiresAt':None,'delivery':'unknown'}
                    state['candidates']=[x for x in state['candidates'] if x['id']!=uid]+[record]; count+=1
                state['health'].append({'store':store,'category':category,'status':'ok','accepted':count})
            except Exception as exc:
                reason=('http-'+str(exc.code)) if hasattr(exc,'code') else str(exc) if isinstance(exc,ValueError) and str(exc) in ('authentication','quota','provider-error','no-results') else 'network-or-response-error'
                state['health'].append({'store':store,'category':category,'status':'failed','reason':reason})
            atomic(ROOT/'data/state.json',state)
    publish(state)
    verified=deals(state['observations'])
    print(json.dumps({'mode':'live' if args.live else 'offline-preview','candidates':len(state['candidates']),'verified':len(verified),'health':state['health']},ensure_ascii=False))
    if args.send:
        bot=os.environ.get('TELEGRAM_BOT_TOKEN'); chat=os.environ.get('TELEGRAM_CHAT_ID')
        if not bot or not chat: raise SystemExit('Telegram not configured; nothing sent.')
        for o in verified[:10]:
            store=config['stores'].get(o['store'])
            if not store or not safe_url(o.get('url'),store['host']): continue
            identity=hashlib.sha256((o['identity']+o['store']+str(o['price'])+now().astimezone(dt.timezone(dt.timedelta(hours=3))).date().isoformat()).encode()).hexdigest()
            if identity in state['sent']: continue
            text=f"{o['title']} | {store['label']} | {o['price']:,.2f} ر.س | انخفاض مرصود {o['discount']}٪ من {o['refPrice']} ر.س بتاريخ {o['refPriceAt']} | الشحن والانتهاء: غير معلومين\n{o['url']}"
            payload=urllib.parse.urlencode({'chat_id':chat,'text':text}).encode()
            try:
                response=request_json(urllib.request.Request('https://api.telegram.org/bot'+bot+'/sendMessage',data=payload))
                if not response.get('ok'): raise ValueError()
            except Exception: raise SystemExit('Delivery outcome uncertain; inspect Telegram before rerunning.')
            state['sent'].append(identity); atomic(ROOT/'data/state.json',state)

if __name__=='__main__': main()
