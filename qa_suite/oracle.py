"""Independent SQL snapshot oracle. Does not call the chatbot or its repository."""
import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT/'tests'/'chatbot'/'cases'
CORPUS = CASES/'corpus-v2.json'
TABLES = ['calendar_days','panchangam_events','festivals','rasi_palan','auspicious_timings','daily_observances','source_cells']


def freeze():
    CASES.mkdir(parents=True,exist_ok=True)
    existing=CASES/'source-fixtures.json'
    if existing.exists():
        data=json.loads(existing.read_text(encoding='utf-8'))
        identity={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in data['identity']}
        if identity!=data['identity']:
            raise ValueError('Source identity changed: archive/review the fixture explicitly before creating a new corpus version')
        return data
    with sqlite3.connect('file:'+str(ROOT/'calendar.local.db')+'?mode=ro',uri=True) as connection:
        connection.row_factory = sqlite3.Row
        data = {table:[dict(r) for r in connection.execute('SELECT * FROM '+table+' ORDER BY id')] for table in TABLES}
    data['identity'] = {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ['calendar.local.db','CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx']}
    data['terminology'] = json.loads((ROOT/'calendar_chat/resources/terminology.json').read_text(encoding='utf-8'))
    (CASES/'source-fixtures.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    return data


class Oracle:
    def __init__(self,data):
        self.data = data
        self.days = {row['date']:row for row in data['calendar_days']}
        self.dates = {row['id']:row['date'] for row in data['calendar_days']}
        self.children = {}
        for table in TABLES[1:-1]:
            indexed = {}
            for row in data[table]:
                indexed.setdefault(row['day_id'],[]).append(row)
            self.children[table] = indexed

    def daily(self,intent,day,rasi=1,filters=None):
        if day not in self.days:
            return {'status':'out_of_range','intent':intent}
        record = self.days[day]
        kinds = {'thithi':'TITHI','nakshatra':'NAKSHATRA','yogam':'YOGAM'}
        obs = {'muhurtham':'MUHURUTHUM','vasthu':'VASTHU','kari':'KARI','chandrashtamam':'CHANDRASTAMAM'}
        table = 'panchangam_events' if intent in kinds or intent=='panchangam' else 'auspicious_timings' if intent=='nalla_neram' else 'rasi_palan' if intent=='rasi_palan' else 'daily_observances' if intent in obs else None
        rows = [dict(r) for r in self.children[table].get(record['id'],[])] if table else []
        if intent in kinds:
            rows = [r for r in rows if r['kind']==kinds[intent]]
        if intent in obs:
            rows = [r for r in rows if r['kind']==obs[intent]]
        if intent=='rasi_palan':
            rows = [r for r in rows if r['rasi_id']==rasi]
        if filters:
            rows = [r for r in rows if all(r[k]==v for k,v in filters.items())]
        return {'status':'ok' if rows or intent in ('calendar_by_date','panchangam') else 'no_results','intent':intent,'day':record,'records':rows}

    def festival(self,start,end,name=None,upcoming=False,kind='FESTIVAL_SPECIAL_DAY'):
        rows = [{**r,'date':self.dates[r['day_id']]} for r in self.data['festivals'] if r['kind']==kind and start<=self.dates[r['day_id']]<=end and (name is None or r['label']==name)]
        rows.sort(key=lambda r:(r['date'],r['id']))
        if upcoming and rows:
            rows = [r for r in rows if r['date']==rows[0]['date']]
        return {'status':'ok' if rows else 'no_results','intent':'festival' if kind=='FESTIVAL_SPECIAL_DAY' else 'important_days','records':rows[:50]}
