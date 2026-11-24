from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from calendar_chat.api import create_app
from calendar_db.settings import make_engine


@pytest.fixture
def calendar_client(monkeypatch):
    for key,value in {'APP_ENV':'test','SESSION_BACKEND':'memory','RATE_LIMIT_BACKEND':'memory',
        'AUTH_MODE':'public','LLM_BACKEND':'disabled','UNDERSTANDING_ENABLED':'false',
        'HYBRID_AI_ENABLED':'false','DOCUMENTS_ENABLED':'false','RAG_ENABLED':'false',
        'CALENDAR_VERIFIED_FAST_PATH':'false','OM_TAMIL_ONLY':'false'}.items():
        monkeypatch.setenv(key,value)
    path=Path('calendar.local.db').resolve().as_posix()
    engine=make_engine('sqlite:///file:'+path+'?mode=ro&uri=true')
    now=[date(2026,11,19)]
    app=create_app(engine,clock=lambda:now[0],rate_limit_requests=0)
    try:
        with TestClient(app) as client:
            yield client,app,now
    finally:
        engine.dispose()


def test_date_specific_source_backed_home(calendar_client):
    client,app,_=calendar_client
    response=client.get('/api/home')
    data=response.json()
    assert response.status_code==200
    assert data['date']=='2026-11-19'
    assert data['timezone']=='Asia/Kolkata'
    assert len(data['suggestions'])==10
    assert len(data['featured'])==6
    assert len({s['id'] for s in data['suggestions']})==10
    assert not {'rahu_kalam','yamagandam','kuligai'} & {s['id'] for s in data['suggestions']}
    day=app.state.chat.repo.day(date(2026,11,19))
    assert data['tamil_date']['day']==day['tamil_date']
    assert all(s['date']==data['date'] and data['date'] in s['question'] for s in data['suggestions'])


def test_all_shortcuts_use_existing_calendar_logic(calendar_client):
    client,app,_=calendar_client
    for item in client.get('/api/home').json()['suggestions']:
        result=app.state.chat.answer(item['question'],'ta')
        assert result['intent']==item['intent'],item
        if item['id']=='rasi_palan':
            assert result['status']=='clarification'  # Never invent the user's Rasi.
        else:
            assert result['status'] in ('ok','no_results'),item
        if 'day' in result['data']:
            assert result['data']['day']['date']==date(2026,11,19)
        if item['id']=='gowri':
            assert all(row['kind']=='GOWRI_NALLA' for row in result['data']['records'])


def test_nalla_neram_matches_actual_source_rows(calendar_client):
    client,app,_=calendar_client
    item=next(s for s in client.get('/api/home').json()['suggestions'] if s['id']=='nalla_neram')
    response=client.post('/api/chat',json={'message':item['question'],'language':'ta'})
    assert response.status_code==200
    answer=response.json()
    day=app.state.chat.repo.day(date(2026,11,19))
    expected=app.state.chat.repo.rows('auspicious_timings',day['id'])
    assert [(r['id'],r['timing_value'],r['source_cell_id']) for r in answer['data']['records']]==[
        (r['id'],r['timing_value'],r['source_cell_id']) for r in expected]
    assert answer['data']['day']['date']=='2026-11-19'


def test_home_refreshes_and_does_not_mutate_conversation(calendar_client):
    client,app,now=calendar_client
    calls=[]
    original=app.state.orchestrator.answer
    app.state.orchestrator.answer=lambda *args,**kwargs:(calls.append(1),original(*args,**kwargs))[1]
    first=client.get('/api/home').json()
    assert not client.cookies
    now[0]=date(2026,11,20)
    second=client.get('/api/home').json()
    assert second['date']!=first['date']
    assert all('2026-11-20' in s['question'] for s in second['suggestions'])
    assert not calls
    client.post('/api/chat',json={'message':second['suggestions'][1]['question'],'language':'ta'})
    assert calls==[1]


def test_no_records_no_invented_suggestions(calendar_client):
    client,_,now=calendar_client
    now[0]=date(2028,1,1)
    data=client.get('/api/home').json()
    assert data['status']=='no_data'
    assert data['suggestions']==data['featured']==[]
    assert data['tamil_date'] is None


def test_empty_optional_categories_are_not_advertised(calendar_client,monkeypatch):
    client,app,_=calendar_client
    monkeypatch.setattr(app.state.chat.repo,'rows',lambda *args,**kwargs:[])
    data=client.get('/api/home').json()
    ids={item['id'] for item in data['suggestions']}
    assert not ids & {'nalla_neram','gowri','nakshatra','thithi','rasi_palan'}


def test_home_failure_is_sanitized(calendar_client,monkeypatch):
    client,app,_=calendar_client
    def fail(*args):raise RuntimeError('PRIVATE_DATABASE_DETAILS')
    monkeypatch.setattr(app.state.chat.repo,'day',fail)
    response=client.get('/api/home')
    assert response.status_code==503
    assert 'PRIVATE_DATABASE_DETAILS' not in response.text


def test_home_preserves_authentication(calendar_client):
    client,app,_=calendar_client
    from calendar_chat.security import Authenticator
    # Reject arbitrary bearer headers even in public mode; no home auth bypass.
    assert client.get('/api/home',headers={'Authorization':'Bearer invalid'}).status_code==401


def test_home_page_text_only(calendar_client):
    client,_,_=calendar_client
    html=client.get('/').text
    assert '/static/home.js' in html
    assert '/static/chat.js' in html
    assert '/static/voice.js' not in html
    assert 'id="microphone"' not in html
    assert 'id="chat-form"' in html
