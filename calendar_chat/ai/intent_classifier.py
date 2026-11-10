import re
from ..language import ALIASES, normalize, contains, matches, parse_dates
from ..service import UNAVAILABLE
from ..followups import followup_action

EXPLANATIONS = ('explain', 'meaning', 'why', 'how', 'what is', 'what are',
                'விளக்கம்', 'என்றால்', 'ஏன்', 'எப்படி', 'artham', 'vilakkam',
                'document', 'article', 'pdf', 'ஆவணம்')


class IntentClassifier:
    def __init__(self, calendar):
        self.calendar = calendar

    def classify(self, message, state=None):
        text = normalize(message)
        found = matches(text, self.calendar.aliases)
        dates = parse_dates(text, self.calendar.clock())
        festival = bool(matches(text, {'names': list(self.calendar.names)}))
        when = any(contains(text, word) for word in ('when','eppo','eppodhu','எப்போது','எப்போ','எப்பொழுது'))
        factual = (dates.start is not None or dates.error not in (None, 'clarify_date')
                   or re.search(r'\d+[/-]\d+', text) or bool(found & UNAVAILABLE)
                   or bool(matches(text,ALIASES['rasi'])) or 'rasi_palan' in found
                   or (when and (festival or bool(found))))
        if text in ALIASES.get('reset_phrases',[]):
            return 'conversation'
        if followup_action(text):
            return 'structured'
        # A knowledge request may explain a calendar term, never date its occurrence.
        if not factual and any(contains(text, term) for term in EXPLANATIONS):
            return 'knowledge'
        if found and found.issubset({'greeting', 'help'}):
            return 'conversation'
        if found or factual or matches(text, self.calendar.aliases) or matches(text, {'names': list(self.calendar.names)}):
            return 'structured'
        if state and state.knowledge_query:
            return 'knowledge'
        if state and (state.pending or state.last_query):
            return 'structured'
        if text in ('hello', 'hi', 'help'):
            return 'conversation'
        return 'unsupported'
