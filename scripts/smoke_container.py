"""Validate a built image against a read-only local calendar, without AWS."""
import hashlib
import json
from pathlib import Path
import subprocess
import time
import uuid
import httpx


def main():
    root=Path(__file__).resolve().parents[1]
    database=root/'calendar.local.db'
    before=hashlib.sha256(database.read_bytes()).hexdigest()
    name='omtc-image-smoke-'+uuid.uuid4().hex
    try:
        subprocess.run(['docker','run','--detach','--name',name,'--read-only','--tmpfs','/tmp','--cap-drop','ALL',
                        '--security-opt','no-new-privileges:true','--publish','127.0.0.1::8000',
                        '--mount',f'type=bind,source={database},target=/data/calendar.db,readonly',
                        '--env','APP_ENV=development','--env','DATABASE_URL=sqlite:///file:/data/calendar.db?mode=ro&uri=true',
                        'om-tamil-calendar:validation'],check=True,stdout=subprocess.DEVNULL)
        binding=subprocess.check_output(['docker','port',name,'8000/tcp'],text=True).strip()
        url='http://127.0.0.1:'+binding.rsplit(':',1)[1]
        with httpx.Client(base_url=url,timeout=5,trust_env=False) as client:
            for _ in range(80):
                try:
                    if client.get('/healthz').status_code==200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError('Image did not become healthy')
            assert client.get('/readyz').json()['ready']
            assert client.get('/readyz/knowledge').status_code==503
            assert 'content-security-policy' in client.get('/').headers
            answer=client.post('/api/chat',json={'message':'2026-10-23 thithi','language':'ta'})
            assert answer.status_code==200 and answer.json()['intent']=='thithi'
            assert answer.headers['cache-control']=='no-store'
        inspection=json.loads(subprocess.check_output(['docker','inspect',name],text=True))[0]
        assert inspection['Config']['User']=='calendar'
        assert inspection['HostConfig']['ReadonlyRootfs']
        report={'image':'om-tamil-calendar:validation','platform':'Docker Linux','nonroot':True,'readonly_root':True,
                'health':'passed','readiness':'passed','calendar_query':'passed','cloud_deployed':False}
        output=root/'reports/enterprise/container-smoke.json'
        output.write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
    finally:
        subprocess.run(['docker','rm','--force',name],check=True,stdout=subprocess.DEVNULL)
        assert hashlib.sha256(database.read_bytes()).hexdigest()==before


if __name__=='__main__':
    main()
