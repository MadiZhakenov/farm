import sys,time,json; from pathlib import Path
R=Path(__file__).resolve().parent; sys.path.insert(0,str(R)); sys.argv=['build_yandex_night.py','2675']
import build_yandex_night as N
Y=N.Y; T=R/'output/_work/2675/lt_test'; T.mkdir(exist_ok=True); out=[]
J=[j for j in json.loads(N.JOBS.read_text(encoding='utf-8')) if j['part']=='y7']; N.log=lambda s:out.append(str(s))
for f in 'AAFFC':
    j=next(x for x in J[80:] if x['fmt']==f and not (T/f"{f}_{x['k']}.mp4").exists()); t=time.time()
    try: ok=N.one(dict(j,i=95000+j['i']),T/f"{f}_{j['k']}.mp4")
    except Exception as e: ok=repr(e)[-600:]
    out.append(f"{f} {j['k']} {ok} {time.time()-t:.0f} с")
    (T/'res.txt').write_text('\n'.join(out),encoding='utf-8')
(T/'done').write_text('1')
