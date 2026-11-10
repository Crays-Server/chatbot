from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
import uuid

import pytest
from calendar_chat.conversation import ConversationState, PendingQuery
from calendar_chat.language import DateResult
from calendar_chat.sessions import encode, decode, RedisSessionStore


def test_session_json_roundtrip_and_invalid_version():
    state = ConversationState(preferred_language='ta', last_query=PendingQuery(
        'festival', dates=DateResult(date(2026, 1, 1), date(2026, 1, 1)), festival=('DIWALI', True, 'festival')))
    assert decode(encode(state)) == state
    with pytest.raises(ValueError):
        decode('{"version":2}')
    with pytest.raises(ValueError):
        decode('{"version":1,"unexpected":true}')


@pytest.fixture
def client():
    import redis
    url = os.environ.get('OMTC_REDIS_TEST_URL')
    if not url:
        pytest.skip('OMTC_REDIS_TEST_URL required for live Redis tests')
    client = redis.Redis.from_url(url, socket_timeout=2)
    client.ping()
    yield client
    client.close()


def test_multiple_workers_serialize_updates_and_expire(client):
    prefix = 'omtc:test:' + uuid.uuid4().hex
    stores = [RedisSessionStore(client, ttl_seconds=1, namespace=prefix) for _ in range(2)]
    with stores[0].session(None) as (token, state):
        state.preferred_language = 'ta'
        state.last_query = PendingQuery('festival')
    def update(index):
        with stores[index % 2].session(token) as (_, state):
            state.last_query.missing.append(str(index))
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(update, range(4)))
    with stores[1].session(token) as (_, state):
        assert state.preferred_language == 'ta'
        assert len(state.last_query.missing) == 4
    keys = list(client.scan_iter(prefix + ':*'))
    assert all(0 < client.ttl(key) <= 1 for key in keys)
    for key in keys:
        client.delete(key)
    with stores[0].session(token) as (_, state):
        assert state.preferred_language is None


def test_redis_failure_does_not_create_local_fallback():
    import redis
    store = RedisSessionStore(redis.Redis(host='127.0.0.1', port=1, socket_connect_timeout=.1))
    with pytest.raises(redis.RedisError):
        with store.session(None):
            pytest.fail('Unavailable Redis must fail closed')
