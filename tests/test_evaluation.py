import os
import socket
import subprocess
import sys
import time
import json
from pathlib import Path

import httpx
import pytest

from calendar_chat.evaluation.retrieval_eval import retrieval_metrics
from calendar_chat.evaluation.answer_eval import answer_metrics
from calendar_chat.evaluation.run import evaluate


def test_evaluation_metrics_do_not_count_empty_answers_as_success():
    assert retrieval_metrics([],['required'])['recall_at_k']==0
    assert answer_metrics('{"claims":[]}',[])['grounded'] is False
    assert answer_metrics('{"answer":"invented"}',[])['unsupported_answer'] is True
    report=evaluate()
    assert report['classification_accuracy']==1
    assert report['cross_tenant_denied']
    assert report['no_evidence_status']=='no_results'
    assert all(row['hits']==1 and row['source_quote_preserved'] for row in report['retrieval_and_language'])


def test_two_uvicorn_workers_share_redis_conversation(tmp_path):
    redis_url=os.environ.get('OMTC_REDIS_TEST_URL')
    if not redis_url:
        pytest.skip('Live Redis URL required for multi-worker HTTP validation')
    import psutil
    listeners=[socket.socket(),socket.socket()]
    for sock in listeners:
        sock.bind(('127.0.0.1',0))
    ports=[sock.getsockname()[1] for sock in listeners]
    for sock in listeners:
        sock.close()
    env={**os.environ,'OMTC_DISTRIBUTED_QA':'1','APP_ENV':'development','AUTH_MODE':'public',
         'DATABASE_URL':'sqlite:///file:calendar.local.db?mode=ro&uri=true','SESSION_BACKEND':'redis',
         'REDIS_URL':redis_url,'RATE_LIMIT_BACKEND':'memory','CHAT_RATE_LIMIT':'0',
         'DOCUMENTS_ENABLED':'false','HYBRID_AI_ENABLED':'false'}
    root=Path(__file__).resolve().parents[1]
    with (tmp_path/'workers.log').open('w') as log:
        processes=[]
        try:
            for port in ports:
                processes.append(subprocess.Popen([sys.executable,'-m','uvicorn','qa_suite.distributed_server:app','--host','127.0.0.1','--port',str(port),'--no-access-log'],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT))
            urls=[f'http://127.0.0.1:{port}' for port in ports]
            for url in urls:
                for _ in range(60):
                    try:
                        if httpx.get(url+'/api/auth/config',timeout=1,trust_env=False).status_code==200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.2)
                else:
                    pytest.fail('Worker server failed to start')
            workers=set()
            with httpx.Client(timeout=10,trust_env=False,limits=httpx.Limits(max_keepalive_connections=0)) as client:
                first=client.post(urls[0]+'/api/chat',json={'message':'2026-10-23 thithi','language':'en'})
                assert first.status_code==200
                records=first.json()['data']
                workers.add(first.headers['X-QA-Worker'])
                for index in range(24):
                    language=['ta','tanglish','en'][index%3]
                    message={'ta':'Tamil la sollu','en':'Answer in English','tanglish':'Tanglish la sollu'}[language]
                    response=client.post(urls[(index+1)%2]+'/api/chat',json={'message':message})
                    assert response.status_code==200
                    assert response.json()['data']==records
                    assert response.json()['response_language']==language
                    workers.add(response.headers['X-QA-Worker'])
            assert len(workers)==2
            report={'workers_observed':len(workers),'followups':24,'status':'passed','rate_limiting':'tested separately',
                    'topology':'two independent Uvicorn worker processes, explicitly alternating requests'}
            target=root/'reports'/'enterprise'/'multiworker.json'
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(report,indent=2))
        finally:
            for process in processes:
                try:
                    children=psutil.Process(process.pid).children(recursive=True)
                except psutil.NoSuchProcess:
                    children=[]
                for child in children:
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                if process.poll() is None:
                    process.terminate()
                _,alive=psutil.wait_procs(children,timeout=5)
                for child in alive:
                    child.kill()
                process.wait(timeout=10)
