from contextlib import contextmanager
import os
from types import SimpleNamespace
import time
import uuid

from fastapi import HTTPException
from fastapi.testclient import TestClient
import jwt
import pytest

from calendar_chat.api import create_app
from calendar_chat.security import Authenticator
from calendar_chat.sessions import RedisSessionStore
from calendar_db.settings import make_engine


def test_jwks_outage_is_service_failure_not_claim_acceptance():
    def offline(token):
        raise jwt.PyJWKClientConnectionError('private endpoint error')
    auth=Authenticator('oidc','https://issuer.example','api','https://issuer.example/keys',SimpleNamespace(get_signing_key_from_jwt=offline))
    with pytest.raises(HTTPException) as error:
        auth.authenticate('Bearer untrusted')
    assert error.value.status_code==503


def test_session_failure_returns_redacted_503(caplog):
    import redis
    def offline(*args):
        raise redis.ConnectionError('DO_NOT_LOG_PRIVATE_TOKEN')
    client=SimpleNamespace(exists=offline,close=lambda:None)
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    app=create_app(engine)
    try:
        with TestClient(app) as http:
            app.state.sessions=RedisSessionStore(client)
            response=http.post('/api/chat',json={'message':'help'})
            assert response.status_code==503
            assert 'DO_NOT_LOG' not in response.text+caplog.text
    finally:
        engine.dispose()


def test_rate_redis_failure_returns_503(monkeypatch):
    from redis import asyncio as redis_async
    from redis.exceptions import ConnectionError
    class Offline:
        async def eval(self,*args):
            raise ConnectionError('private')
        async def aclose(self):
            pass
    monkeypatch.setenv('RATE_LIMIT_BACKEND','redis')
    monkeypatch.setenv('REDIS_URL','redis://unused')
    monkeypatch.setattr(redis_async.Redis,'from_url',lambda *args,**kwargs:Offline())
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    try:
        with TestClient(create_app(engine)) as client:
            assert client.post('/api/chat',json={'message':'help'}).status_code==503
    finally:
        engine.dispose()


def test_real_redis_expiry_and_stale_worker_cannot_commit():
    url=os.environ.get('OMTC_REDIS_TEST_URL')
    if not url:
        pytest.skip('Live Redis URL required')
    import redis
    client=redis.Redis.from_url(url)
    prefix='omtc:failure-test:'+uuid.uuid4().hex
    store=RedisSessionStore(client,ttl_seconds=1,namespace=prefix)
    try:
        with store.session(None) as (token,state):
            state.preferred_language='ta'
        time.sleep(1.1)
        with store.session(token) as (new_token,state):
            assert token!=new_token and state.preferred_language is None
        stale=RedisSessionStore(client,namespace=prefix+':stale',lease_seconds=.05)
        with pytest.raises(RuntimeError,match='lease expired'):
            with stale.session(None) as (_,state):
                state.preferred_language='ta'
                time.sleep(.1)
        assert not list(client.scan_iter(prefix+':stale:*'))
    finally:
        keys=list(client.scan_iter(prefix+':*'))
        if keys:
            client.delete(*keys)
        client.close()
