from copy import deepcopy
import os

from .intent_classifier import IntentClassifier
from .query_rewriter import rewrite
from ..language import ALIASES, language_for, normalize
from .context_resolver import ContextResolver, ResolutionError
from .entity_extractor import UnderstandingUnavailable
from .deterministic_understanding import composite_request, reliable_legacy


class Orchestrator:
    def __init__(self, calendar, knowledge=None, enabled=None, understanding=None):
        self.calendar, self.knowledge = calendar, knowledge
        self.enabled = os.environ.get('HYBRID_AI_ENABLED','false') == 'true' if enabled is None else enabled
        self.classifier = IntentClassifier(calendar)
        self.understanding=understanding
        self.resolver=ContextResolver(calendar)

    def clarify(self,message,language,state,intent=None):
        result=self.calendar.answer('help',language,deepcopy(state))
        result.update(original_query=message,normalized_query=rewrite(message),intent=intent,
                      status='clarification',answer=self.calendar.terms.label('clarify_intent',language),
                      detected_language=language_for(message,language).detected,
                      data={},display=[],diagnostics={'code':'UNDERSTANDING_CLARIFICATION'})
        if state:
            state.preferred_language=language
            state.detected_language=result['detected_language']
            result['conversation']=state.summary()
        return result

    def answer(self, message, language='auto', state=None, user=None):
        if normalize(message) in ALIASES.get('reset_phrases',[]):
            if state:
                state.knowledge_query=None
            return self.calendar.answer(message,language,state)
        selected=language_for(message,language)
        output_language=selected.response if selected.explicit or not state or not state.preferred_language else state.preferred_language
        proposal=None
        method='deterministic_composition'
        if self.understanding is not None:
            try:
                proposal=self.understanding.extract(message,state,output_language)
                method='llm_structured'
            except UnderstandingUnavailable:
                proposal=composite_request(self.calendar,message,state,output_language)
                method='deterministic_fallback'
                if proposal is None and not reliable_legacy(self.calendar,message,state):
                    return self.clarify(message,output_language,state)
        else:
            proposal=composite_request(self.calendar,message,state,output_language)
        if proposal is not None and proposal.intent!='knowledge':
            if proposal.intent=='astronomical_event_search':
                result=self.clarify(message,output_language,state,proposal.intent)
                result.update(status='unavailable',answer=self.calendar.terms.label('unavailable',output_language,
                              field=self.calendar.terms.label('date',output_language)),
                              diagnostics={'code':'UNSUPPORTED_CALENDAR_SEARCH'})
                return result
            if proposal.intent=='unsupported' or (proposal.needs_clarification and not proposal.missing_parameters):
                return self.clarify(message,output_language,state,proposal.intent)
            try:
                plan=self.resolver.resolve(proposal,message,state)
            except ResolutionError:
                return self.clarify(message,output_language,state,proposal.intent)
            result=self.calendar.answer(message,output_language,state,resolved=plan)
            result['diagnostics']['understanding']={'method':method,'intent':proposal.intent,
                'date_source':plan.date_source,'resolved_date':plan.dates.start.isoformat() if plan.dates.start else None,
                'missing_parameters':result.get('conversation',{}).get('pending',{}).get('missing',[]) if result.get('conversation',{}).get('pending') else [],
                'source_ids':plan.source_ids}
            if state:
                state.knowledge_query=None
            return result
        route = 'knowledge' if proposal is not None else (self.classifier.classify(message, state) if self.enabled else 'structured')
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
            state.last_answer = None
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
