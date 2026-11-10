"""Convert untrusted entity proposals into allowlisted repository-backed plans."""
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..language import ALIASES, DateResult, contains, matches, normalize, parse_dates
from ..tithi_search import named_tithis


class ResolutionError(ValueError):
    pass


@dataclass
class ResolvedRequest:
    intent: str
    dates: DateResult
    festival: tuple[str,bool,str] | None = None
    rasi: str | None = None
    action: str | None = None
    date_source: str = 'none'
    source_ids: list[int] = field(default_factory=list)
    tithi: str | None = None
    occurrence_dates: list[date] = field(default_factory=list)
    no_occurrence: bool = False


class ContextResolver:
    def __init__(self,calendar):
        self.calendar=calendar

    def festival_entity(self,value):
        if value is None:
            return None
        found=self.calendar.names.get(normalize(value))
        if found is None:
            raise ResolutionError('Unknown festival entity')
        return found

    def resolve(self,value,message,state=None):
        text=normalize(message)
        dates=parse_dates(text,self.calendar.clock())
        if dates.error not in (None,'clarify_date'):
            raise ResolutionError('Invalid explicit date')
        previous=state.last_answer if state else None
        pending=state.pending if state else None
        festival=self.festival_entity(value.entities.festival)
        if festival and not any(contains(text,key) for key,item in self.calendar.names.items() if item==festival):
            verified_context=(previous and previous.festival==festival) or (pending and pending.festival==festival)
            if not (value.is_follow_up and verified_context):
                raise ResolutionError('Festival not present in request/context')
        # Multiple current entities cannot be collapsed into an arbitrary winner.
        mentioned={item for key,item in self.calendar.names.items() if contains(text,key)}
        if len(mentioned)>1:
            raise ResolutionError('Ambiguous festival entities')
        if mentioned:
            current=next(iter(mentioned))
            if festival and festival!=current:
                raise ResolutionError('Conflicting festival entity')
            festival=current
        rasis=matches(text,ALIASES['rasi'])
        if len(rasis)>1:
            raise ResolutionError('Ambiguous Rasi')
        rasi=next(iter(rasis)) if rasis else None
        if value.entities.rasi:
            proposed=matches(normalize(value.entities.rasi),ALIASES['rasi'])
            if len(proposed)!=1 or (rasi and proposed!={rasi}):
                raise ResolutionError('Unknown or conflicting Rasi')
            if rasi is None:
                # A model is never a personal-profile authority.
                last_query=state.last_query if state else None
                verified_pending=pending and pending.rasi in proposed
                verified_followup=(value.is_follow_up and last_query and last_query.intent==value.intent
                                   and last_query.rasi in proposed)
                if not (verified_pending or verified_followup):
                    raise ResolutionError('Unverified personal Rasi')
                rasi=next(iter(proposed))
        if rasi is None and pending and pending.intent==value.intent:
            rasi=pending.rasi
        plan=ResolvedRequest(value.intent,dates,festival,rasi)
        if value.entities.tithi:
            targets=named_tithis(self.calendar,text)
            if value.intent!='thithi' or len(targets)!=1 or named_tithis(self.calendar,value.entities.tithi)!=targets:
                raise ResolutionError('Unverified or conflicting Tithi')
            target=next(iter(targets))
            start=dates.start or max(self.calendar.clock(),self.calendar.repo.start)
            end=dates.end if dates.start else self.calendar.repo.end
            if start<self.calendar.repo.start or end>self.calendar.repo.end or start>end:
                raise ResolutionError('Tithi search outside source coverage')
            rows=self.calendar.repo.next_tithi(target,start,end)
            plan.tithi=target
            plan.occurrence_dates=sorted({row['date'] for row in rows})
            plan.source_ids=[row['source_cell_id'] for row in rows]
            plan.dates=DateResult(rows[0]['date'],rows[0]['date']) if rows else DateResult(start,end)
            plan.date_source='tithi_repository'
            plan.no_occurrence=not rows
            return plan
        if value.entities.nakshatra:
            raise ResolutionError('Named Nakshatra filtering requires a verified search service')
        if value.intent in ('weekday','days_remaining','festival_information'):
            plan.action={'weekday':'weekday','days_remaining':'remaining','festival_information':'details'}[value.intent]
            plan.intent='calendar_by_date'
        if value.intent=='astronomical_event_search':
            raise ResolutionError('No verified astronomical search service')
        if dates.start:
            plan.date_source='explicit'
            # A year is a search constraint for a festival, not January 1.
            if dates.mode!='year' or not festival:
                if festival and value.intent not in ('festival','important_days'):
                    # Explicit dates win without relabelling an unrelated date
                    # as the named festival's occurrence.
                    kind='IMPORTANT_DAY' if festival[2]=='important_days' else 'FESTIVAL_SPECIAL_DAY'
                    rows=self.calendar.repo.search_festivals(dates.start,dates.end,kind,festival[0],festival[1])
                    if not rows:
                        plan.festival=None
                return plan
        ref=value.date_reference
        # Models often repeat the entity from context. An echoed entity must
        # not turn a historical answer or pending date into a fresh search.
        if not mentioned and ref.kind=='previous_answer' and previous and value.is_follow_up:
            if festival is None or festival==previous.festival:
                plan.dates=DateResult(previous.date,previous.date)
                plan.festival=previous.festival
                plan.source_ids=list(previous.source_ids)
                plan.date_source='last_answer'
                return plan
        if not mentioned and pending and pending.intent==value.intent and pending.dates.start and ref.kind in ('none','previous_answer'):
            if festival is None or festival==pending.festival:
                plan.dates=pending.dates
                plan.festival=pending.festival
                plan.date_source='pending'
                return plan
        if ref.kind=='next_year':
            base=previous.date.year if previous else self.calendar.clock().year
            year=base+1
            if not festival and previous:
                festival=plan.festival=previous.festival
            if festival is None:
                raise ResolutionError('A next-year festival reference requires an entity')
            dates=DateResult(date(year,1,1),date(year,12,31),'year')
        elif ref.year is not None and dates.start is None:
            # A model cannot introduce a year absent from the request.
            if str(ref.year) not in text:
                raise ResolutionError('Unverified year')
            dates=DateResult(date(ref.year,1,1),date(ref.year,12,31),'year')
        if festival:
            if dates.start and dates.mode=='year':
                start,end=dates.start,dates.end
                upcoming=False
            else:
                start,end=max(self.calendar.clock(),self.calendar.repo.start),self.calendar.repo.end
                upcoming=True
            if start<self.calendar.repo.start or end>self.calendar.repo.end or start>end:
                raise ResolutionError('Festival search outside source coverage')
            kind='IMPORTANT_DAY' if festival[2]=='important_days' else 'FESTIVAL_SPECIAL_DAY'
            rows=self.calendar.repo.search_festivals(start,end,kind,festival[0],festival[1])
            self.calendar.repo.verify_festival_results(start,end,kind,festival[0],festival[1],rows)
            if upcoming and rows:
                first=rows[0]['date']
                rows=[row for row in rows if row['date']==first]
            unique={row['date'] for row in rows}
            if len(unique)!=1:
                raise ResolutionError('Festival occurrence missing or ambiguous')
            target=next(iter(unique))
            plan.dates=DateResult(target,target)
            plan.date_source='festival_repository'
            plan.source_ids=[row['source_cell_id'] for row in rows]
            return plan
        if dates.start:
            plan.dates=dates
            return plan
        if ref.kind=='previous_answer':
            if not value.is_follow_up or previous is None:
                raise ResolutionError('No previous answer date')
            plan.dates=DateResult(previous.date,previous.date)
            plan.festival=previous.festival
            plan.date_source='last_answer'
        elif pending and pending.intent==value.intent and pending.dates.start:
            plan.dates=pending.dates
            plan.festival=pending.festival
            plan.date_source='pending'
        elif ref.kind in ('today','tomorrow','yesterday'):
            # Linguistic extraction does not authorize invented relative dates.
            if ref.kind not in matches(text,ALIASES['dates']):
                raise ResolutionError('Relative date not present in request')
            target=self.calendar.clock()+timedelta(days={'today':0,'tomorrow':1,'yesterday':-1}[ref.kind])
            plan.dates=DateResult(target,target)
            plan.date_source='relative'
        elif value.intent=='rasi_palan':
            # Explicit semantic Rasi requests default to today, never another
            # user's Rasi or an unrelated prior answer's date.
            target=self.calendar.clock()
            plan.dates=DateResult(target,target)
            plan.date_source='current_date'
        return plan
