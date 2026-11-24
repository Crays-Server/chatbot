"""Read-only home presentation over existing imported calendar records."""
from .service import EVENT_KINDS, OBS_KINDS


# UI questions, not calendar facts. Availability comes from actual repository data.
CATEGORIES = [
    ('calendar_by_date','இன்றைய நாள்காட்டி','Today’s calendar','sun','இன்றைய தமிழ் தேதி என்ன'),
    ('nalla_neram','இன்றைய நல்ல நேரம்','Auspicious time','clock','இன்று நல்ல நேரம் எப்போது'),
    ('gowri','கௌரி நல்ல நேரம்','Gowri Nalla Neram','spark','இன்றைய கௌரி நல்ல நேரம் என்ன'),
    ('nakshatra','இன்றைய நட்சத்திரம்','Nakshatra','star','இன்றைய நட்சத்திரம் என்ன'),
    ('thithi','இன்றைய திதி','Tithi','moon','இன்றைய திதி என்ன'),
    ('festival','இன்று என்ன விசேஷம்?','Festivals & special days','flower','இன்று என்ன பண்டிகை'),
    ('rasi_palan','இன்றைய ராசி பலன்','Choose your Rasi','zodiac','இன்றைய ராசி பலன் சொல்லுங்கள்'),
    ('yogam','இன்றைய யோகம்','Yogam','leaf','இன்றைய யோகம் என்ன'),
    ('panchangam','இன்றைய பஞ்சாங்கம்','Panchangam','calendar','இன்றைய பஞ்சாங்கம் என்ன'),
    ('chandrashtamam','இன்றைய சந்திராஷ்டமம்','Chandrashtamam','orbit','இன்று சந்திராஷ்டமம் யாருக்கு'),
    ('muhurtham','இன்று முகூர்த்த நாளா?','Muhurtham','flower','இன்று முகூர்த்த நாளா'),
    ('vasthu','இன்றைய வாஸ்து','Vasthu','home','இன்றைய வாஸ்து விவரம் என்ன'),
    ('kari','இன்று கரிநாளா?','Kari day','moon','இன்று கரிநாளா'),
    ('important_days','இன்றைய முக்கிய நாள்','Important days','calendar','இன்றைய முக்கிய நாட்கள் என்ன'),
]


def home_payload(service):
    today=service.clock()
    repo=service.repo
    day=repo.day(today)
    result={'date':today.isoformat(),'timezone':'Asia/Kolkata','status':'ok' if day else 'no_data',
        'tamil_date':None,'suggestions':[],'featured':[]}
    if day is None:
        return result
    translate=lambda kind,value: service.terms.value(kind,value,'ta')['text']
    result['tamil_date']={'day':day['tamil_date'],'month':translate('tamil_month',day['tamil_month']),
        'year':translate('tamil_year_name',day['tamil_year_name']),'weekday':translate('weekday',day['weekday'])}
    events=repo.rows('panchangam_events',day['id'])
    timings=repo.rows('auspicious_timings',day['id'])
    observances=repo.rows('daily_observances',day['id'])
    predictions=repo.rows('rasi_palan',day['id'])
    available={'calendar_by_date'}
    available.update(intent for intent,kind in EVENT_KINDS.items() if any(r['kind']==kind for r in events))
    available.update(intent for intent,kind in OBS_KINDS.items() if any(r['kind']==kind for r in observances))
    if events: available.add('panchangam')
    if predictions: available.add('rasi_palan')
    for key,kind in (('nalla_neram','NALLA'),('gowri','GOWRI_NALLA')):
        if any(r['kind']==kind and r['status'] not in ('MISSING','NO_TIMING') for r in timings): available.add(key)
    # Absence of a festival is a legitimate source-backed answer, not a fabricated event.
    for intent,header in (('festival','FESTIVAL / SPECIAL DAY'),('important_days','IMP DAYS')):
        if header in repo.source_columns: available.add(intent)
    for key,title,hint,icon,question in CATEGORIES:
        intent='nalla_neram' if key=='gowri' else key
        if key in available and intent in repo.intents:
            result['suggestions'].append({'id':key,'intent':intent,'title':title,'hint':hint,'icon':icon,
                'question':f'{question}? {today.isoformat()}','date':today.isoformat()})
    result['featured']=result['suggestions'][:6]
    # Prefer today's available categories, then other supported source-backed categories.
    result['suggestions']=result['suggestions'][:10]
    return result
