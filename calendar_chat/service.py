"""Deterministic query orchestration and reusable localized rendering."""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Callable

from .language import ALIASES, DateResult, contains, language_for, local_today, matches, normalize, parse_dates
from .conversation import ConversationState, PendingQuery, LastAnswer
from .followups import followup_action, weekday_answer, remaining_answer
from .event_time import timing_context
from .repository import Repository
from .translation import Terminology

LOG = logging.getLogger(__name__)
UNAVAILABLE = {'rahu_kalam','yamagandam','kuligai','karana','paksha'}
EVENT_KINDS = {'thithi':'TITHI','nakshatra':'NAKSHATRA','yogam':'YOGAM'}
OBS_KINDS = {'muhurtham':'MUHURUTHUM','vasthu':'VASTHU','kari':'KARI','chandrashtamam':'CHANDRASTAMAM'}


class ChatService:
    def __init__(self, repository: Repository, terminology: Terminology | None = None, clock: Callable[[],date] = local_today):
        self.repo = repository
        self.terms = terminology or Terminology()
        self.clock = clock
        allowed = set(repository.intents) | UNAVAILABLE | {'help'}
        self.aliases = {key:list(values) for key,values in ALIASES['intents'].items() if key in allowed}
        date_phrases = {normalize(p) for values in ALIASES['dates'].values() for p in values}
        for row in repository.aliases:
            if row['intent_id']=='calendar_by_date' and normalize(row['phrase']) in date_phrases:
                continue  # Imported relative-date aliases are slots, not standalone competing intents.
            self.aliases.setdefault(row['intent_id'],[]).append(row['phrase'])
        # Exact whole source festival names and verified display equivalents are search aliases.
        self.names = {}
        for item in repository.festival_names:
            label = item['label']
            intent = 'festival' if item['kind']=='FESTIVAL_SPECIAL_DAY' else 'important_days'
            self.names[normalize(label)] = (label,True,intent)
            translated = self.terms.value(intent,label,'ta')
            if translated['translated']:
                self.names[normalize(translated['text'])] = (label,True,intent)
        self.names.update({'pradosham':('PRADOSHAM',False,'festival'),'பிரதோஷம்':('PRADOSHAM',False,'festival')})
        for source,item in ALIASES.get('festival_names',{}).items():
            if source not in repository.festival_labels:
                raise ValueError(f'Festival alias references missing source label: {source}')
            for phrase in item['aliases']:
                self.names[normalize(phrase)] = (source,item['match']=='exact','festival')

    def residual(self,text: str,intent: str | None = None) -> str:
        remaining = re.sub(r'\d+[/-]\d+(?:[/-]\d+)?',' ',text)
        remaining = re.sub(r'(?<!\d)(?:19|20|21)\d{2}(?!\d)',' ',remaining)
        phrases = [p for values in ALIASES['dates'].values() for p in values]
        if intent:
            phrases += self.aliases.get(intent,[])
        phrases += ['what','which','when','is','are','the','on','s','show','me','list','please','for',
            'in','actually','what about',
            'enna','ennanga','eppo','sollu','sollunga','என்ன','எந்த','எப்போது','சொல்லு','சொல்லுங்கள்']
        for phrase in sorted(phrases,key=len,reverse=True):
            # Replace whole tokens only; Tamil combining marks remain part of the boundary.
            remaining = re.sub(rf'(?<![\w\u0B80-\u0BFF]){re.escape(normalize(phrase))}(?![\w\u0B80-\u0BFF])',' ',remaining)
        return ' '.join(remaining.split())

    def answer(self, message: str, requested_language: str = 'auto', state: ConversationState | None = None, resolved=None) -> dict:
        state = state if state is not None else ConversationState()
        language = language_for(message,requested_language)
        inherited_language = state.preferred_language and not language.explicit
        lang,text = state.preferred_language if inherited_language else language.response,language.normalized
        if inherited_language or not language.clarification:
            state.preferred_language = lang
        state.detected_language = language.detected
        rasis,dates,name = set(),DateResult(),None
        timing_filters = {}
        completed_dates = None
        answer_type = None
        result = dict(answer='',status='ok',intent=None,detected_language=language.detected,response_language=lang,
            original_query=message,normalized_query=text,data={},display=[],diagnostics={'untranslated_values':[], 'dictionary_version':self.terms.data['version']})
        label = lambda key,**slots:self.terms.label(key,lang,**slots)

        def finish(key=None,status=None,**slots):
            if status:
                result['status'] = status
            if key:
                result['answer'] = label(key,**slots)
            if result['status']=='clarification':
                if result['intent'] and key!='clarify_intent':
                    missing = []
                    if result['intent']=='rasi_palan' and len(rasis)!=1:
                        missing.append('rasi')
                    if key=='clarify_language':
                        missing.append('language')
                    if dates.start is None or key in ('invalid_date','ambiguous_date','clarify_date'):
                        missing.append('date')
                    input_language = state.pending.input_language if state.pending and state.pending.intent==result['intent'] else language.detected
                    state.pending = PendingQuery(result['intent'],next(iter(rasis)) if len(rasis)==1 else None,
                        dates if dates.error is None else DateResult(),name,missing,input_language,timing_filters)
            else:
                state.pending = None
                if result['status']=='ok' and completed_dates:
                    returned = ({result['data']['day']['date']} if 'day' in result['data'] else
                                {row['date'] for row in result['data'].get('records',[]) if 'date' in row})
                    sources = [row['source_cell_id'] for row in result['data'].get('records',[]) if row.get('source_cell_id')]
                    if not sources and state.last_answer and returned=={state.last_answer.date}:
                        sources = state.last_answer.source_ids
                    state.last_answer = LastAnswer(next(iter(returned)),answer_type or intent,name,sources[:50]) if len(returned)==1 else None
                else:
                    state.last_answer = None
                if result['intent'] in ('help','greeting','reset'):
                    state.last_query = None
                elif completed_dates and result['status'] in ('ok','no_results'):
                    state.last_query = PendingQuery(result['intent'],next(iter(rasis)) if len(rasis)==1 else None,
                        completed_dates,name,[],language.detected,dict(timing_filters))
            result['conversation'] = state.summary()
            # Queries remain intact in the response; opt-in DEBUG logging supports local diagnosis.
            LOG.debug('calendar_query intent=%s language=%s status=%s',result['intent'],lang,status)
            return result

        if text in ALIASES.get('reset_phrases',[]):
            state.pending = state.last_query = None
            state.last_answer = None
            state.preferred_language = None
            result['intent'] = 'reset'
            return finish('reset_done')
        found = matches(text,self.aliases)
        rasis = matches(text,ALIASES['rasi'])
        name_matches = [(phrase,match) for phrase,match in self.names.items() if contains(text,phrase)]
        # Prefer a full longer label over a contained shorter label.
        name_matches = [(p,v) for p,v in name_matches if not any(p != other and contains(other,p) for other,_ in name_matches)]
        unique_names = {v for _,v in name_matches}
        if len(unique_names)>1:
            return finish('clarify_intent','clarification')
        name = next(iter(unique_names)) if unique_names else None
        if rasis:
            found.add('rasi_palan')
        if name:
            found.add(name[2])
        dates = parse_dates(text,self.clock())
        is_next = 'next' in matches(text,ALIASES['dates'])
        if resolved is not None:
            found = {resolved.intent}
            dates,name = resolved.dates,resolved.festival
            rasis = {resolved.rasi} if resolved.rasi else set()
            is_next = False
        # Date words are slots, not competing calendar intents.
        if len(found)>1:
            found.discard('greeting')
            found.discard('calendar_by_date')
        if 'panchangam' in found and found.issubset({'panchangam','thithi','nakshatra','yogam'}):
            found = {'panchangam'}
        unsupported_range = any(contains(text,p) for p in ALIASES.get('unsupported_ranges',[]))
        action = resolved.action if resolved is not None else followup_action(text)
        if action and (name is None or resolved is not None) and not rasis and found.issubset({'calendar_by_date'}):
            intent = result['intent'] = 'calendar_by_date'
            answer_type = action
            if is_next:
                return finish('ambiguous_date','clarification')
            if dates.error not in (None,'clarify_date'):
                return finish(dates.error,'clarification')
            if dates.start and (dates.mode!='day' or dates.start!=dates.end):
                return finish('clarify_date','clarification')
            previous = state.last_answer
            target = dates.start or (previous.date if previous else None)
            if target is None:
                return finish('clarify_date','clarification')
            day = self.repo.day(target)
            if day is None:
                return finish('out_of_range','out_of_range',start=str(self.repo.start),end=str(self.repo.end))
            name = resolved.festival if resolved is not None else (previous.festival if previous and previous.date==target else None)
            completed_dates = DateResult(target,target)
            result['data'] = {'day':day,'records':[]}
            result['diagnostics']['date_reference'] = 'explicit' if dates.start else 'last_answer'
            if action=='weekday':
                result['answer'] = weekday_answer(target,lang)
            elif action=='remaining':
                result['data']['days_remaining'] = (target-self.clock()).days
                result['answer'] = remaining_answer(target,self.clock(),lang)
            else:
                self.render(result)
                if name:
                    result['data']['festival'] = name[0]
                    result['answer'] += '\n'+self.terms.value(name[2],name[0],lang)['text']
            return finish()
        pending = state.pending or state.last_query
        independent = any(contains(text,phrase) for phrase in ('what is','which','when','எப்போது','என்ன திதி','eppo'))
        broad_search = any(contains(text,phrase) for phrase in ('festivals','important days','திருவிழாக்கள்','pandigaigal'))
        compatible = pending and (found=={pending.intent} or (not found and (not self.residual(text) or unsupported_range or (language.explicit and not text))))
        if compatible:
            found = {pending.intent}
            if not rasis and pending.rasi:
                rasis = {pending.rasi}
            if dates.error=='clarify_date' and pending.dates.start and not unsupported_range and not is_next and (name is None or name==pending.festival or (pending.festival is None and not independent)) and (not independent or state.pending is not None):
                dates = pending.dates
            if name is None and not broad_search:
                name = pending.festival
            timing_filters = dict(pending.timing_filters)
        elif found and len(found)==1 and not state.pending and state.last_query and dates.error=='clarify_date' and not is_next and name is None and not independent:
            # A deliberate new intent can reuse an already-resolved date, but
            # never the previous intent's Rasi/festival slots.
            dates = state.last_query.dates
        if not found and dates.start and not self.residual(text):
            found = {'calendar_by_date'}
        if len(found)!=1:
            return finish('clarify_intent','clarification')
        intent = result['intent'] = next(iter(found))
        if resolved is not None and resolved.no_occurrence:
            result['data']={'start':str(resolved.dates.start),'end':str(resolved.dates.end),'records':[]}
            return finish('no_results','no_results')
        if language.clarification and not inherited_language:
            return finish('clarify_language','clarification')
        if intent == 'greeting':
            return finish('greeting')
        if intent == 'help':
            return finish('help_text')
        if unsupported_range:
            dates = DateResult()
            return finish('clarify_date','clarification')
        if dates.error not in (None,'clarify_date'):
            return finish(dates.error,'clarification')
        definition = self.repo.intents.get(intent,{})
        if intent in UNAVAILABLE or definition.get('data_status')=='Needs data source':
            return finish('unavailable','unavailable',field=label(intent))
        if intent=='rasi_palan' and len(rasis)!=1:
            reply = finish('clarify_rasi','clarification')
            if resolved is not None and name and dates.start:
                entity = self.terms.value(name[2],name[0],lang)['text']
                reply['answer'] = f'{entity} ({dates.start.isoformat()}) — '+reply['answer']
            return reply
        is_search = intent in ('festival','important_days')
        if is_search and name is None and self.residual(text,intent):
            return finish('clarify_intent','clarification')
        if is_next and (not is_search or dates.start):
            return finish('ambiguous_date','clarification')
        named_upcoming = bool(name and (dates.start is None or dates.mode=='upcoming'))
        if is_next or named_upcoming:
            if is_next and not name:
                return finish('clarify_intent','clarification')
            start = dates.start if dates.mode=='upcoming' else max(self.clock(),self.repo.start)
            end = self.repo.end
        elif dates.start:
            start,end = dates.start,dates.end
        else:
            return finish('clarify_date','clarification')
        if start < self.repo.start or end > self.repo.end or start > self.repo.end:
            return finish('out_of_range','out_of_range',start=str(self.repo.start),end=str(self.repo.end))
        if dates.mode in ('month','year') and not is_search:
            return finish('clarify_date','clarification')
        completed_dates = DateResult(start,end,'upcoming' if named_upcoming or is_next else dates.mode)
        # Return exact, language-neutral database records for equivalence/provenance.
        if is_search:
            rows = self.repo.search_festivals(start,end,'IMPORTANT_DAY' if intent=='important_days' else 'FESTIVAL_SPECIAL_DAY',name[0] if name else None,name[1] if name else False)
            result['diagnostics']['festival_source_check'] = self.repo.verify_festival_results(start,end,
                'IMPORTANT_DAY' if intent=='important_days' else 'FESTIVAL_SPECIAL_DAY',name[0] if name else None,name[1] if name else False,rows)
            if (is_next or named_upcoming) and rows:
                rows = [r for r in rows if r['date']==rows[0]['date']]
            result['data'] = {'start':str(start),'end':str(end),'records':rows[:50], 'truncated':len(rows)>50}
        else:
            day = self.repo.day(start)
            if not day:
                return finish('no_results','unavailable')
            rows = []
            if intent in EVENT_KINDS or intent=='panchangam':
                rows = self.repo.rows('panchangam_events',day['id'],**({'kind':EVENT_KINDS[intent]} if intent in EVENT_KINDS else {}))
            elif intent=='nalla_neram':
                periods = matches(text,ALIASES.get('timing_periods',{}))
                gowri = any(contains(text,p) for p in ALIASES.get('gowri_words',[]))
                if periods or gowri:
                    timing_filters = {'kind':'GOWRI_NALLA' if gowri else 'NALLA'}
                    if len(periods)==1:
                        timing_filters['period'] = next(iter(periods))
                rows = self.repo.rows('auspicious_timings',day['id'],**timing_filters)
            elif intent in OBS_KINDS:
                rows = self.repo.rows('daily_observances',day['id'],kind=OBS_KINDS[intent])
            elif intent=='rasi_palan':
                rows = self.repo.rows('rasi_palan',day['id'],rasi_id=int(next(iter(rasis))))
            result['data'] = {'day':day,'records':rows}
            if intent in EVENT_KINDS or intent=='panchangam':
                if resolved is not None and resolved.tithi:
                    rows=[row for row in rows if row['value']==resolved.tithi]
                    result['data']['records']=rows
                    result['data']['occurrence_dates']=[str(day) for day in resolved.occurrence_dates]
                next_date,following = self.repo.following_events(day)
                result['data']['timing_context'] = timing_context(rows,following,next_date)
        self.render(result)
        if resolved is not None and resolved.occurrence_dates:
            labels={'en':'Source-recorded Tithi dates','ta':'மூலத்தில் பதிவான திதி தேதிகள்','tanglish':'Moolathil padhivaana thithi thethigal'}
            result['answer']+='\n'+labels[lang]+': '+', '.join(str(day) for day in resolved.occurrence_dates)
        return finish()

    def render(self, result: dict) -> None:
        lang,intent = result['response_language'],result['intent']
        label = lambda key:self.terms.label(key,lang)
        data = result['data']
        # A search-window boundary is not an occurrence and must not look like one.
        heading = f"{label(intent)} — {data['day']['date']}" if 'day' in data else label(intent)
        lines = []

        def value(category,original):
            translated = self.terms.value(category,original,lang)
            if translated['translation_status']=='UNTRANSLATED':
                missing = {'category':category,'original':original}
                if missing not in result['diagnostics']['untranslated_values']:
                    result['diagnostics']['untranslated_values'].append(missing)
            return translated

        def add(key,original,category=None,prefix='',suffix=''):
            translated = value(category or key,original)
            text = translated['text'] or label('missing')
            if translated['translation_status']=='UNTRANSLATED':
                text += f" ({label('untranslated')})"
            lines.append(f"{prefix}{label(key)}: {text}{suffix}")
            result['display'].append({'field':key,**translated})

        if intent in ('calendar_by_date','panchangam'):
            day = data['day']
            for field in ('weekday','tamil_month','tamil_year_name'):
                add(field,day[field])
            lines.append(f"{label('tamil_date')}: {day['tamil_date']}")
        for row in data['records']:
            if intent in EVENT_KINDS or intent=='panchangam':
                category = {'TITHI':'thithi','NAKSHATRA':'nakshatra','YOGAM':'yogam'}[row['kind']]
                status = row['timing_status']
                timing = label({'AFTER':'after','FULL_DAY':'full_day','NO_TIMING':'no_timing','MISSING':'missing'}[status]) if status in ('AFTER','FULL_DAY','NO_TIMING','MISSING') else row['timing_value']
                context = data.get('timing_context',{}).get(str(row['id']))
                if context:
                    end = context['end_time']
                    if end:
                        timing = self.terms.label('event_until',lang,date=end['date'],time=end['source_clock'])
                    elif status=='FULL_DAY':
                        timing = label('full_day')
                    else:
                        timing = label('end_time_unavailable')
                        if context['start_time']:
                            start = context['start_time']
                            timing += f"; {label('from')}: {start['date']} {start['source_clock']}"
                    if context['following_event']:
                        following = value(category,context['following_event']['value'])
                        timing += f"; {label('followed_by')}: {following['text']}"
                add(category,row['value'],prefix=f"{row['sequence']}. ",suffix=f" — {timing}" if timing else '')
            elif intent in ('festival','important_days'):
                add(intent,row['label'],category='festival' if intent=='festival' else 'important_days',prefix=f"{row['date']} — ")
            elif intent=='rasi_palan':
                add('rasi_palan',row['rasi_name'],category='rasi')
                add('rasi_palan',row['prediction_text'])
            elif intent=='nalla_neram':
                key = row['period'].lower()+'_'+row['kind'].lower()
                timing = label({'NO_TIMING':'no_timing','MISSING':'missing','AFTER':'after','FULL_DAY':'full_day'}[row['status']]) if row['status']!='RAW_TEXT' else row['timing_value']
                lines.append(f"{label(key)}: {timing}")
            elif intent=='chandrashtamam':
                add(intent,row['value'],category='nakshatra',prefix=f"{row['sequence']}. ")
            elif intent in OBS_KINDS:
                lines.append(f"{label(intent)}: {label('marked' if row['status']=='MARKED' else 'unmarked')}")
        if not lines:
            lines.append(label('no_results')+(f" ({data['start']} — {data['end']})" if 'start' in data else ''))
            result['status'] = 'no_results'
        result['answer'] = heading+'\n'+'\n'.join(lines)
