"""Answer dates, unlike query windows, are safe referents for finite follow-ups."""
from datetime import date
import json
import os
from types import SimpleNamespace
import uuid

import pytest
from fastapi.testclient import TestClient

from calendar_chat.api import create_app
from calendar_chat.ai.orchestrator import Orchestrator
from calendar_chat.conversation import ConversationState, LastAnswer
from calendar_chat.repository import Repository
from calendar_chat.service import ChatService
from calendar_chat.sessions import encode, decode, RedisSessionStore
from calendar_db.settings import make_engine


TODAY = date(2026,11,10)
DIWALI = date(2027,10,28)


@pytest.fixture(scope='module')
def chat():
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    yield ChatService(Repository(engine),clock=lambda:TODAY)
    engine.dispose()


@pytest.mark.parametrize('query,language',[
    ('Which weekday is that?','en'), ('What day is it?','en'),
    ('அது என்ன கிழமை?','ta'), ('அது எந்த கிழமை?','ta'),
    ('adhu enna kizhamai?','tanglish'),
])
def test_festival_answer_weekday(chat,query,language):
    state=ConversationState()
    first=chat.answer('When next Diwali?',language,state)
    assert first['data']['start']==TODAY.isoformat()
    assert state.last_answer.date==DIWALI
    assert state.last_answer.answer_type=='festival'
    assert state.last_answer.festival==('DIWALI',True,'festival')
    assert state.last_answer.source_ids==[row['source_cell_id'] for row in first['data']['records']]
    reply=chat.answer(query,state=state)
    assert reply['status']=='ok'
    assert reply['data']['day']['date']==DIWALI
    assert reply['response_language']==language
    if language=='en':
        assert reply['answer']=='Thursday, 2027-10-28.'
    assert state.last_answer.date==DIWALI
    assert state.last_answer.answer_type=='weekday'


@pytest.mark.parametrize('query,language',[
    ('How many days are left?','en'),
    ('இன்னும் எத்தனை நாட்கள் உள்ளன?','ta'),
    ('innum ethana naal irukku?','tanglish'),
])
def test_days_remaining(chat,query,language):
    state=ConversationState()
    chat.answer('When next Diwali?',language,state)
    reply=chat.answer(query,state=state)
    assert reply['status']=='ok'
    assert reply['data']['days_remaining']==352
    assert reply['data']['day']['date']==DIWALI
    assert reply['response_language']==language


@pytest.mark.parametrize('query,language',[
    ('Tell me more about it.','en'), ('What about that date?','en'),
    ('அந்த தேதியை பற்றி சொல்லுங்கள்','ta'),
    ('andha thethi pathi sollu','tanglish'),
])
def test_explanatory_reference_uses_source_calendar(chat,query,language):
    state=ConversationState()
    chat.answer('When next Diwali?',language,state)
    reply=chat.answer(query,state=state)
    assert reply['status']=='ok'
    assert reply['data']['day']==chat.repo.day(DIWALI)
    assert reply['data']['festival']=='DIWALI'
    assert state.last_answer.festival==('DIWALI',True,'festival')


def test_new_festival_updates_referent_and_multiple_followups(chat):
    state=ConversationState()
    chat.answer('When next Diwali?','en',state)
    pongal=chat.answer('When is Pongal?',state=state)
    assert pongal['status']=='ok'
    assert all(row['label']=='PONGAL' for row in pongal['data']['records'])
    target=pongal['data']['records'][0]['date']
    assert target!=DIWALI and target>=TODAY
    for query in ('Which weekday is that?','How many days are left?','Tell me more about it.','What day is it?'):
        reply=chat.answer(query,state=state)
        assert reply['status']=='ok'
        assert reply['data']['day']['date']==target
        assert state.last_answer.festival==('PONGAL',True,'festival')


@pytest.mark.parametrize('query,expected',[
    ('Which weekday is that 2027-10-29?',date(2027,10,29)),
    ('What day is it tomorrow?',date(2026,11,11)),
])
def test_explicit_date_overrides_answer(chat,query,expected):
    state=ConversationState()
    chat.answer('When next Diwali?','en',state)
    reply=chat.answer(query,state=state)
    assert reply['status']=='ok' and reply['data']['day']['date']==expected
    assert reply['diagnostics']['date_reference']=='explicit'
    assert state.last_answer.festival is None
    assert chat.answer('What day is it?',state=state)['data']['day']['date']==expected


@pytest.mark.parametrize('query',[
    'Which weekday is that 2027-02-30?',
    'Which weekday is that 2026-11-10 2027-10-28?',
])
def test_invalid_or_conflicting_explicit_date_never_falls_back(chat,query):
    state=ConversationState()
    chat.answer('When next Diwali?','en',state)
    assert chat.answer(query,state=state)['status']=='clarification'


def test_new_independent_question_does_not_inherit_festival_window(chat):
    state=ConversationState()
    chat.answer('When next Diwali?','en',state)
    reply=chat.answer('What is thithi?',state=state)
    assert reply['status']=='clarification'
    assert reply['data']=={}
    reply=chat.answer('today thithi',state=state)
    assert reply['data']['day']['date']==TODAY
    assert chat.answer('What day is it?',state=state)['data']['day']['date']==TODAY


def test_no_single_answer_date_requires_clarification(chat):
    for state in (ConversationState(),decode('{"version":1}')):
        assert chat.answer('Which weekday is that?','en',state)['status']=='clarification'
    state=ConversationState()
    chat.answer('When next Diwali?','en',state)
    many=chat.answer('2027 festivals',state=state)
    assert many['status']=='ok' and len({row['date'] for row in many['data']['records']})>1
    assert state.last_answer is None
    assert chat.answer('What day is it?',state=state)['status']=='clarification'


def test_session_serialization_legacy_and_validation(chat):
    state=ConversationState()
    chat.answer('When next Diwali?','en',state)
    restored=decode(encode(state))
    assert restored==state
    assert chat.answer('Which weekday is that?',state=restored)['answer']=='Thursday, 2027-10-28.'
    old=json.loads(encode(state))
    del old['last_answer']
    assert decode(json.dumps(old)).last_answer is None
    for value in ('2027-02-30','not-a-date'):
        broken=json.loads(encode(state))
        broken['last_answer']['date']=value
        with pytest.raises(ValueError):
            decode(json.dumps(broken))


def test_reference_paths_never_reach_llm(chat):
    def fail(*args):
        pytest.fail('Deterministic date follow-up reached knowledge provider')
    bot=Orchestrator(chat,SimpleNamespace(answer=fail),enabled=True)
    state=ConversationState()
    bot.answer('When next Diwali?','en',state)
    for query in ('Which weekday is that?','How many days are left?','Tell me more about it.'):
        assert bot.answer(query,state=state)['status']=='ok'


def test_http_sessions_isolated_and_reset(chat):
    app=create_app(engine=chat.repo.engine,clock=lambda:TODAY,rate_limit_requests=0)
    with TestClient(app) as first, TestClient(app) as second:
        first.post('/api/chat',json={'message':'When next Diwali?','language':'en'})
        reply=first.post('/api/chat',json={'message':'Which weekday is that?'}).json()
        assert reply['answer']=='Thursday, 2027-10-28.'
        assert second.post('/api/chat',json={'message':'Which weekday is that?','language':'en'}).json()['status']=='clarification'
        first.post('/api/chat',json={'message':'reset conversation'})
        assert first.post('/api/chat',json={'message':'Which weekday is that?'}).json()['status']=='clarification'


def test_real_redis_reference_across_workers_and_owner_isolation(chat):
    url=os.environ.get('OMTC_REDIS_TEST_URL')
    if not url:
        pytest.skip('Live Redis required')
    import redis
    namespace='omtc:reference-test:'+uuid.uuid4().hex
    client=redis.Redis.from_url(url)
    stores=[RedisSessionStore(client,namespace=namespace) for _ in range(2)]
    try:
        with stores[0].session(None,owner='tenant:first') as (token,state):
            chat.answer('When next Diwali?','en',state)
        with stores[1].session(token,owner='tenant:first') as (_,state):
            assert chat.answer('Which weekday is that?',state=state)['answer']=='Thursday, 2027-10-28.'
        with stores[1].session(token,owner='tenant:second') as (_,state):
            assert state.last_answer is None
            assert chat.answer('Which weekday is that?','en',state)['status']=='clarification'
    finally:
        for key in client.scan_iter(namespace+':*'):
            client.delete(key)
        client.close()
