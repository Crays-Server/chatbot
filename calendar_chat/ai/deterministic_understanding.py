"""Limited fallback for explicit actions with verified date modifiers.

This is a compositional grammar, not a semantic model. Unclear requests remain
clarifications; it never chooses a winner between multiple requested actions.
"""
from ..language import ALIASES, contains, matches, parse_dates
from ..followups import followup_action
from .query_normalizer import normalize_query
from .schemas import Understanding
from ..tithi_search import named_tithis


def composite_request(calendar,message,state,language):
    text=normalize_query(message)
    if any(contains(text,p) for p in ('explain','meaning','significance','why','விளக்கம்','முக்கியத்துவம்','artham','vilakkam')):
        return None
    actions=matches(text,calendar.aliases)-{'festival','important_days','greeting','calendar_by_date'}
    tithis=named_tithis(calendar,text)
    if tithis and ('next' in matches(text,ALIASES['dates']) or any(contains(text,p) for p in ('when','eppo','epo','எப்போது'))):
        if len(tithis)==1 and not (matches(text,calendar.aliases)-{'thithi','calendar_by_date'}):
            return Understanding(intent='thithi',entities={'tithi':next(iter(tithis))},
                date_reference={'upcoming':True},language=language,confidence=1.)
        return None
    entities={item for phrase,item in calendar.names.items() if contains(text,phrase)}
    reference=any(contains(text,p) for p in ('that day','that date','அன்று','அந்த நாள்','andha naal','aniku'))
    next_year=any(contains(text,p) for p in ('next year','அடுத்த ஆண்டு','adutha varusham'))
    personal=any(contains(text,p) for p in ('my','for me','enaku','enakku','எனக்கு','என்னுடைய'))
    pending=state.pending if state else None
    rasis=matches(text,ALIASES['rasi'])
    intent=None
    festival=None
    if len(actions)==1 and len(entities)<=1 and (entities or reference):
        intent=next(iter(actions))
        festival=next(iter(entities))[0] if entities else None
    elif actions=={'rasi_palan'} and personal and not entities:
        intent='rasi_palan'
    elif pending and pending.intent=='rasi_palan' and pending.dates.start and len(rasis)==1 and actions.issubset({'rasi_palan'}) and not entities:
        intent='rasi_palan'
    elif next_year and state and state.last_answer and state.last_answer.festival:
        intent='festival'
    if intent is None:
        return None
    return Understanding(intent=intent,entities={'festival':festival},
        date_reference={'kind':'next_year' if next_year else 'previous_answer' if reference and not festival else 'festival' if festival else 'none'},
        language=language,is_follow_up=bool(reference or next_year or pending),confidence=1.)


def reliable_legacy(calendar,message,state):
    text=normalize_query(message)
    if text in ('hello','hi','help','vanakkam','வணக்கம்'):
        return True
    if followup_action(text):
        return True
    found=matches(text,calendar.aliases)-{'greeting','calendar_by_date'}
    named={item for phrase,item in calendar.names.items() if contains(text,phrase)}
    if named:
        found|={item[2] for item in named}
    if len(found)>1 or len(named)>1:
        return False
    dates=parse_dates(text,calendar.clock())
    if found and (dates.start or named or found.issubset({'help','greeting'})):
        return True
    if dates.start and not calendar.residual(text):
        return True
    return bool(state and state.pending and (matches(text,ALIASES['rasi']) or dates.start))
