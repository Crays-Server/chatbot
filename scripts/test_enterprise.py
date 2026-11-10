"""Full local tests with disposable PostgreSQL, authenticated Redis and Qdrant."""
from pathlib import Path
import os
import secrets
import subprocess
import sys
import time
import uuid
import httpx
import redis

ROOT=Path(__file__).resolve().parents[1]


def main():
    names=[]
    env={**os.environ}
    try:
        secret=secrets.token_urlsafe(32)
        key=secrets.token_urlsafe(32)
        env['QDRANT__SERVICE__API_KEY']=key
        def start(kind,image,port,extra=()):
            name='omtc-test-'+kind+'-'+uuid.uuid4().hex
            names.append(name)
            subprocess.run(['docker','run','--detach','--name',name,'--publish',f'127.0.0.1::{port}',*extra,image,
                            *(['redis-server','--requirepass',secret] if kind=='redis' else [])],env=env,check=True,stdout=subprocess.DEVNULL)
            binding=subprocess.check_output(['docker','port',name,f'{port}/tcp'],text=True).strip()
            return int(binding.rsplit(':',1)[1])
        redis_port=start('redis','redis:7-alpine',6379)
        qdrant_port=start('qdrant','qdrant/qdrant:v1.20.0',6333,('--env','QDRANT__SERVICE__API_KEY'))
        env.pop('QDRANT__SERVICE__API_KEY')
        env['OMTC_REDIS_TEST_URL']=f'redis://:{secret}@127.0.0.1:{redis_port}/0'
        env['OMTC_QDRANT_TEST_URL']=f'http://127.0.0.1:{qdrant_port}'
        env['QDRANT_API_KEY']=key
        client=redis.Redis.from_url(env['OMTC_REDIS_TEST_URL'],socket_connect_timeout=1,socket_timeout=1)
        try:
            for _ in range(60):
                try:
                    client.ping()
                    response=httpx.get(env['OMTC_QDRANT_TEST_URL']+'/readyz',headers={'api-key':key},timeout=1,trust_env=False)
                    if response.status_code==200:
                        break
                except (redis.RedisError,httpx.HTTPError):
                    pass
                time.sleep(1)
            else:
                raise RuntimeError('Disposable services did not become ready')
        finally:
            client.close()
        subprocess.run([sys.executable,'scripts/prepare_local.py'],cwd=ROOT,env=env,check=True)
        return subprocess.run([sys.executable,'scripts/test_postgresql.py'],cwd=ROOT,env=env).returncode
    finally:
        if names:
            subprocess.run(['docker','rm','--force','--volumes',*names],check=True,stdout=subprocess.DEVNULL)


if __name__=='__main__':
    raise SystemExit(main())
