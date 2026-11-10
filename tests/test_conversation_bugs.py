"""Regressions for the actual reported conversations and imported records."""
from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from calendar_chat.api import create_app
from calendar_chat.conversation import ConversationState, SessionStore, SessionCapacityError
from calendar_chat.event_time import timing_context, normalize_end
from calendar_chat.repository import Repository, SourceReconciliationError
from calendar_chat.service import ChatService
from calendar_db.settings import make_engine

TODAY = date(2026,10,23)
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def service():
    source = ROOT/'CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx'
    database = ROOT/'calendar.local.db'
    hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (source,database)]
    engine = make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    yield ChatService(Repository(engine),clock=lambda:TODAY)
    engine.dispose()
    assert hashes==[hashlib.sha256(p.read_bytes()).hexdigest() for p in (source,database)]


@pytest.mark.parametrize('name',['kadagam','kadaka','kadaga rasi','kadaagama'])
def test_a_rasi_already_present_needs_no_clarification(service,name):
    state = ConversationState()
    answer = service.answer(f'{name} rasi palan enna iniku',state=state)
    assert answer['status']=='ok'
    assert answer['intent']=='rasi_palan'
    assert answer['response_language']=='tanglish'
    assert answer['data']['day']['date']==TODAY
    assert answer['data']['records'][0]['rasi_id']==4
    expected = service.repo.rows('rasi_palan',answer['data']['day']['id'],rasi_id=4)[0]
    assert answer['data']['records'][0]['prediction_text']==expected['prediction_text']
    assert state.pending is None


@pytest.mark.parametrize('first,rasi,day,language',[
    ('rasi palan enna','kadagam','today','tanglish'),
    ('ராசி பலன்','kadaka','இன்று','ta'),
    ('horoscope','கடகம்','iniku','en'),
    ('rasi palan enna','கடகம்','tomorrow','tanglish'),
])
def test_multiturn_rasi_date_and_language(service,first,rasi,day,language):
    state = ConversationState()
    first_reply = service.answer(first,state=state)
    assert first_reply['status']=='clarification'
    assert set(state.pending.missing)=={'rasi','date'}
    second_reply = service.answer(rasi,state=state)
    assert second_reply['intent']=='rasi_palan'
    assert state.pending.rasi=='4'
    assert state.pending.missing==['date']
    last = service.answer(day,state=state)
    assert last['status']=='ok'
    assert last['intent']=='rasi_palan'
    assert last['data']['records'][0]['rasi_id']==4
    assert last['data']['day']['date']==(date(2026,10,24) if day=='tomorrow' else TODAY)
    assert {first_reply['response_language'],second_reply['response_language'],last['response_language']}=={language}
    assert state.pending is None
    fresh_date = service.answer('today',state=state)
    # Completed context is now retained separately from pending clarifications:
    # the 1,000-case brief explicitly requires date-only refinements.
    assert fresh_date['intent']=='rasi_palan'
    assert fresh_date['data']['records'][0]['rasi_id']==4
    assert fresh_date['data']['day']['date']==TODAY


def test_known_date_retained_while_rasi_is_missing(service):
    state = ConversationState()
    service.answer('rasi palan enna iniku',state=state)
    assert state.pending.dates.start==TODAY
    reply = service.answer('kadagam',state=state)
    assert reply['status']=='ok'
    assert reply['data']['day']['date']==TODAY


def test_pending_intent_retained_for_language_clarification(service):
    state = ConversationState()
    reply = service.answer('today enna thithi',state=state)
    assert reply['status']=='clarification'
    assert state.pending.intent=='thithi'
    assert state.pending.missing==['language']
    final = service.answer('Tamil la sollu',state=state)
    assert final['intent']=='thithi'
    assert final['response_language']=='ta'
    assert final['data']['day']['date']==TODAY


@pytest.mark.parametrize('override,language',[
    ('Tamil la sollu','ta'),('Tanglish la sollu','tanglish'),('Answer in English','en'),
])
def test_language_override_during_pending_query(service,override,language):
    state = ConversationState()
    service.answer('rasi palan enna',state=state)
    service.answer('kadagam',state=state)
    change = service.answer(override,state=state)
    assert change['response_language']==language
    assert state.pending.rasi=='4'
    final = service.answer('today',state=state)
    assert final['response_language']==language
    assert final['intent']=='rasi_palan'


def test_new_intent_replaces_pending_and_invalid_date_does_not_execute(service):
    state = ConversationState()
    service.answer('rasi palan enna',state=state)
    reply = service.answer('tomorrow festival',state=state)
    assert reply['intent']=='festival'
    assert state.pending is None
    service.answer('kadagam rasi palan',state=state)
    assert service.answer('2026-02-30',state=state)['status']=='clarification'
    final = service.answer('இன்று',state=state)
    assert final['intent']=='rasi_palan'


def test_festival_year_followup_and_missing_prediction(service,monkeypatch):
    state = ConversationState()
    assert service.answer('When is Diwali in 2025 or 2026?',state=state)['status']=='clarification'
    final = service.answer('2026',state=state)
    assert final['intent']=='festival'
    assert final['data']['records'][0]['date']==date(2026,11,8)
    original = service.repo.rows
    monkeypatch.setattr(service.repo,'rows',lambda name,*a,**k:[] if name=='rasi_palan' else original(name,*a,**k))
    missing = service.answer('kadaagama rasi palan enna iniku')
    assert missing['status']=='no_results'
    assert missing['response_language']=='tanglish'
    assert missing['data']['records']==[]


@pytest.mark.parametrize('query,expected',[
    ('When is Diwali?',[date(2026,11,8)]),
    ('when diwali',[date(2026,11,8)]),
    ('When was Diwali in 2025?',[date(2025,10,20)]),
    ('When is Diwali in 2026?',[date(2026,11,8)]),
    ('When is Diwali in 2027?',[date(2027,10,28)]),
    ('தீபாவளி எப்போது?',[date(2026,11,8)]),
    ('Deepavali eppo?',[date(2026,11,8)]),
])
def test_b_festival_filter_year_and_upcoming(service,query,expected):
    result = service.answer(query)
    assert result['status']=='ok'
    assert [r['date'] for r in result['data']['records']]==expected
    assert all(r['label']=='DIWALI' and r['source_cell_id'] for r in result['data']['records'])
    assert result['diagnostics']['festival_source_check']['status']=='SOURCE_RECONCILED'
    assert '2025-01-01' not in result['answer']


@pytest.mark.parametrize('prior',['today thithi','today calendar','When is Diwali in 2026?'])
@pytest.mark.parametrize('query,language',[
    ('when next diwali','en'),
    ('அடுத்த தீபாவளி எப்போது?','ta'),
    ('adutha deepavali eppo','tanglish'),
])
@pytest.mark.parametrize('today,expected',[
    (date(2026,10,23),date(2026,11,8)),
    (date(2026,11,10),date(2027,10,28)),
])
def test_next_named_festival_does_not_inherit_previous_date(service,prior,query,language,today,expected):
    chat=ChatService(service.repo,clock=lambda:today)
    state=ConversationState()
    chat.answer(prior,requested_language=language,state=state)
    reply=chat.answer(query,state=state)
    assert reply['status']=='ok'
    assert reply['intent']=='festival'
    assert reply['response_language']==language
    assert [row['date'] for row in reply['data']['records']]==[expected]
    assert all(row['label']=='DIWALI' and row['source_cell_id'] for row in reply['data']['records'])
    assert state.last_query.dates.mode=='upcoming'


def test_next_diwali_http_cookie_followup(service):
    with TestClient(create_app(engine=service.repo.engine,clock=lambda:date(2026,11,10),rate_limit_requests=0)) as client:
        first=client.post('/api/chat',json={'message':'today thithi','language':'ta'})
        assert first.status_code==200
        response=client.post('/api/chat',json={'message':'when next diwali','language':'auto'})
        assert response.status_code==200
        reply=response.json()
        assert reply['status']=='ok'
        assert reply['response_language']=='ta'
        assert [row['date'] for row in reply['data']['records']]==['2027-10-28']


def test_c_tithi_source_clocks_and_date_boundary(service):
    result = service.answer('Inniku enna thithi?')
    first,second = result['data']['records']
    assert (first['value'],first['timing_value'])==('DVADASI','12:40 PM')
    assert (second['value'],second['timing_value'])==('TRAYODASI','A')
    context = result['data']['timing_context'][str(second['id'])]
    assert context['after_source_timing']=='12:40 PM'
    assert context['next_dated_source_timing']['date']=='2026-10-24'
    assert context['next_dated_source_timing']['value']=='12:20 PM'
    assert context['end_time']['iso']=='2026-10-24T12:20:00'
    assert context['following_event']['value']=='CHATURDASHI'
    assert context['following_event']['start_time']==context['end_time']
    assert '12:40 PM' in result['answer']
    assert '2026-10-24 12:20 PM' in result['answer']
    assert 'varai' in result['answer']
    assert 'After the preceding event' not in result['answer']


def test_confirmed_screenshot_nakshatra_transition_matches_database(service):
    result = service.answer('இன்று நட்சத்திரம்','ta')
    first,second = result['data']['records']
    assert (first['value'],first['timing_value'])==('POORATTATHI','08:08 PM')
    assert second['value']=='UTHIRATTATHI'
    context = result['data']['timing_context'][str(first['id'])]
    assert context['end_time']['iso']=='2026-10-23T20:08:00'
    assert context['following_event']['value']=='UTHIRATTATHI'
    assert context['following_event']['start_time']==context['end_time']
    assert '08:08 PM வரை' in result['answer']
    assert 'பின்னர்: உத்திரட்டாதி' in result['answer']


@pytest.mark.parametrize('clock,hour',[('12:00 AM',0),('12:00 PM',12),('01:00 AM',1),('11:59 PM',23)])
def test_end_time_noon_midnight(clock,hour):
    row = {'id':1,'timing_status':'RAW_TEXT','timing_value':clock}
    normalized = normalize_end(row,TODAY)
    assert normalized['time'].startswith(f'{hour:02d}:')
    assert normalized['source_clock']==clock
    assert normalized['timezone'] is None


@pytest.mark.parametrize('clock',[None,'A','F','-','_','13:00 PM','12:61 AM','08:08','24:00 AM','nonsense'])
def test_invalid_or_ambiguous_end_clock_never_fabricated(clock):
    assert normalize_end({'id':1,'timing_status':'RAW_TEXT','timing_value':clock},TODAY) is None


def test_ordered_transition_rollover_and_no_borrowing_unrelated_events():
    first = {'id':1,'kind':'TITHI','sequence':1,'value':'ONE','timing_status':'RAW_TEXT','timing_value':'11:30 PM'}
    second = {'id':2,'kind':'TITHI','sequence':2,'value':'TWO','timing_status':'RAW_TEXT','timing_value':'12:20 AM'}
    result = timing_context([first,second],[],date(2026,10,24))
    assert result['2']['end_time']['iso']=='2026-10-24T00:20:00'
    assert result['2']['end_time']['rollover_days']==1
    assert result['1']['following_event']['start_time']['iso']=='2026-10-23T23:30:00'
    second['timing_value']='A'
    second['timing_status']='AFTER'
    unrelated = {**first,'id':3,'value':'OTHER','timing_value':'01:20 PM'}
    later_matching = {**second,'id':4,'timing_status':'RAW_TEXT','timing_value':'02:20 PM'}
    assert timing_context([first,second],[unrelated,later_matching],date(2026,10,24))['2']['end_time'] is None


def test_missing_next_timing_never_invented():
    event = {'id':1,'kind':'TITHI','sequence':1,'value':'TRAYODASI','timing_status':'AFTER','timing_value':'A'}
    context = timing_context([event],[],date(2027,12,31))['1']
    assert context['next_dated_source_timing'] is None
    assert context['after_source_timing'] is None
    assert context['end_time'] is None


def test_source_clock_noon_midnight_and_ranges_are_not_rewritten(service):
    result = service.answer('2025-01-01 nalla neram','ta')
    rows = result['data']['records']
    for row,clock in zip(rows,['12:00 AM','12:00 PM','12:30 - 01:30','01:30 - 02 : 30']):
        row['timing_value'] = clock
        row['status'] = 'RAW_TEXT'
    service.render(result)
    assert all(row['timing_value'] in result['answer'] for row in rows)


@pytest.mark.parametrize('language,labels',[
    ('ta',['காலை நல்ல நேரம்','மாலை நல்ல நேரம்','காலை கௌரி நல்ல நேரம்','மாலை கௌரி நல்ல நேரம்']),
    ('tanglish',['Kaalai Nalla Neram','Maalai Nalla Neram','Kaalai Gowri Nalla Neram','Maalai Gowri Nalla Neram']),
])
def test_d_timing_labels_and_values(service,language,labels):
    answer = service.answer('Inniku nalla neram enna?',language)
    assert all(label in answer['answer'] for label in labels)
    expected = service.repo.rows('auspicious_timings',answer['data']['day']['id'])
    assert answer['data']['records']==expected
    assert all(row['timing_value'] in answer['answer'] for row in expected if row['timing_value'])


def test_e_empty_tomorrow_is_verified_against_source(service):
    result = service.answer('What festival is tomorrow?')
    assert result['intent']=='festival'
    assert result['status']=='no_results'
    assert result['data']['start']==result['data']['end']=='2026-10-24'
    assert result['data']['records']==[]
    audit = result['diagnostics']['festival_source_check']
    assert audit['calendar_dates_checked']==1
    assert audit['source_blank_cells']==1
    assert audit['source_nonblank_labels']==0


def test_broken_festival_query_is_not_reported_as_no_results(service,monkeypatch):
    monkeypatch.setattr(service.repo,'search_festivals',lambda *a,**k:[])
    with pytest.raises(SourceReconciliationError,match='query results'):
        service.answer('When is Diwali in 2026?')


def test_filter_failure_returns_unavailable_and_keeps_preferred_language(service,monkeypatch):
    app = create_app(service.repo.engine,clock=lambda:TODAY)
    with TestClient(app) as client:
        client.post('/api/chat',json={'message':'Tamil la sollu'})
        monkeypatch.setattr(Repository,'search_festivals',lambda *a,**k:[])
        response = client.post('/api/chat',json={'message':'When is Diwali in 2026?'})
        assert response.status_code==503
        assert response.json()['response_language']=='ta'
        assert response.json()['diagnostics']['code']=='FESTIVAL_FILTER_MISMATCH'


def test_cookie_isolation_and_real_followup_api(service):
    app = create_app(service.repo.engine,clock=lambda:TODAY)
    with TestClient(app) as a:
        first = a.post('/api/chat',json={'message':'rasi palan enna'}).json()
        assert first['conversation']['pending']['intent']=='rasi_palan'
        # Separate cookie jars on the already-started application.
        b = TestClient(app)
        b.post('/api/chat',json={'message':'horoscope'})
        b.post('/api/chat',json={'message':'meenam'})
        a.post('/api/chat',json={'message':'kadagam'})
        final_a = a.post('/api/chat',json={'message':'today'}).json()
        final_b = b.post('/api/chat',json={'message':'today'}).json()
        assert final_a['intent']==final_b['intent']=='rasi_palan'
        assert final_a['data']['records'][0]['rasi_id']==4
        assert final_b['data']['records'][0]['rasi_id']==12
        assert final_a['response_language']=='tanglish'
        assert final_b['response_language']=='en'
        assert 'HttpOnly' in a.post('/api/chat',json={'message':'help'}).headers['set-cookie']
        b.close()


def test_session_expiry_capacity_and_unknown_token():
    now = [0.0]
    store = SessionStore(ttl_seconds=10,max_sessions=1,clock=lambda:now[0])
    with store.session('chosen-by-client') as (token,state):
        assert token!='chosen-by-client'
        state.preferred_language='ta'
    with pytest.raises(SessionCapacityError):
        with store.session(None):
            pass
    with store.session(token) as (_,state):
        assert state.preferred_language=='ta'
    now[0] = 11.0
    with store.session(token) as (replacement,state):
        assert replacement!=token
        assert state.preferred_language is None
