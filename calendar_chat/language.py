"""Unicode-safe phrase matching, language selection and finite date grammar."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

RESOURCES = Path(__file__).parent/'resources'
ALIASES = json.loads((RESOURCES/'aliases.json').read_text(encoding='utf-8'))
BOUNDARY = r'\w\u0B80-\u0BFF'


def normalize(text: str) -> str:
    """Keep Tamil combining marks; never mutate the original query."""
    text = unicodedata.normalize('NFC', text).casefold()
    return ' '.join(''.join(c if unicodedata.category(c)[0] in 'LNM' or c in '-/' else ' ' for c in text).split())


def contains(text: str, phrase: str) -> bool:
    return re.search(rf'(?<![{BOUNDARY}]){re.escape(normalize(phrase))}(?![{BOUNDARY}])', text) is not None


def matches(text: str, choices: dict) -> set[str]:
    return {key for key, phrases in choices.items() if any(contains(text,p) for p in phrases)}


OVERRIDES = {
    'ta': [r'tamil\s+(?:la\s+)?(?:sollu|sollunga)', r'(?:answer|reply|respond)\s+in\s+tamil', r'தமிழில்\s*(?:சொல்|சொல்லு|பதில்|கூறு)'],
    'tanglish': [r'tanglish\s+(?:la\s+)?(?:sollu|sollunga)', r'(?:answer|reply|respond)\s+in\s+tanglish', r'தங்கிலீஷில்\s*(?:சொல்|பதில்)'],
    'en': [r'english\s+(?:la\s+)?(?:sollu|sollunga)', r'(?:answer|reply|respond)\s+in\s+english', r'ஆங்கிலத்தில்\s*(?:சொல்|பதில்)'],
}


@dataclass(frozen=True)
class LanguageResult:
    original: str
    normalized: str
    detected: str
    response: str
    clarification: bool = False
    explicit: bool = False


def language_for(message: str, requested: str = 'auto') -> LanguageResult:
    text = normalize(message)
    explicit = set()
    clean = text
    for lang, patterns in OVERRIDES.items():
        for pattern in patterns:
            if re.search(pattern,text):
                explicit.add(lang)
                clean = re.sub(pattern,' ',clean)
    clean = ' '.join(clean.split())
    tamil = len(re.findall(r'[\u0B80-\u0BFF]+',clean))
    tanglish = sum(contains(clean,w) for w in ALIASES['tanglish_markers'])
    english = sum(contains(clean,w) for w in ALIASES['english_markers'])
    if tamil and (tanglish or english):
        detected = 'mixed'
        # Tamil script wins ties; equal Latin-only signals need explicit choice.
        automatic = 'ta' if tamil >= max(tanglish,english) else 'tanglish' if tanglish > english else 'en'
        uncertain = tamil < max(tanglish,english) and tanglish == english
    elif tamil:
        detected,automatic,uncertain = 'ta','ta',False
    elif tanglish and english:
        detected,automatic,uncertain = 'mixed',('tanglish' if tanglish > english else 'en'),tanglish==english
    elif tanglish:
        detected,automatic,uncertain = 'tanglish','tanglish',False
    else:
        detected,automatic,uncertain = 'en','en',False
    if requested != 'auto':
        return LanguageResult(message,clean,detected,requested,explicit=True)
    if len(explicit) == 1:
        return LanguageResult(message,clean,detected,next(iter(explicit)),explicit=True)
    return LanguageResult(message,clean,detected,automatic,uncertain or len(explicit)>1,bool(explicit))


@dataclass(frozen=True)
class DateResult:
    start: date | None = None
    end: date | None = None
    mode: str = 'day'
    error: str | None = None


def local_today() -> date:
    return datetime.now(ZoneInfo('Asia/Kolkata')).date()


def parse_dates(text: str, today: date) -> DateResult:
    found = []
    for m in re.finditer(r'(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)',text):
        try:
            found.append(date(*(int(p) for p in m.groups())))
        except ValueError:
            return DateResult(error='invalid_date')
    for m in re.finditer(r'(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)',text):
        # Slash dates with both components <=12 are genuinely ambiguous.
        first,second,year = map(int,m.groups())
        if first <= 12 and second <= 12 and first != second:
            return DateResult(error='ambiguous_date')
        try:
            found.append(date(year,second,first))
        except ValueError:
            return DateResult(error='invalid_date')
    expressions = matches(text,ALIASES['dates'])
    years = {int(m.group()) for m in re.finditer(r'(?<![\d/-])(?:19|20|21)\d{2}(?![\d/-])',text)}
    for key,offset in [('today',0),('tomorrow',1),('yesterday',-1)]:
        if key in expressions:
            found.append(today+timedelta(days=offset))
    if len(set(found)) > 1 or ('this_month' in expressions and found):
        return DateResult(error='ambiguous_date')
    if len(years)>1 or (years and found and any(d.year not in years for d in found)):
        return DateResult(error='ambiguous_date')
    if 'this_month' in expressions:
        start = today.replace(day=1)
        end = (start.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1)
        return DateResult(start,end,'month')
    if found:
        return DateResult(found[0],found[0])
    if years:
        year = next(iter(years))
        return DateResult(date(year,1,1),date(year,12,31),'year')
    # Recognizable malformed numeric dates must not quietly default to today.
    if re.search(r'\d+[/-]\d+',text):
        return DateResult(error='invalid_date')
    return DateResult(error='clarify_date')
