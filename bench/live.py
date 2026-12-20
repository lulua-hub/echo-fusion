"""Real model integration probe, never downloads weights."""
import urllib.request,json,time
from pathlib import Path
def post(action,**kwargs):
    req=urllib.request.Request('http://127.0.0.1:8778/api/'+action,json.dumps(kwargs).encode(),{'Content-Type':'application/json'})
    return json.load(urllib.request.urlopen(req,timeout=180))
token=post('demo')['token']
try:
    q='到手的钱为什么少了？'
    t=time.monotonic()
    r=post('report',token=token,q=q)
    record={k:r[k] for k in ('trace','summary','ms','values','queries')}
    record.update(seconds=time.monotonic()-t,q=q)
    print(record['trace'],record['seconds'],record['values'],flush=True)
    assert r['values']==[907700,789000] and any('本地模型根据' in t for t in r['trace'])
    (Path(__file__).parent/'live.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
finally:post('delete',token=token)
