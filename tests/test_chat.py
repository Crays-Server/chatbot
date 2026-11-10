from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from calendar_chat.api import create_app
from calendar_chat.language import contains, language_for, normalize, parse_dates
from calendar_chat import language as language_module
from calendar_chat.repository import Repository
from calendar_chat.service import ChatService
from calendar_chat.translation import Terminology
from calendar_db.importer import import_workbook
from calendar_db.schema_v1 import TABLES
from calendar_db.settings import make_engine

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026,10,23)


@pytest.fixture(scope='module')
def service():
    # A read-only SQLite connection prevents chat tests from modifying the delivered database.
    engine = make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    source = ROOT/'CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx'
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    database_before = hashlib.sha256((ROOT/'calendar.local.db').read_bytes()).hexdigest()
    yield ChatService(Repository(engine),clock=lambda:TODAY)
    engine.dispose()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    assert hashlib.sha256((ROOT/'calendar.local.db').read_bytes()).hexdigest() == database_before


QUESTIONS = [
    ('thithi','இன்று என்ன திதி?','Inniku enna thithi?',"What is today's tithi?"),
    ('nakshatra','இன்று என்ன நட்சத்திரம்?','Innikki enna natchathiram?','Which nakshatra is today?'),
    ('festival','நாளைக்கு என்ன திருவிழா?','Naalaiku enna festival?','What festival is tomorrow?'),
    ('nalla_neram','இன்று நல்ல நேரம் என்ன?','Inniku nalla neram enna?',"What is today's auspicious time?"),
    ('fasting','இந்த மாதம் என்ன விரதம்?','Indha maasam enna viratham?','What fasting days are in this month?'),
    ('calendar_by_date','இன்று நாட்காட்டி','Inniku calendar sollu',"Today calendar"),
    ('panchangam','இன்று பஞ்சாங்கம் சொல்லு','Inniku panchangam sollu',"Today's panchangam"),
    ('chandrashtamam','இன்று சந்திராஷ்டமம்','Inniku chandrashtamam enna',"Today's chandrashtamam"),
    ('rasi_palan','இன்று மேஷம் ராசி பலன்','Inniku mesham rasi palan enna',"Today's Mesham horoscope"),
    ('yogam','இன்று யோகம்','Inniku yogam enna',"Today's yogam"),
    ('muhurtham','இன்று முகூர்த்தம்','Inniku muhurtham enna',"Today's muhurtham"),
    ('vasthu','இன்று வாஸ்து','Inniku vasthu enna',"Today's vasthu"),
    ('kari','இன்று கரிநாள்','Inniku kari enna',"Today's kari"),
    ('important_days','இன்று முக்கிய நாட்கள்','Inniku mukkiya naal enna',"Today's important days"),
    ('greeting','வணக்கம்','Vanakkam','Hello'),
    ('help','உதவி','Udhavi sollu','Help'),
]


@pytest.mark.parametrize('intent,ta,tanglish,en',QUESTIONS)
def test_same_records_all_intents(service,intent,ta,tanglish,en):
    responses = [service.answer(q) for q in (ta,tanglish,en)]
    assert {r['intent'] for r in responses} == {intent}
    assert [r['response_language'] for r in responses] == ['ta','tanglish','en']
    assert responses[0]['data'] == responses[1]['data'] == responses[2]['data']
    assert all(r['answer'] for r in responses)
    assert not any(r['status']=='clarification' for r in responses)
    if intent not in ('fasting','greeting','help'):
        data = responses[0]['data']
        if intent not in ('festival','important_days'):
            assert data['day']['date'] == TODAY
        else:
            assert data['start'] == ('2026-10-24' if intent=='festival' else '2026-10-23')


@pytest.mark.parametrize('word',['inniku','innikku','iniku','innikki','Innikki','innaiku'])
def test_tanglish_variants(service,word):
    response = service.answer(f'  {word}!!! enna THITHI??  ')
    assert response['intent']=='thithi'
    assert response['response_language']=='tanglish'
    assert response['data']['day']['date']==TODAY


@pytest.mark.parametrize('message,lang',[
    ('Inniku என்ன திதி?','ta'),('Tomorrow enna festival?','en'),
    ('இன்று என்ன திதி? Answer in English','en'),
    ('What is today thithi? Tamil la sollu','ta'),
    ('இன்று நட்சத்திரம் Tanglish la sollu','tanglish'),
    ('Inniku thithi enna English la sollu','en'),
])
def test_mixed_and_explicit_languages(service,message,lang):
    result = service.answer(message)
    assert result['response_language']==lang
    assert result['status'] in ('ok','no_results')


def test_language_parameter_precedence(service):
    assert service.answer('Inniku thithi enna Tamil la sollu','en')['response_language']=='en'
    assert service.answer('today enna thithi')['status']=='clarification'
    assert service.answer('today enna thithi','ta')['data']['day']['date']==TODAY
    assert service.answer('today thithi Tamil la sollu Answer in English')['status']=='clarification'


def test_relative_clock_uses_kolkata_at_utc_midnight_boundary(monkeypatch):
    class Clock:
        @staticmethod
        def now(tz):
            return datetime(2026,10,23,20,0,tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(language_module,'datetime',Clock)
    assert language_module.local_today()==date(2026,10,24)


@pytest.mark.parametrize('rasi_id,original,tamil',[
    (1,'Mesham','மேஷம்'),(2,'Rishabam','ரிஷபம்'),(3,'Mithunam','மிதுனம்'),(4,'Kadagam','கடகம்'),
    (5,'Simmam','சிம்மம்'),(6,'Kanni','கன்னி'),(7,'Thulam','துலாம்'),(8,'Viruchigam','விருச்சிகம்'),
    (9,'Dhanusu','தனுசு'),(10,'Makaram','மகரம்'),(11,'Kumbam','கும்பம்'),(12,'Meenam','மீனம்'),
])
def test_all_rasi_names_retrieve_same_prediction(service,rasi_id,original,tamil):
    ta = service.answer(f'2025-01-01 {tamil} ராசி பலன்','ta')
    en = service.answer(f'2025-01-01 {original} horoscope','en')
    tanglish = service.answer(f'2025-01-01 {original} rasi palan sollu','tanglish')
    assert ta['data']==en['data']==tanglish['data']
    assert ta['data']['records'][0]['rasi_id']==rasi_id


def test_approved_normalized_corrections_reach_api(service):
    with service.repo.engine.connect() as c:
        dates = c.scalars(sa.select(TABLES['calendar_days'].c.date).where(TABLES['calendar_days'].c.source_row.in_([980,1035])).order_by(TABLES['calendar_days'].c.source_row)).all()
    assert '04:45 - 05:45' in service.answer(f'{dates[0]} nalla neram','ta')['answer']
    assert '01:30 - 02 : 30' in service.answer(f'{dates[1]} nalla neram','ta')['answer']


def test_normalization_does_not_corrupt_substrings_or_original(service):
    query = '  INNIKU   என்ன திதி?! '
    result = service.answer(query)
    assert result['original_query']==query
    assert contains(normalize('என்ன திதி?'),'திதி')
    assert not contains(normalize('hiatus'),'hi')
    assert not contains(normalize('fastener'),'fast')
    assert normalize('திதி')=='திதி'
    assert normalize('ெக') != normalize('கெ')  # combining marks are preserved, not stripped


@pytest.mark.parametrize('message,expected',[
    ('2025-01-01 thithi',date(2025,1,1)),
    ('31/12/2027 thithi',date(2027,12,31)),
    ('tomorrow thithi',date(2026,10,24)),
    ('நேற்று திதி',date(2026,10,22)),
])
def test_dates(service,message,expected):
    assert service.answer(message,'en')['data']['day']['date']==expected


@pytest.mark.parametrize('message,kind',[
    ('2026-02-30 thithi','invalid_date'), ('03/04/2026 thithi','ambiguous_date'),
    ('today tomorrow thithi','ambiguous_date'), ('thithi','clarify_date'),
    ('2026-01 thithi','invalid_date'),
])
def test_date_clarifications(service,message,kind):
    response = service.answer(message,'en')
    assert response['status']=='clarification'
    assert response['answer']==service.terms.label(kind,'en')


def test_outside_coverage_and_multiple_intents(service):
    assert service.answer('2030-01-01 thithi')['status']=='out_of_range'
    assert service.answer('today thithi and nakshatra')['status']=='clarification'
    assert service.answer('today rasi palan')['status']=='clarification'
    assert service.answer('today mesham meenam rasi palan')['status']=='clarification'
    assert service.answer('quantum unicorn')['status']=='clarification'
    assert service.answer('today quantum unicorn')['status']=='clarification'
    assert service.answer('unknownfestival festival 2025-01-01')['status']=='clarification'


@pytest.mark.parametrize('intent,query',[
    ('fasting','இன்று விரதம்'),('rahu_kalam','Inniku rahu kalam enna'),
    ('yamagandam','today yamagandam'),('kuligai','இன்று குளிகை'),
    ('karana','today karana'),('paksha','today paksha'),
])
def test_unavailable_data(service,intent,query):
    response = service.answer(query)
    assert response['intent']==intent
    assert response['status']=='unavailable'
    assert response['data']=={}


def test_missing_event_and_null_timing_handling(service,monkeypatch):
    original = service.repo.rows
    monkeypatch.setattr(service.repo,'rows',lambda *args,**kwargs:[])
    assert service.answer('today thithi')['status']=='no_results'
    monkeypatch.setattr(service.repo,'rows',original)
    # Actual imported placeholder at Z3 (2025-01-02 evening).
    response = service.answer('2025-01-02 nalla neram','en')
    assert 'No timing available' in response['answer']
    assert all(r['timing_value'] is None for r in response['data']['records'] if r['status']=='NO_TIMING')
    response = service.answer('2025-01-01 muhurtham','en')
    assert 'does not confirm absence' in response['answer']


def test_translation_and_untranslated_text(service):
    result = service.answer('2025-01-01 திதி')
    assert 'பிரதமை' in result['answer']
    assert result['data']['records'][0]['value']=='PRATHAMA'
    result = service.answer('2025-01-01 மேஷம் ராசி பலன்')
    assert 'மேஷம்' in result['answer']
    assert 'Bakthi' in result['answer']
    assert {'category':'rasi_palan','original':'Bakthi'} in result['diagnostics']['untranslated_values']
    term = service.terms.value('festival','UNFAMILIAR FESTIVAL','ta')
    assert term['text']=='UNFAMILIAR FESTIVAL'
    assert term['translation_status']=='UNTRANSLATED'
    assert service.terms.value('rasi_palan','Bakthi','en')['translation_status']=='UNTRANSLATED'
    assert service.terms.value('nakshatra','Shravana','ta')['text']=='திருவோணம்'
    assert service.terms.value('thithi','Pournami','ta')['text']=='பௌர்ணமி'
    assert service.terms.value('thithi','Shukla Saptami','ta')['translation_status']=='UNTRANSLATED'


def test_verified_description_extension(tmp_path,service):
    data = json.loads(json.dumps(service.terms.data,ensure_ascii=False))
    data['description_translations'] = [
        {'category':'rasi_palan','original':'APPROVED_FIXTURE','language':'ta','text':'சரிபார்க்கப்பட்ட உரை','status':'verified','source_reference':'test editorial approval'},
        {'category':'rasi_palan','original':'DRAFT_FIXTURE','language':'ta','text':'வரைவு','status':'draft','source_reference':'test draft'},
    ]
    path = tmp_path/'terms.json'
    path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    terms = Terminology(path)
    assert terms.value('rasi_palan','APPROVED_FIXTURE','ta')['text']=='சரிபார்க்கப்பட்ட உரை'
    assert terms.value('rasi_palan','DRAFT_FIXTURE','ta')['translation_status']=='UNTRANSLATED'


def test_dictionary_covers_actual_core_values(service):
    with service.repo.engine.connect() as c:
        p = TABLES['panchangam_events']
        for category,kind in [('thithi','TITHI'),('nakshatra','NAKSHATRA'),('yogam','YOGAM')]:
            for value in c.scalars(sa.select(p.c.value).where(p.c.kind==kind).distinct()):
                assert service.terms.value(category,value,'ta')['translated'],(category,value)
        for value in c.scalars(sa.select(TABLES['calendar_days'].c.tamil_month).distinct()):
            assert service.terms.value('tamil_month',value,'ta')['translated']
    assert len(service.terms.data['values']['rasi']['ta'])==12


def test_named_and_month_festival_queries(service):
    responses = [service.answer(q) for q in ('பொங்கல் எப்போது?','Pongal eppo?','When is Pongal?')]
    assert all(r['intent']=='festival' for r in responses)
    assert responses[0]['data']==responses[1]['data']==responses[2]['data']
    assert all(r['label']=='PONGAL' for r in responses[0]['data']['records'])
    response = service.answer('Next Pradosham eppo?')
    assert response['data']['records']
    assert all(r['date']>=TODAY for r in response['data']['records'])
    assert len({r['date'] for r in response['data']['records']})==1
    response = service.answer('இந்த மாதம் திருவிழா')
    assert response['data']['start']=='2026-10-01'
    assert response['data']['end']=='2026-10-31'
    assert len(response['data']['records'])<=50


@pytest.fixture
def client(service):
    with TestClient(create_app(service.repo.engine,clock=lambda:TODAY)) as c:
        yield c


def test_api_utf8_ui_and_equivalent_data(client):
    results = [client.post('/api/chat',json={'message':q}) for q in QUESTIONS[0][1:]]
    assert all(r.status_code==200 for r in results)
    assert 'charset=utf-8' in results[0].headers['content-type']
    assert 'திதி'.encode('utf-8') in results[0].content
    assert results[0].json()['data']==results[1].json()['data']==results[2].json()['data']
    home = client.get('/')
    assert home.status_code==200
    assert 'charset=utf-8' in home.headers['content-type']
    assert 'தமிழ்' in home.text
    assert 'value="tanglish"' in home.text
    assert client.get('/static/styles.css').status_code==200
    script = client.get('/static/chat.js').text
    assert 'textContent' in script
    assert 'innerHTML' not in script


@pytest.mark.parametrize('payload',[
    {'message':''},{'message':' '*4},{'message':'x'*1001},
    {'message':'hello','language':'xx'},{'message':42},
    {'message':'hello','date':'2025-01-01'},
])
def test_api_validation(client,payload):
    assert client.post('/api/chat',json=payload).status_code==422


def test_database_error_does_not_leak_sql(client,service,monkeypatch):
    def fail(*args,**kwargs):
        raise OperationalError('sensitive SQL',{},Exception('private'))
    monkeypatch.setattr(service.repo.__class__,'day',fail)
    response = client.post('/api/chat',json={'message':'இன்று திதி'})
    assert response.status_code==503
    assert 'private' not in response.text
    assert 'sensitive SQL' not in response.text
    assert response.json()['response_language']=='ta'


def test_sql_injection_is_not_executed(service):
    response = service.answer("2025-01-01 festival '; DROP TABLE calendar_days; --",'en')
    assert response['status'] in ('ok','no_results','clarification')
    assert service.repo.day(date(2025,1,1)) is not None
