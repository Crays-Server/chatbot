"""Normalize user-confirmed end/transition clocks; never calculate calendar facts."""
from datetime import date, datetime, time, timedelta
import re


def normalize_end(row, source_date, previous=None):
    """Only explicit 12-hour AM/PM clocks are reliable; ordering handles midnight."""
    raw = row.get('timing_value')
    if row.get('timing_status')!='RAW_TEXT' or not isinstance(raw,str) or type(source_date) is not date:
        return None
    match = re.fullmatch(r'\s*(0?[1-9]|1[0-2]):([0-5]\d)\s*(AM|PM)\s*',raw,re.IGNORECASE)
    if not match:
        return None
    hour,minute,period = match.groups()
    hour = int(hour)%12+(12 if period.upper()=='PM' else 0)
    # The workbook does not specify the source-clock timezone; do not invent one.
    value = datetime.combine(source_date,time(hour,int(minute)))
    # Confirmed event order places an earlier consecutive clock after midnight.
    # Equal minute-precision clocks are not shifted by an invented 24 hours.
    while previous and value<previous:
        value += timedelta(days=1)
    return {'iso':value.isoformat(),'date':str(value.date()),'time':value.strftime('%H:%M:%S'),'timezone':None,
        'source_date':str(source_date),'source_clock':raw,
        'source_cell_id':row.get('timing_source_cell_id'),'event_id':row['id'],
        'rollover_days':(value.date()-source_date).days}


def endpoints(rows, source_date):
    found = {}
    for kind in ('TITHI','NAKSHATRA'):
        previous = None
        for row in sorted((r for r in rows if r['kind']==kind),key=lambda r:r['sequence']):
            end = normalize_end(row,source_date,previous)
            if end:
                found[row['id']] = end
                previous = datetime.fromisoformat(end['iso'])
    return found


def timing_context(events: list[dict], following: list[dict], next_date) -> dict:
    own = endpoints(events,next_date-timedelta(days=1))
    next_ends = endpoints(following,next_date)
    details = {}
    for row in events:
        if row['kind']=='YOGAM':
            continue
        group = sorted((r for r in events if r['kind']==row['kind']),key=lambda r:r['sequence'])
        next_group = sorted((r for r in following if r['kind']==row['kind']),key=lambda r:r['sequence'])
        prior = next((r for r in group if r['sequence']==row['sequence']-1),None)
        start = own.get(prior['id']) if prior else None
        end = own.get(row['id'])
        next_event = next((r for r in group if r['sequence']==row['sequence']+1),None)
        match = next_group[0] if next_group and next_group[0]['value']==row['value'] else None
        next_end = next_ends.get(match['id']) if match else None
        # Only the next date's FIRST matching event confirms a continuing A end.
        if row['timing_status']=='AFTER' and next_end and (not start or next_end['iso']>=start['iso']):
            end = next_end
            next_event = next_group[1] if len(next_group)>1 else None
        details[str(row['id'])] = {
            'source_timing':row['timing_value'] if row['timing_status']=='RAW_TEXT' else None,
            'after_source_timing':start['source_clock'] if start and row['timing_status']=='AFTER' else None,
            'start_time':start,'end_time':end,
            'end_time_status':'CONFIRMED_SOURCE_CLOCK' if end else 'INVALID_CLOCK' if row['timing_status']=='RAW_TEXT' else 'FULL_DAY' if row['timing_status']=='FULL_DAY' else 'UNAVAILABLE',
            'following_event':{'kind':next_event['kind'],'value':next_event['value'],
                'source_cell_id':next_event.get('source_cell_id'),'event_id':next_event['id'],
                'start_time':end} if next_event else None,
            'next_dated_source_timing':{'date':str(next_date),'value':match['timing_value'],
                'source_cell_id':match.get('timing_source_cell_id'),'event_id':match['id']} if match and next_end else None,
            'convention':'USER_CONFIRMED_END_TRANSITIONS',
        }
    return details
