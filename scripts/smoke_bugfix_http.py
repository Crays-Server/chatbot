"""Live cookie-scoped checks of the actual running local chat server."""
import json
import sys
from datetime import timedelta
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from calendar_chat.language import local_today


def main():
    def client():
        return build_opener(HTTPCookieProcessor(CookieJar()))

    def ask(opener,message,language='auto'):
        request = Request('http://127.0.0.1:8000/api/chat',method='POST',
            data=json.dumps({'message':message,'language':language},ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type':'application/json; charset=utf-8'})
        with opener.open(request,timeout=15) as response:
            assert response.status==200
            return json.loads(response.read().decode('utf-8'))

    original = ask(client(),'kadaagama rasi palan enna iniku')
    assert original['status']=='ok' and original['data']['records'][0]['rasi_id']==4
    pending_client = client()
    sequence = [ask(pending_client,q) for q in ('rasi palan enna','kadagam','today')]
    assert sequence[-1]['intent']=='rasi_palan'
    assert sequence[-1]['data']['records'][0]['rasi_id']==4
    assert {r['response_language'] for r in sequence}=={'tanglish'}
    en = client()
    diwali = ask(en,'When is Diwali in 2026?')
    assert [r['date'] for r in diwali['data']['records']]==['2026-11-08']
    assert diwali['data']['records'][0]['label']=='DIWALI'
    tithi = ask(en,'2026-10-23 thithi','en')
    tithi_context = tithi['data']['timing_context']
    first = tithi['data']['records'][0]
    assert tithi_context[str(first['id'])]['end_time']['iso']=='2026-10-23T12:40:00'
    assert tithi_context[str(first['id'])]['following_event']['value']=='TRAYODASI'
    nakshatra = ask(en,'2026-10-23 நட்சத்திரம்','ta')
    assert '08:08 PM வரை' in nakshatra['answer']
    assert 'பின்னர்: உத்திரட்டாதி' in nakshatra['answer']
    tomorrow = ask(en,'What festival is tomorrow?','en')
    assert tomorrow['data']['start']==str(local_today()+timedelta(days=1))
    assert tomorrow['diagnostics']['festival_source_check']['status']=='SOURCE_RECONCILED'
    empty = ask(en,'2026-10-24 festival','en')
    assert empty['status']=='no_results'
    assert empty['diagnostics']['festival_source_check']['source_blank_cells']==1
    report = {'original':original,'followup_sequence':sequence,'diwali_2026':diwali,
        'tithi':tithi,'nakshatra':nakshatra,'tomorrow':tomorrow,'source_verified_empty_date':empty}
    path = Path(__file__).resolve().parents[1]/'reports'/'bugfixes'/'live-http.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Live HTTP regressions passed: Kadagam, cookie follow-ups, Diwali, confirmed transitions, exact-date absence.')


if __name__ == '__main__':
    main()
