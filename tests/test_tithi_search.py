from datetime import date
import json
import sqlite3

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from calendar_chat.api import create_app
from calendar_chat.ai.context_resolver import ContextResolver, ResolutionError
from calendar_chat.ai.schemas import Understanding
from calendar_chat.ai.orchestrator import Orchestrator
from calendar_chat.conversation import ConversationState
from calendar_chat.repository import Repository, SourceReconciliationError
from calendar_chat.service import ChatService
from calendar_db.settings import make_engine
from calendar_db.schema_v1 import TABLES


@pytest.fixture(scope='module')
def calendar():
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    yield ChatService(Repository(engine),clock=lambda:date(2026,11,10))
    engine.dispose()


@pytest.mark.parametrize('query,language',[
    ('next amavasai epo','tanglish'),('next amavasai eppo','tanglish'),
    ('When is the next new moon?','en'),('அடுத்த அமாவாசை எப்போது?','ta'),
])
def test_next_amavasai_source_dates_and_language(calendar,query,language):
    state=ConversationState()
    bot=Orchestrator(calendar)
    calendar.answer('When next Diwali?','en',state)
    # Explicit current request language wins over the earlier Diwali language/date.
    reply=bot.answer(query,language,state)
    assert reply['status']=='ok' and reply['intent']=='thithi'
    assert reply['response_language']==language
    assert reply['data']['day']['date']==date(2026,12,8)
    assert reply['data']['occurrence_dates']==['2026-12-08','2026-12-09']
    assert all(row['value']=='AMAVASYA' and row['source_cell_id'] for row in reply['data']['records'])
    assert '2026-12-08' in reply['answer'] and '2026-12-09' in reply['answer']
    assert bot.answer('Which weekday is that?',state=state)['data']['day']['date']==date(2026,12,8)


def test_api_auto_language_and_cookie_context(calendar):
    with TestClient(create_app(calendar.repo.engine,clock=lambda:date(2026,11,10),rate_limit_requests=0)) as client:
        reply=client.post('/api/chat',json={'message':'next amavasai epo'}).json()
        assert reply['status']=='ok' and reply['response_language']=='tanglish'
        assert reply['detected_language']=='tanglish'
        assert reply['data']['occurrence_dates']==['2026-12-08','2026-12-09']


def test_full_moon_is_a_tithi_lookup_not_an_astronomical_prediction(calendar):
    reply=Orchestrator(calendar).answer('When is the next full moon?','en')
    assert reply['status']=='ok' and reply['intent']=='thithi'
    assert all(row['value']=='PURNIMA' for row in reply['data']['records'])


def test_explicit_date_and_missing_record(calendar):
    bot=Orchestrator(calendar)
    reply=bot.answer('next amavasai epo 2026-12-09','en')
    assert reply['data']['day']['date']==date(2026,12,9)
    assert reply['data']['occurrence_dates']==['2026-12-09']
    missing=bot.answer('next amavasai epo 2026-11-10','en')
    assert missing['status']=='no_results' and missing['data']['records']==[]


def test_model_cannot_invent_tithi_or_date(calendar):
    resolver=ContextResolver(calendar)
    value=Understanding(intent='thithi',entities={'tithi':'amavasai'},confidence=.95,resolved_date=date(2099,1,1))
    assert resolver.resolve(value,'next amavasai epo').dates.start==date(2026,12,8)
    with pytest.raises(ResolutionError):
        resolver.resolve(value,'next pournami eppo')


def test_corrupt_tithi_results_are_not_presented_as_absent(tmp_path):
    target=tmp_path/'copied.db'
    with sqlite3.connect('file:calendar.local.db?mode=ro',uri=True) as source, sqlite3.connect(target) as copy:
        source.backup(copy)
    engine=make_engine('sqlite:///'+target.as_posix())
    try:
        repository=Repository(engine)
        p=TABLES['panchangam_events']
        with engine.begin() as connection:
            connection.execute(sa.delete(p).where(p.c.source_cell_id==32541))
        with pytest.raises(SourceReconciliationError):
            repository.next_tithi('AMAVASYA',date(2026,11,10),repository.end)
    finally:
        engine.dispose()
