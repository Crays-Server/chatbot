"""Provider-backed semantic extraction, isolated from calendar execution."""
from pydantic import ValidationError
import os
from urllib.parse import urlparse

from .model_provider import ModelUnavailable, VLLMProvider, make_provider
from .prompt_manager import understanding_prompt
from .schemas import Understanding


class UnderstandingUnavailable(ModelUnavailable):
    pass


class SemanticUnderstanding:
    def __init__(self,provider):
        self.provider=provider

    def extract(self,message,state,language):
        try:
            result=self.provider.complete(understanding_prompt(message,state,language))
            value=Understanding.model_validate_json(result.text)
        except (ModelUnavailable,ValidationError,ValueError,TypeError):
            raise UnderstandingUnavailable('Understanding unavailable') from None
        if value.confidence<.8 or value.secondary_intents:
            raise UnderstandingUnavailable('Ambiguous understanding')
        return value

    def close(self):
        if hasattr(self.provider,'close'):
            self.provider.close()


def make_understanding():
    parsed=urlparse(os.environ.get('LLM_URL',''))
    if os.environ.get('LLM_BACKEND')=='vllm':
        if parsed.scheme not in ('https','http') or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            raise ValueError('Understanding requires an HTTP(S) endpoint without embedded credentials')
        if os.environ.get('APP_ENV')=='production' and parsed.scheme!='https' and os.environ.get('ALLOW_PRIVATE_MODEL_HTTP')!='true':
            raise ValueError('Production understanding requires HTTPS or explicitly authorized private HTTP')
    provider=make_provider()
    if not isinstance(provider,VLLMProvider):
        raise ValueError('Understanding requires LLM_BACKEND=vllm and a real configured endpoint')
    return SemanticUnderstanding(provider)
