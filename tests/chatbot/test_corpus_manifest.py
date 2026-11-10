import json
from collections import Counter
from pathlib import Path


def test_exact_reproducible_manifest():
    corpus=json.loads((Path(__file__).parent/'cases/corpus-v2.json').read_text(encoding='utf-8'))
    cases=corpus['cases']
    assert [c['id'] for c in cases]==[f'OMTC-{n:04d}' for n in range(1,1001)]
    assert Counter(c['category'] for c in cases)==corpus['allocation']
    specs=[json.dumps({k:v for k,v in c.items() if k not in ('id','category','focus','related_group','result')},sort_keys=True,ensure_ascii=False) for c in cases]
    assert len(set(specs))==1000
    for c in cases:
        assert all(k in c for k in ('expected','language_expectation','test_method','result','focus','steps'))
        assert c['steps'] or c['test_method']!='http'
