"""Small explicit loopback-only HTTP workload; no massive-capacity claims."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import statistics
import time
from urllib.parse import urlparse
import httpx


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:18000')
    parser.add_argument('--requests',type=int,default=48)
    parser.add_argument('--clients',type=int,default=8)
    parser.add_argument('--output',type=Path,default=Path('reports/enterprise/http-load.json'))
    args=parser.parse_args()
    if urlparse(args.url).hostname not in ('127.0.0.1','localhost') or not 1<=args.requests<=200 or not 1<=args.clients<=16:
        raise SystemExit('Use a controlled loopback instance and bounded workload')
    def request(index):
        started=time.perf_counter()
        try:
            response=httpx.post(args.url+'/api/chat',json={'message':'2026-10-23 thithi','language':['ta','tanglish','en'][index%3]},timeout=30,trust_env=False)
            passed=response.status_code==200 and response.json().get('intent')=='thithi'
            return {'passed':passed,'http':response.status_code,'ms':(time.perf_counter()-started)*1000}
        except httpx.HTTPError:
            return {'passed':False,'http':None,'ms':(time.perf_counter()-started)*1000}
    started=time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.clients) as pool:
        rows=list(pool.map(request,range(args.requests)))
    seconds=time.perf_counter()-started
    timings=sorted(row['ms'] for row in rows)
    failed=sum(not row['passed'] for row in rows)
    report={'scope':'local calendar HTTP with shared Redis sessions; no LLM inference',
            'requests':len(rows),'concurrent_clients':args.clients,'failures':failed,'error_rate':failed/len(rows),
            'rps':len(rows)/seconds,'median_ms':statistics.median(timings),'p95_ms':timings[int((len(timings)-1)*.95)],
            'duration_seconds':seconds}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
    if failed:
        raise SystemExit(1)


if __name__=='__main__':
    main()
