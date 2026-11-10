from dataclasses import dataclass
from typing import Protocol
import os
import json
import time
import threading
import logging
import httpx

LOG=logging.getLogger(__name__)


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    latency_ms: float = 0
    input_tokens: int = 0
    output_tokens: int = 0


class ModelProvider(Protocol):
    def complete(self, messages: list[dict]) -> Completion: ...


class ModelUnavailable(RuntimeError):
    pass


class DisabledProvider:
    def complete(self, messages):
        raise ModelUnavailable('Model provider is not configured')


class VLLMProvider:
    def __init__(self,url,model='Qwen/Qwen2.5-7B-Instruct',client=None,retries=1,input_tokens=8192,output_tokens=1024,concurrency=2):
        if not 0<=retries<=2 or not 512<=input_tokens<=32768 or not 1<=output_tokens<=2048:
            raise ValueError('Invalid model limits')
        self.model,self.retries,self.input_tokens,self.output_tokens=model,retries,input_tokens,output_tokens
        self.url=url.rstrip('/')+'/chat/completions'
        headers={'Authorization':'Bearer '+os.environ['LLM_API_KEY']} if os.environ.get('LLM_API_KEY') else {}
        self.client=client or httpx.Client(timeout=httpx.Timeout(20,connect=3),trust_env=False,headers=headers)
        self.slots=threading.BoundedSemaphore(concurrency)

    def complete(self,messages):
        # Conservative byte upper bound plus chat-template reserve. Exact token
        # usage is taken from the server; model-specific benchmarking is separate.
        if len(json.dumps(messages,ensure_ascii=False).encode('utf-8'))+512>self.input_tokens:
            raise ModelUnavailable('Input exceeds model budget')
        if not self.slots.acquire(timeout=1):
            raise ModelUnavailable('Inference capacity reached')
        start=time.perf_counter()
        try:
            for attempt in range(self.retries+1):
                try:
                    with self.client.stream('POST',self.url,json={'model':self.model,'messages':messages,'temperature':0,
                        'max_tokens':self.output_tokens,'stream':False,'response_format':{'type':'json_object'}}) as response:
                        response.raise_for_status()
                        raw=bytearray()
                        for part in response.iter_bytes():
                            raw.extend(part)
                            if len(raw)>65536:
                                raise ModelUnavailable('Inference response exceeds budget')
                        payload=json.loads(raw)
                    choice=payload['choices'][0]
                    text=choice['message']['content']
                    if choice.get('finish_reason')!='stop' or not isinstance(text,str) or len(text)>12000:
                        raise ModelUnavailable('Incomplete inference response')
                    usage=payload.get('usage',{})
                    input_count=int(usage.get('prompt_tokens',0))
                    output_count=int(usage.get('completion_tokens',0))
                    if not 0<=input_count<=self.input_tokens or not 0<=output_count<=self.output_tokens:
                        raise ModelUnavailable('Model token budget exceeded')
                    result=Completion(text,self.model,round((time.perf_counter()-start)*1000,2),input_count,output_count)
                    LOG.info('inference model=%s duration_ms=%s input_tokens=%s output_tokens=%s',self.model,result.latency_ms,input_count,output_count)
                    return result
                except (httpx.TransportError,httpx.HTTPStatusError) as error:
                    retryable=not isinstance(error,httpx.HTTPStatusError) or error.response.status_code in (429,502,503,504)
                    if not retryable or attempt==self.retries:
                        raise ModelUnavailable('Inference unavailable') from None
                    time.sleep(.1*(attempt+1))
                except (KeyError,IndexError,ValueError,TypeError):
                    raise ModelUnavailable('Invalid inference response') from None
            raise ModelUnavailable('Inference unavailable')
        finally:
            self.slots.release()

    def close(self):
        self.client.close()


class ExtractiveDevelopmentProvider:
    """Local demo selector, explicitly not an LLM or a model benchmark."""
    def complete(self,messages):
        data=json.loads(messages[-1]['content'])
        rows=data['evidence'][:2]
        claims=[{'source_id':row['id'],'quote':row['text'][:1200]} for row in rows]
        return Completion(json.dumps({'claims':claims},ensure_ascii=False),'development-extractive')


def make_provider():
    mode=os.environ.get('LLM_BACKEND','disabled')
    if mode=='disabled':
        return DisabledProvider()
    if mode=='extractive':
        if os.environ.get('APP_ENV')=='production':
            raise ValueError('Development provider forbidden in production')
        return ExtractiveDevelopmentProvider()
    if mode=='vllm':
        return VLLMProvider(os.environ['LLM_URL'],os.environ.get('LLM_MODEL','Qwen/Qwen2.5-7B-Instruct'),
                            input_tokens=int(os.environ.get('LLM_INPUT_TOKENS','8192')),
                            output_tokens=int(os.environ.get('LLM_OUTPUT_TOKENS','1024')))
    raise ValueError('Unknown LLM_BACKEND')
