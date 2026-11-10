"""Bounded parameterized reads from the existing imported database."""
from __future__ import annotations

from datetime import date

import sqlalchemy as sa
from calendar_db.schema_v1 import TABLES as T


class SourceReconciliationError(RuntimeError):
    """A source/query mismatch must not be presented as an empty result."""
    def __init__(self,message,code='SOURCE_RECONCILIATION_FAILED'):
        super().__init__(message)
        self.code = code


class Repository:
    def __init__(self, engine: sa.Engine):
        self.engine = engine
        with engine.connect() as c:
            batches = c.execute(sa.select(T['import_batches']).where(T['import_batches'].c.status=='COMPLETED')).mappings().all()
            if len(batches) != 1:
                raise RuntimeError('Exactly one reconciled completed import is required before serving chat')
            self.batch_id = batches[0]['id']
            self.intents = {r['intent_id']:dict(r) for r in c.execute(sa.select(T['chatbot_intents']).where(T['chatbot_intents'].c.batch_id==self.batch_id)).mappings()}
            self.aliases = [dict(r) for r in c.execute(sa.select(T['query_aliases']).where(T['query_aliases'].c.batch_id==self.batch_id)).mappings()]
            self.routing = {r['intent_id']:dict(r) for r in c.execute(sa.select(T['intent_column_mappings']).where(T['intent_column_mappings'].c.batch_id==self.batch_id)).mappings()}
            self.source_columns = dict(c.execute(sa.select(T['column_mappings'].c.source_header,T['column_mappings'].c.source_column).where(T['column_mappings'].c.batch_id==self.batch_id)).all())
            headers = set(self.source_columns)
            for item in self.intents.values():
                if any(h.strip() not in headers for h in (item['required_fields'] or '').split(';') if h.strip()):
                    raise RuntimeError('Intent configuration references unsupported source columns')
            self.start,self.end = c.execute(sa.select(sa.func.min(T['calendar_days'].c.date),sa.func.max(T['calendar_days'].c.date))).one()
            if self.start is None:
                raise RuntimeError('Calendar database is empty')
            self.festival_labels = c.scalars(sa.select(T['festivals'].c.label).distinct()).all()
            self.festival_names = [dict(r) for r in c.execute(sa.select(T['festivals'].c.label,T['festivals'].c.kind).distinct()).mappings()]

    def day(self, requested: date) -> dict | None:
        with self.engine.connect() as c:
            record = c.execute(sa.select(T['calendar_days']).where(T['calendar_days'].c.date==requested)).mappings().first()
            return dict(record) if record else None

    def rows(self, name: str, day_id: int, **filters) -> list[dict]:
        table = T[name]
        query = sa.select(table).where(table.c.day_id==day_id)
        for key,value in filters.items():
            query = query.where(table.c[key]==value)
        query = query.order_by(table.c.id).limit(50)
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(query).mappings()]

    def search_festivals(self, start: date, end: date, kind: str, term: str | None = None, exact: bool = False) -> list[dict]:
        f,d = T['festivals'],T['calendar_days']
        query = sa.select(f,d.c.date).join(d,f.c.day_id==d.c.id).where(d.c.date.between(start,end),f.c.kind==kind)
        if term:
            query = query.where(f.c.search_key==term.casefold()) if exact else query.where(f.c.search_key.contains(term.casefold(),autoescape=True))
        with self.engine.connect() as c:
            return [dict(r) for r in c.execute(query.order_by(d.c.date,f.c.id).limit(51)).mappings()]

    def next_tithi(self,value: str,start: date,end: date) -> list[dict]:
        """Nearest contiguous source-recorded dates; never calculate moon phases."""
        from collections import Counter
        from datetime import timedelta
        p,d,r=T['panchangam_events'],T['calendar_days'],T['source_cells']
        headers=('THITHI -1','THITHI - 2','THITHI - 3')
        if any(header not in self.source_columns for header in headers):
            raise SourceReconciliationError('Tithi source mapping missing')
        coordinates=[sa.literal(self.source_columns[h])+sa.cast(d.c.source_row,sa.String) for h in headers]
        with self.engine.connect() as c:
            source=list(c.execute(sa.select(d.c.id,d.c.date,r.c.id.label('cell_id'),r.c.raw_value).outerjoin(r,
                sa.and_(r.c.batch_id==d.c.batch_id,r.c.worksheet=='FINAL DATA',r.c.coordinate.in_(coordinates),r.c.header.in_(headers))).where(
                    d.c.batch_id==self.batch_id,d.c.date.between(start,end))).mappings())
            rows=[dict(row) for row in c.execute(sa.select(p,d.c.date).join(d,p.c.day_id==d.c.id).where(
                d.c.batch_id==self.batch_id,d.c.date.between(start,end),p.c.kind=='TITHI',p.c.value==value).order_by(d.c.date,p.c.sequence)).mappings()]
        if len(source)!=3*((end-start).days+1) or any(row['cell_id'] is None for row in source):
            raise SourceReconciliationError('Tithi source dates missing')
        expected=Counter((row['id'],row['cell_id'],row['raw_value'].strip()) for row in source
                         if isinstance(row['raw_value'],str) and row['raw_value'].strip()==value)
        actual=Counter((row['day_id'],row['source_cell_id'],row['value']) for row in rows)
        if expected!=actual:
            raise SourceReconciliationError('Tithi results do not match source cells')
        if not rows:
            return []
        last=rows[0]['date']
        selected=[]
        for row in rows:
            if row['date']>last+timedelta(days=1):
                break
            selected.append(row)
            last=row['date']
        return selected

    def verify_festival_results(self, start: date, end: date, kind: str, term: str | None, exact: bool, rows: list[dict]) -> dict:
        """Reconcile the requested source window before asserting absence or occurrences."""
        from collections import Counter
        d,f,r = T['calendar_days'],T['festivals'],T['source_cells']
        header = 'IMP DAYS' if kind=='IMPORTANT_DAY' else 'FESTIVAL / SPECIAL DAY'
        if header not in self.source_columns:
            raise SourceReconciliationError('Festival source mapping is missing','SOURCE_MAPPING_MISSING')
        coordinate = sa.literal(self.source_columns[header])+sa.cast(d.c.source_row,sa.String)
        query = sa.select(d.c.id,d.c.date,r.c.id.label('cell_id'),r.c.raw_value).outerjoin(r,
            sa.and_(r.c.batch_id==d.c.batch_id,r.c.worksheet=='FINAL DATA',r.c.coordinate==coordinate,r.c.header==header)).where(
                d.c.batch_id==self.batch_id,d.c.date.between(start,end)).order_by(d.c.date)
        with self.engine.connect() as c:
            source = list(c.execute(query).mappings())
            imported = list(c.execute(sa.select(f).join(d,f.c.day_id==d.c.id).where(d.c.date.between(start,end),f.c.kind==kind)).mappings())
        if len(source)!=(end-start).days+1 or any(row['cell_id'] is None for row in source):
            raise SourceReconciliationError('Requested calendar/source dates are missing','SOURCE_DATES_MISSING')
        expected = []
        for row in source:
            value = row['raw_value']
            if value is not None and not isinstance(value,str):
                raise SourceReconciliationError('Festival source cell has unexpected type','SOURCE_TYPE_INVALID')
            if value and value.strip():
                expected.append({'day_id':row['id'],'source_cell_id':row['cell_id'],'label':value.strip(),'date':row['date']})
        signature = lambda row:(row['day_id'],row['source_cell_id'],row['label'])
        if Counter(map(signature,expected))!=Counter(map(signature,imported)):
            raise SourceReconciliationError('Festival import does not match original source window','FESTIVAL_IMPORT_MISMATCH')
        matching = [row for row in expected if not term or (row['label'].casefold()==term.casefold() if exact else term.casefold() in row['label'].casefold())]
        if Counter(map(signature,matching[:51]))!=Counter(map(signature,rows)):
            raise SourceReconciliationError('Festival query results do not match source filter','FESTIVAL_FILTER_MISMATCH')
        return {'status':'SOURCE_RECONCILED','start':str(start),'end':str(end),'calendar_dates_checked':len(source),
            'source_nonblank_labels':len(expected),'matching_labels':len(matching),'source_blank_cells':len(source)-len(expected),
            'source_header':header,'batch_id':self.batch_id}

    def following_events(self, day: dict) -> tuple[date, list[dict]]:
        from datetime import timedelta
        next_date = day['date']+timedelta(days=1)
        following = self.day(next_date)
        return next_date,self.rows('panchangam_events',following['id']) if following else []
