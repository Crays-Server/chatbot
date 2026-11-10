"""Controlled local reliability measurements, separate from functional counts."""
from __future__ import annotations
import json
import os
import platform
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import psutil
from .oracle import ROOT,CASES,Oracle
from .checks import check_answer


def percentiles(values):
    values=sorted(values)
    return {name:round(values[min(len(values)-1,int((len(values)-1)*p))],3) for name,p in [('median_ms',.5),('p95_ms',.95),('p99_ms',.99)]} if values else {}


def main():
    out=ROOT/'reports/quality1000'; snapshot=out/'application-snapshot.db'
    oracle=Oracle(json.loads((CASES/'source-fixtures.json').read_text(encoding='utf-8')))
    with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    env={**os.environ,'APP_ENV':'development','OMTC_QA_DATABASE':str(snapshot)}
    log=(out/'performance-server.log').open('w',encoding='utf-8')
    process=subprocess.Popen([sys.executable,'-m','uvicorn','qa_suite.server:app','--host','127.0.0.1','--port',str(port),'--log-level','warning'],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    base=f'http://127.0.0.1:{port}'; samples=[]; stop=threading.Event()
    try:
        for _ in range(100):
            if process.poll() is not None: raise RuntimeError('Performance server failed')
            try:
                if httpx.get(base+'/openapi.json',timeout=1,trust_env=False).status_code==200: break
            except httpx.HTTPError: time.sleep(.05)
        else: raise RuntimeError('Server not ready')
        tree=[psutil.Process(process.pid),*psutil.Process(process.pid).children(recursive=True)]
        def cpu():
            return sum(p.cpu_times().user+p.cpu_times().system for p in tree if p.is_running())
        def sample():
            while not stop.wait(.1):
                try: samples.append(sum(p.memory_info().rss for p in tree if p.is_running()))
                except psutil.Error: pass
        sampler=threading.Thread(target=sample,daemon=True); sampler.start()
        initial_cpu=cpu(); whole_start=time.perf_counter()
        expected=oracle.daily('thithi','2026-10-23')
        def post(client,message,exp):
            started=time.perf_counter(); error=None; code=None
            try:
                response=client.post('/api/chat',json={'message':message,'language':'en'}); code=response.status_code
                assert code==200
                check_answer(response.json(),exp,'en')
            except Exception as failure: error=type(failure).__name__+': '+str(failure)
            return {'ms':(time.perf_counter()-started)*1000,'success':error is None,'http':code,'error':error}
        sequential_start=time.perf_counter()
        with httpx.Client(base_url=base,timeout=15,trust_env=False) as client:
            sequential=[post(client,'2026-10-23 thithi',expected) for _ in range(200)]
        sequential_seconds=time.perf_counter()-sequential_start
        signs=['Mesham','Rishabam','Mithunam','Kadagam','Simmam','Kanni','Thulam','Viruchigam']
        def user(index):
            with httpx.Client(base_url=base,timeout=15,trust_env=False) as client:
                records=[post(client,'horoscope',{'status':'clarification','intent':'rasi_palan'}),
                    post(client,signs[index],{'status':'clarification','intent':'rasi_palan'}),
                    post(client,'today',oracle.daily('rasi_palan','2026-10-23',index+1))]
                views=[('today thithi',expected),('today nalla neram',oracle.daily('nalla_neram','2026-10-23')),
                    ('today festival',oracle.festival('2026-10-23','2026-10-23')),
                    (f'today {signs[index]} horoscope',oracle.daily('rasi_palan','2026-10-23',index+1))]
                records += [post(client,*views[n%4]) for n in range(50)]
                return records
        concurrent_start=time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as pool:
            concurrent=[r for group in pool.map(user,range(8)) for r in group]
        concurrent_seconds=time.perf_counter()-concurrent_start
        cpu_used=cpu()-initial_cpu; duration=time.perf_counter()-whole_start
        stop.set(); sampler.join(timeout=2)
        def describe(rows,seconds,target):
            return {'requests':len(rows),'successful':sum(r['success'] for r in rows),'failed':sum(not r['success'] for r in rows),
                'duration_seconds':round(seconds,3),'requests_per_second':round(len(rows)/seconds,2),**percentiles([r['ms'] for r in rows]),
                'target_p95_ms':target,'target_met':not any(not r['success'] for r in rows) and percentiles([r['ms'] for r in rows])['p95_ms']<=target,
                'errors':[r for r in rows if not r['success']]}
        database_times=[]
        with sqlite3.connect('file:'+str(snapshot)+'?mode=ro',uri=True) as c:
            for _ in range(200):
                start=time.perf_counter(); row=c.execute('SELECT * FROM calendar_days WHERE date=?',('2026-10-23',)).fetchone()
                assert row; database_times.append((time.perf_counter()-start)*1000)
        report={'environment':{'os':platform.platform(),'python':sys.version,'logical_cpus':psutil.cpu_count(),
            'physical_cpus':psutil.cpu_count(logical=False),'ram_gib':round(psutil.virtual_memory().total/(1024**3),2),
            'database':'SQLite read-only snapshot','server_workers':1,'client_concurrency':8,'rate_limit':'disabled explicitly in QA server; separately tested in functional suite','cache':'no application record cache'},
            'sequential':describe(sequential,sequential_seconds,250),'controlled_concurrency':describe(concurrent,concurrent_seconds,1000),
            'database_lookup':{'queries':200,**percentiles(database_times)},
            'resources':{'server_process_tree_cpu_seconds':round(cpu_used,3),'mean_single_core_cpu_percent':round(cpu_used/duration*100,2),
                'peak_server_process_tree_rss_mib':round(max(samples,default=0)/1024**2,2),'memory_sample_interval_seconds':.1},
            'scope':'624 local HTTP requests, including independent cookie-scoped conversations. Not 500000 requests/users; not a production capacity claim.'}
        (out/'performance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report,indent=2))
    finally:
        stop.set(); process.terminate()
        try: process.wait(timeout=10)
        except subprocess.TimeoutExpired: process.kill(); process.wait()
        log.close()


if __name__=='__main__': main()
