"""Reviewed query aliases mapped to existing, source-backed Tithi values."""
from .language import contains, normalize


SPELLINGS={
    'AMAVASYA':('amavasai','amavasya','amaavasai','amavasi','new moon'),
    'PURNIMA':('pournami','purnima','pournima','full moon'),
}


def named_tithis(calendar,text):
    choices={}
    for canonical,tamil in calendar.terms.data['values']['thithi']['ta'].items():
        choices[canonical]=(canonical,tamil,*SPELLINGS.get(canonical,()))
    return {value for value,phrases in choices.items() if any(contains(normalize(text),phrase) for phrase in phrases)}
