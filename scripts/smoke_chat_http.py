"""Exercise the running localhost API and assets without changing database records."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.request import Request, urlopen


def main():
    base = 'http://127.0.0.1:8000'
    checks = {}
    for route,required in [('/', 'தமிழ்'),('/static/chat.js','textContent'),('/static/styles.css','Nirmala UI')]:
        with urlopen(base+route,timeout=10) as response:
            assert response.status==200
            assert required in response.read().decode('utf-8')
            checks[route] = response.status
    results = []
    for question in ['2025-01-01 என்ன திதி?','2025-01-01 enna thithi?','What is the tithi on 2025-01-01?']:
        request = Request(base+'/api/chat',data=json.dumps({'message':question,'language':'auto'},ensure_ascii=False).encode('utf-8'),headers={'Content-Type':'application/json; charset=utf-8'},method='POST')
        with urlopen(request,timeout=10) as response:
            assert response.status==200
            assert 'charset=utf-8' in response.headers['Content-Type']
            result = json.loads(response.read().decode('utf-8'))
            assert result['intent']=='thithi'
            assert result['status']=='ok'
            results.append(result)
    assert [r['response_language'] for r in results]==['ta','tanglish','en']
    assert results[0]['data']==results[1]['data']==results[2]['data']
    assert 'பிரதமை' in results[0]['answer']
    report = {'base_url':base,'asset_checks':checks,'api_examples':results,
        'browser_visual_check':'Not performed: browser automation inventory contained no available browsers.'}
    path = Path(__file__).resolve().parents[1]/'reports'/'multilingual'/'http-smoke.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Live HTTP checks passed: 3 assets and equivalent Tamil/Tanglish/English requests.')


if __name__ == '__main__':
    main()
