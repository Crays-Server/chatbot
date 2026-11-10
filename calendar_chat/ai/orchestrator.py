from copy import deepcopy
import os

from .intent_classifier import IntentClassifier
from .query_rewriter import rewrite
from ..language import language_for


class Orchestrator:
    def __init__(self, calendar, knowledge=None, enabled=None):
        self.calendar, self.knowledge = calendar, knowledge
        self.enabled = os.environ.get('HYBRID_AI_ENABLED','false') == 'true' if enabled is None else enabled
        self.classifier = IntentClassifier(calendar)

    def answer(self, message, language='auto', state=None, user=None):
        route = self.classifier.classify(message, state) if self.enabled else 'structured'
        if route != 'knowledge':
            if state:
                state.knowledge_query = None
            return self.calendar.answer(message, language, state)
        selected = language_for(message, language)
        output_language = selected.response if selected.explicit or not state or not state.preferred_language else state.preferred_language
        # Build a compatible response without modifying deterministic pending slots.
        result = self.calendar.answer('help', output_language, deepcopy(state))
        result.update(original_query=message, normalized_query=rewrite(message), intent='knowledge',
                      status='unavailable', answer=self.calendar.terms.label('service_unavailable',output_language),
                      data={}, display=[], diagnostics={'code':'KNOWLEDGE_NOT_CONFIGURED'})
        if state:
            state.preferred_language = output_language
            result['conversation'] = state.summary()
        if self.knowledge is not None and user is not None and user.tenant:
            effective = rewrite(message)
            if state and state.knowledge_query and (not selected.normalized or effective.casefold() in ('tell me more','more','continue','melum','மேலும்')):
                effective = state.knowledge_query if not selected.normalized else (state.knowledge_query+' '+effective)[:1000]
            answered = self.knowledge.answer(effective, result, user)
            if state and answered['status'] == 'ok':
                state.knowledge_query = effective
            return answered
        return result
