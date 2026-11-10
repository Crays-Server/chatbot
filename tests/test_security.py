import time
from types import SimpleNamespace
import os
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient

from calendar_chat.security import Authenticator, Identity, can_read
from calendar_chat.conversation import SessionStore
from calendar_chat.api import create_app
from calendar_db.settings import make_engine


@pytest.fixture
def signing():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    client = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key()))
    auth = Authenticator('oidc', 'https://issuer.example', 'calendar-api', 'https://issuer.example/keys', client)
    claims = {'iss':'https://issuer.example','aud':'calendar-api','iat':int(time.time()),
              'exp':int(time.time())+60,'sub':'u1','tenant_id':'t1','roles':['User']}
    return key, auth, claims


@pytest.mark.parametrize('change', [{'aud':'wrong'}, {'iss':'https://wrong'}, {'exp':0}, {'tenant_id':''}])
def test_invalid_verified_claims_rejected(signing, change):
    key, auth, claims = signing
    claims.update(change)
    with pytest.raises(HTTPException) as error:
        auth.authenticate('Bearer ' + jwt.encode(claims, key, algorithm='RS256'))
    assert error.value.status_code == 401


def test_signature_roles_and_tenant_authorization(signing):
    key, auth, claims = signing
    token = jwt.encode(claims, key, algorithm='RS256')
    user = auth.authenticate('Bearer ' + token)
    assert user == Identity('u1','t1',('User',))
    doc = dict(tenant_id='t1',owner_id='someone',allowed_roles=['User'])
    assert can_read(doc, user)
    assert not can_read({**doc,'tenant_id':'other'}, Identity('admin','t1',('Admin',)))
    with pytest.raises(HTTPException):
        user.require(['Admin'])
    wrong = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(HTTPException):
        auth.authenticate('Bearer ' + jwt.encode(claims, wrong, algorithm='RS256'))
    with pytest.raises(HTTPException):
        auth.authenticate('Bearer ' + jwt.encode(claims, 'test-only-HMAC-key-for-algorithm-confusion-check', algorithm='HS256'))


def test_development_auth_forbidden_in_production(monkeypatch):
    monkeypatch.setenv('APP_ENV','production')
    with pytest.raises(ValueError):
        Authenticator('development')


def test_cookie_cannot_cross_user_identity():
    store = SessionStore()
    with store.session(None,owner='tenant:user1') as (token,state):
        state.preferred_language='ta'
    with store.session(token,owner='tenant:user2') as (other,state):
        assert other != token
        assert state.preferred_language is None


def test_redis_limit_shared_across_apps(monkeypatch):
    url=os.environ.get('OMTC_REDIS_TEST_URL')
    if not url:
        pytest.skip('Live Redis URL required')
    import redis
    client=redis.Redis.from_url(url)
    # Rate keys intentionally share across app instances; unique test client IP.
    monkeypatch.setenv('RATE_LIMIT_BACKEND','redis')
    monkeypatch.setenv('REDIS_URL',url)
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    try:
        address=uuid.uuid4().hex
        with TestClient(create_app(engine,rate_limit_requests=1),client=(address,50000)) as a, TestClient(create_app(engine,rate_limit_requests=1),client=(address,50000)) as b:
            assert a.post('/api/chat',json={'message':'help'}).status_code==200
            assert b.post('/api/chat',json={'message':'help'}).status_code==429
    finally:
        engine.dispose()
        client.close()
