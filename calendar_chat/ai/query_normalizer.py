"""Conservative compound-token expansion derived from existing action aliases."""
import re
from ..language import ALIASES, normalize


def normalize_query(message):
    text=normalize(message)
    compounds={}
    for intent,phrases in ALIASES['intents'].items():
        for phrase in phrases:
            phrase=normalize(phrase)
            if ' ' in phrase:
                compounds.setdefault(phrase.replace(' ',''),set()).add(phrase)
    for compact,phrases in compounds.items():
        if len(phrases)==1:
            text=re.sub(r'(?<![\w\u0B80-\u0BFF])'+re.escape(compact)+r'(?![\w\u0B80-\u0BFF])',next(iter(phrases)),text)
    return text
