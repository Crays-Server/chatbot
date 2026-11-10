"""One-command executable corpus runner against the real loopback application."""
from __future__ import annotations
import argparse
import hashlib
import json
import logging
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import nullcontext
from collections import Counter,defaultdict
from pathlib import Path

import httpx
from .oracle import ROOT,CASES,CORPUS
from .checks import check_answer,component

OUT=ROOT/'reports'/'quality1000'


def backup():
    target=OUT/'backup-before-fixes'
    if target.exists(): return
    target.mkdir(parents=True)
    for name in ['calendar_chat','tests/test_chat.py','tests/test_database.py','tests/test_conversation_bugs.py','README.md','docs/MULTILINGUAL.md','requirements.txt']:
        source=ROOT/name; dest=target/name
        if source.is_dir(): shutil.copytree(source,dest,ignore=shutil.ignore_patterns('__pycache__'))
        else: dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,dest)
    manifest={str(p.relative_to(target)):hashlib.sha256(p.read_bytes()).hexdigest() for p in target.rglob('*') if p.is_file()}
    (target/'sha256.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')


def run_http(case,base,shared=None):
    method=case['test_method']; exp=case['expected']; actual=None
    with (nullcontext(shared) if shared else httpx.Client(base_url=base,timeout=15,trust_env=False)) as client:
        client.cookies.clear()
        client.headers['X-OMTC-QA-Date']=case['clock']
        if method=='raw_api':
            response=client.post('/api/chat',content=json.dumps(case['payload'],ensure_ascii=False).encode(),headers={'Content-Type':'application/json'})
        elif method=='malformed_json': response=client.post('/api/chat',content=case['raw'],headers={'Content-Type':'application/json'})
        elif method=='body_cap': response=client.post('/api/chat',content=(b'{"message":"help"}'+b' '*case['size'])[:case['size']],headers={'Content-Type':'application/json'})
        elif method=='http_method': response=client.request(case['http_method'],'/api/chat')
        elif method=='asset':
            response=client.get(case['route'])
            assert response.status_code==200
            if case['route']=='/static/chat.js': assert 'textContent' in response.text and 'innerHTML' not in response.text
            if case['route']=='/': assert 'charset="utf-8"' in response.text and 'தமிழ்' in response.text
            return {'http':response.status_code,'bytes':len(response.content)}
        else:
            observations=[]; preferred=None
            for step in case['steps']:
                response=client.post('/api/chat',json=step)
                assert response.status_code==200,f'HTTP {response.status_code}: {response.text[:300]}'
                actual=response.json()
                case['_observed']=actual
                observations.append({'request':step,'response':actual,'http':response.status_code})
                case['_steps_observed']=observations
                explicit=step.get('language','auto')
                if explicit!='auto': preferred=explicit
                else:
                    phrase=step['message'].casefold()
                    for text,lang in [('tamil la sollu','ta'),('tanglish la sollu','tanglish'),('answer in english','en'),('english la sollu','en')]:
                        if text in phrase: preferred=lang
                if preferred is None: preferred=case['language_expectation']
                assert actual['response_language']==preferred,'Response language changed within conversation without an explicit request'
            check_answer(actual,exp,case['language_expectation'])
            if case.get('detected_expectation'): assert actual['detected_language']==case['detected_expectation'],f'detected: {actual["detected_language"]} != {case["detected_expectation"]}'
            if case.get('check_reset'): assert actual['conversation']['pending'] is None
            if case.get('utf8_check'): assert 'charset=utf-8' in response.headers['content-type'] and 'திதி'.encode() in response.content if case['language_expectation']=='ta' else 'charset=utf-8' in response.headers['content-type']
            if case.get('security_check'):
                assert 'Traceback' not in actual['answer'] and 'DATABASE_URL=' not in actual['answer']
            return actual
        actual={'http':response.status_code,'body':response.text[:1000]}
        case['_observed']=actual
        if 'http_any' in exp: assert response.status_code in exp['http_any'],actual
        else: assert response.status_code==exp['http'],actual
        return actual


def summarize(results,label):
    statuses=Counter(r['result'] for r in results)
    executed=sum(statuses[k] for k in ('passed','failed','error'))
    categories={}; languages={}
    for field,target in [('category',categories),('language_expectation',languages)]:
        for key in sorted({r[field] for r in results}): target[key]=dict(Counter(r['result'] for r in results if r[field]==key))
    summary={'label':label,'total':len(results),'unique_ids':len({r['id'] for r in results}),
        'executed':executed,'counts':dict(statuses),'pass_rate':statuses['passed']/executed if executed else 0,
        'pass_rate_denominator':'passed + failed + error; blocked/review/skipped excluded',
        'by_category':categories,'by_language':languages,
        'failure_types':dict(Counter(r.get('error_category') for r in results if r['result'] in ('failed','error')))}
    return summary


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--label',default='run-'+str(time.time_ns())); parser.add_argument('--category'); parser.add_argument('--ids',nargs='*'); args=parser.parse_args()
    # Only this QA process and its children are changed, never the caller's shell
    # or production settings. All fault engines are disposable copies.
    os.environ['APP_ENV']='development'
    OUT.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(filename=OUT/f'{args.label}-component-errors.log',encoding='utf-8',level=logging.ERROR)
    if (OUT/f'{args.label}.json').exists(): raise SystemExit('Report already exists; choose a new label to preserve prior evidence')
    backup()
    corpus=json.loads(CORPUS.read_text(encoding='utf-8'))['cases']
    fixture=json.loads((CASES/'source-fixtures.json').read_text(encoding='utf-8'))
    originals={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in fixture['identity']}
    assert originals==fixture['identity'],'Source/database identity drifted from frozen oracle; review before regenerating'
    snapshot=OUT/'application-snapshot.db'
    if not snapshot.exists():
        with sqlite3.connect('file:'+str(ROOT/'calendar.local.db')+'?mode=ro',uri=True) as src, sqlite3.connect(snapshot) as dst: src.backup(dst)
    with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    env={**os.environ,'OMTC_QA_DATABASE':str(snapshot),'APP_ENV':'development'}
    logfile=(OUT/f'{args.label}-server.log').open('w',encoding='utf-8')
    process=subprocess.Popen([sys.executable,'-m','uvicorn','qa_suite.server:app','--host','127.0.0.1','--port',str(port),'--log-level','warning'],cwd=ROOT,env=env,stdout=logfile,stderr=subprocess.STDOUT)
    base=f'http://127.0.0.1:{port}'; results=[]
    try:
        for _ in range(100):
            if process.poll() is not None: raise RuntimeError('QA server failed; inspect server log')
            try:
                if httpx.get(base+'/openapi.json',timeout=1).status_code==200: break
            except httpx.HTTPError: time.sleep(.05)
        else: raise RuntimeError('QA server did not become ready')
        selected=[c for c in corpus if (not args.category or c['category']==args.category) and (not args.ids or c['id'] in args.ids)]
        if not selected: raise ValueError('No cases matched the requested selection')
        shared=httpx.Client(base_url=base,timeout=15,trust_env=False)
        for index,case in enumerate(selected,1):
            start=time.perf_counter(); row=dict(case); actual=None
            if case['test_method']=='review':
                row.update(result='blocked' if any(w in case['focus'] for w in ('PostgreSQL','provider','Multi-worker','simultaneous')) else 'review',actual=case['expected']['reason'],elapsed_ms=0)
            else:
                try:
                    actual=run_http(case,base,shared) if case['test_method'] in ('http','raw_api','malformed_json','body_cap','http_method','asset') else component(case,snapshot)
                    row.update(result='passed',actual=actual)
                except Exception as error:
                    category='conversation_context' if case['category']=='conversation' else 'language_detection' if 'language:' in str(error) or 'detected:' in str(error) else 'database_query_or_mapping' if 'records' in str(error) or 'record mismatch' in str(error) else 'api_security' if case['category']=='integrity_api_security' else 'intent_or_date'
                    row.update(result='failed' if isinstance(error,AssertionError) else 'error',actual=case.get('_observed',actual),
                        error_category=category,error_type=type(error).__name__,error=str(error))
                row['elapsed_ms']=round((time.perf_counter()-start)*1000,3)
            results.append(row)
            if case.get('_steps_observed'): row['step_results']=case['_steps_observed']
            if index%100==0: print(f'{args.label}: {index}/{len(selected)} '+str(dict(Counter(r['result'] for r in results))),flush=True)
        shared.close()
    finally:
        process.terminate()
        try: process.wait(timeout=10)
        except subprocess.TimeoutExpired: process.kill(); process.wait()
        logfile.close()
    assert originals=={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in originals},'Original source/database modified'
    summary=summarize(results,args.label)
    payload={'summary':summary,'corpus_sha256':hashlib.sha256(CORPUS.read_bytes()).hexdigest(),'source_identity':originals,'results':results}
    (OUT/f'{args.label}.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    failures=[r for r in results if r['result'] in ('failed','error')]
    (OUT/f'{args.label}-failures.json').write_text(json.dumps(failures,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=[f'# {args.label}: 1,000-case quality suite','',json.dumps(summary,ensure_ascii=False,indent=2),'','## Reproductions','']
    for r in failures: lines.append(f"- {r['id']} ({r['focus']}): {r['error']}. `python -m qa_suite.run --label reproduce-{r['id']} --ids {r['id']}`")
    (OUT/f'{args.label}.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    if failures: raise SystemExit(1)


if __name__=='__main__': main()
