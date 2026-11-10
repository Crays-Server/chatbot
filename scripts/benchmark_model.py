"""Opt-in benchmark of a supplied self-hosted endpoint; never provisions a GPU."""
import argparse
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from calendar_chat.ai.model_provider import make_provider
from calendar_chat.ai.prompt_manager import evidence_prompt
from calendar_chat.evaluation.answer_eval import answer_metrics


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('reports/enterprise/live-model-benchmark.json'))
    args=parser.parse_args()
    if os.environ.get('LLM_BACKEND')!='vllm' or not os.environ.get('LLM_URL'):
        report={'status':'not_run','reason':'No self-hosted model endpoint configured','production_ready':False}
    else:
        provider=make_provider()
        evidence=[{'id':'fixture','text':'Tamil literature has a classical tradition. தமிழ் இலக்கியம் வளமான மரபைக் கொண்டுள்ளது.'}]
        rows=[]
        try:
            for language,query in [('en','Explain Tamil literature'),('ta','தமிழ் இலக்கியம் விளக்கம்'),('tanglish','Tamil literature artham')]:
                started=time.perf_counter()
                try:
                    result=provider.complete(evidence_prompt(query,language,evidence))
                    rows.append({'language':language,'latency_ms':result.latency_ms,'input_tokens':result.input_tokens,
                                 'output_tokens':result.output_tokens,**answer_metrics(result.text,evidence)})
                except Exception as error:
                    rows.append({'language':language,'error_type':type(error).__name__,'latency_ms':(time.perf_counter()-started)*1000})
        finally:
            provider.close()
        report={'status':'executed','model':provider.model,'cases':rows,'production_ready':False,
                'remaining':['representative relevance dataset','editorial language review','concurrent sustained inference','server RSS and GPU telemetry']}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
