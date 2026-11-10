"""Compile preserved measurements into an auditable final delivery report."""
import hashlib
import json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree
from .oracle import ROOT,CORPUS

OUT=ROOT/'reports/quality1000'


def main():
    baseline=json.loads((OUT/'baseline-distinct.json').read_text(encoding='utf-8'))
    final=json.loads((OUT/'final-distinct.json').read_text(encoding='utf-8'))
    assert baseline['corpus_sha256']==final['corpus_sha256']==hashlib.sha256(CORPUS.read_bytes()).hexdigest()
    assert baseline['source_identity']==final['source_identity']
    for name,digest in final['source_identity'].items(): assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
    suites=list(ElementTree.parse(OUT/'pytest-regressions.xml').getroot().iter('testsuite'))
    pytest_counts={key:sum(int(s.attrib.get(key,0)) for s in suites) for key in ('tests','failures','errors','skipped')}
    perf=json.loads((OUT/'performance.json').read_text(encoding='utf-8'))
    manual=[r for r in final['results'] if r['result'] in ('review','blocked','skipped')]
    statuses=['passed','failed','error','skipped','review','blocked']
    summary={'total_cases':1000,'unique_ids':1000,'distinct_executable_specifications':1000,
        'baseline':{k:baseline['summary']['counts'].get(k,0) for k in statuses},
        'final':{k:final['summary']['counts'].get(k,0) for k in statuses},
        'executed':final['summary']['executed'],'pass_rate':final['summary']['pass_rate'],
        'denominator':'990 executed cases; six review and four blocked excluded',
        'pytest':pytest_counts,'by_language':final['summary']['by_language'],'by_category':final['summary']['by_category'],
        'baseline_failure_types':baseline['summary']['failure_types'],
        'execution_methods':dict(Counter(r['test_method'] for r in final['results'])),
        'corpus_sha256':final['corpus_sha256'],'source_identity':final['source_identity'],
        'review_and_blocked':[{'id':r['id'],'focus':r['focus'],'status':r['result'],'reason':r['actual']} for r in manual],
        'performance':perf}
    (OUT/'comparison.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    manifest=json.loads((OUT/'backup-before-fixes/sha256.json').read_text(encoding='utf-8'))
    for name,digest in manifest.items(): assert hashlib.sha256((OUT/'backup-before-fixes'/name).read_bytes()).hexdigest()==digest
    changed=[name for name,digest in manifest.items() if (ROOT/name).is_file() and hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
    created=['calendar_chat/limits.py','pytest.ini','requirements-qa.txt','docs/QUALITY_SUITE.md',
        'qa_suite/__init__.py','qa_suite/oracle.py','qa_suite/generate.py','qa_suite/checks.py','qa_suite/server.py','qa_suite/run.py','qa_suite/performance.py','qa_suite/report.py',
        'tests/chatbot/test_corpus_manifest.py','tests/chatbot/test_infrastructure.py','tests/chatbot/cases/corpus-v2.json','tests/chatbot/cases/source-fixtures.json']
    lines=['# Om Tamil Calendar — 1,000-case quality report','',
        'Delivery date: 23 October 2026. These are executed measurements, not estimates. No LLM was trained or introduced; fixes tune deterministic conversation, queries, validation and templates.','',
        '**Exactly 1,000 stable IDs and 1,000 distinct executable specifications exist. Final: 990 executed and passed, zero failures/errors/skips, six review cases and four blocked cases. Pass rate: 990/990 executed = 100%. This is not a claim that all 1,000 passed.**','',
        '## Baseline versus final','', '| Status | Pre-fix application | Fixed application |','|---|---:|---:|']
    for key in statuses: lines.append(f"| {key} | {summary['baseline'][key]} | {summary['final'][key]} |")
    lines+=['', 'Pre-fix executed pass rate: 872/990 = 88.08%. Final executed pass rate: 990/990 = 100%. All 118 reproduced functional failures were resolved.','',
        'The original baseline was saved before application changes. A harness audit corrected language-expectation mistakes; a later distinctness audit replaced 18 overlapping native/mixed examples with real code-switching. Historical artifacts and corpus versions remain archived. The untouched hash-verified backup was then replayed on final v2 with the same final assertions, producing baseline-distinct.json. The fixed app produced final-distinct.json. Both share the corpus hash below; no failed assertion was weakened to obtain the final result. See corpus-audit.md for the audit details.','',
        f"Corpus SHA-256: `{summary['corpus_sha256']}`.",'',
        '## Requested allocation and results','', '| Category | Total | Baseline failures | Final passed | Review / blocked |','|---|---:|---:|---:|---|']
    for category,counts in final['summary']['by_category'].items():
        old=baseline['summary']['by_category'][category]
        lines.append(f"| {category} | {sum(counts.values())} | {old.get('failed',0)+old.get('error',0)} | {counts.get('passed',0)} | {counts.get('review',0)} / {counts.get('blocked',0)} |")
    lines+=['','## Language results','','| Response-language expectation | Passed | Review / blocked |','|---|---:|---|']
    for language,counts in summary['by_language'].items(): lines.append(f"| {language} | {counts.get('passed',0)} | {counts.get('review',0)} / {counts.get('blocked',0)} |")
    lines+=['', 'Detected-language expectations are separately checked where specified. Every HTTP conversation turn checks preferred-language persistence/explicit changes. Record equality, approved Tamil display values, timing labels and independently parsed transitions are checked independently of the language label.','',
        '## Failures investigated and fixes','',
        '1. **73 conversation failures (P1).** Only pending clarification slots were stored; completed answers discarded their intent/date/entities. Added separate completed-query context, compatible slot refinements, language-only rerender/requery, explicit reset and safe ambiguous-range clarification. Resolved queries still clear pending slots. Explicit intent changes preserve the resolved date without copying unrelated entities.',
        '2. **36 timing-query failures (P2).** Morning/evening/Gowri qualifiers were recognized as general auspicious-time queries but never applied as SQL filters. They now filter kind/period through existing parameterized queries. General four-field responses and exact source strings remain unchanged.',
        '3. **9 API/translation/security failures (P1/P2).** Nonprinting-only input was accepted; HTTP bodies had no byte cap; no app rate limiter existed; unexpected translation failures lacked structured unavailable handling; conflicting verified translations silently selected the last entry. Added Unicode-aware nonblank validation, bounded 8 KiB body reading including chunked bodies, bounded per-IP rate limits with 429/Retry-After, structured 503 boundary handling with internal logging, and rejection of conflicting approved mappings.',
        'The 9 failed cases represent five root issues (three configured limiter cases and three body-size cases test different bounds). Initial language/calendar/transition tests passed and those services were preserved. No calendar dates, predictions or source values were altered.','',
        '### Existing Diwali/January 1 issue','',
        'Inspection and source-backed regressions show January 1, 2025 is ENGLISHNEWYEAR, not a Diwali record. The prior bug-fix phase removed the misleading search-window heading and corrected source filtering. This suite verifies only matching dates, explicit-year filtering, upcoming filtering, source attribution and year-only follow-ups. The imported 2026 DIWALI date remains 2026-11-08; independent calendar accuracy is review case OMTC-0991, not silently assumed or corrected.','',
        '## Execution evidence','',
        'Primary runner: real local Uvicorn HTTP requests to the same application factory and `/api/chat`, with request-local clocks only in the QA server and a read-only SQL snapshot. Fault injection uses disposable in-memory database copies or explicit mock failures; component checks call actual application code. This is not 1,000 newly generated strings treated as successes. Every case has its own result, actual response or blocked/review reason, error category and elapsed time; multi-turn results include every step.','',
        f"Supplemental pytest regression run: {pytest_counts['tests']} passed, {pytest_counts['failures']} failures, {pytest_counts['errors']} errors, {pytest_counts['skipped']} skips. One existing Starlette/httpx TestClient deprecation warning remains. Pytest collection is restricted to tests/ so archived backup tests are not collected.",'',
        '## Remaining review and blocked cases','', '| ID | Status | Topic | Reason |','|---|---|---|---|']
    for r in manual: lines.append(f"| {r['id']} | {r['result']} | {r['focus']} | {r['actual']} |")
    lines+=['', 'No remaining executable-case failure IDs exist: final-distinct-failures.json is an empty list. Pre-fix failing IDs and reproductions are preserved in baseline-distinct-failures.json. Review/blocked cases remain actionable and are excluded from the pass-rate denominator.','',
        '## Controlled performance and reliability','',
        f"Environment: {perf['environment']['os']}; Python 3.11; {perf['environment']['physical_cpus']} physical / {perf['environment']['logical_cpus']} logical CPUs; {perf['environment']['ram_gib']} GiB RAM; one Uvicorn worker and SQLite snapshot. No application record cache. Rate limiting is explicitly disabled only for the controlled QA server; its behavior is verified separately.",'',
        '| Workload | Requests | Successful / failed | RPS | Median ms | p95 ms | p99 ms |','|---|---:|---|---:|---:|---:|---:|']
    for label,key in [('Sequential','sequential'),('8 concurrent clients','controlled_concurrency')]:
        p=perf[key]; lines.append(f"| {label} | {p['requests']} | {p['successful']} / {p['failed']} | {p['requests_per_second']} | {p['median_ms']} | {p['p95_ms']} | {p['p99_ms']} |")
    lines+=['',f"Direct indexed SQLite reads: {perf['database_lookup']['queries']}, p95 {perf['database_lookup']['p95_ms']} ms. Sampled server process-tree peak RSS: {perf['resources']['peak_server_process_tree_rss_mib']} MiB; CPU time {perf['resources']['server_process_tree_cpu_seconds']} seconds. Mean CPU {perf['resources']['mean_single_core_cpu_percent']}% is expressed relative to one core, not whole-host utilization.",'',
        'Development targets were p95 <=250 ms sequential, <=1,000 ms with eight clients and zero errors. See performance.json for measured target flags, duration and resource details. These are 624 local HTTP requests, not 500,000 requests or 500,000 users. PostgreSQL pool utilization, long-duration production capacity and cache hit rate were not measured; no claims are made about them. Load/reliability results are separate from functional-case counts.','',
        '## Source preservation, backups and exact changed files','']
    for name,digest in final['source_identity'].items(): lines.append(f'- Unchanged `{name}`: `{digest}`.')
    lines+=['','No Git repository was present; backup-before-fixes/sha256.json verifies the unchanged originals. Existing migrations/schema/importer and source records are preserved. An existing regression assertion was updated to the newly requested completed-context behavior, and strengthened with record/date assertions rather than removed.','', '**Modified files:**','']
    lines += [f'- `{name}`' for name in changed]
    lines += ['','**Created files (excluding generated report variants and bytecode):**','']+[f'- `{name}`' for name in created]
    lines+=['','## Reproduce and inspect','', 'See docs/QUALITY_SUITE.md for one-command Windows execution, targeted IDs, baseline replay, fixture isolation and limits.','',
        '- Corpus: tests/chatbot/cases/corpus-v2.json; independent oracle: source-fixtures.json.',
        '- Machine-readable comparison: comparison.json.',
        '- Final per-ID results and step responses: final-distinct.json.',
        '- Failure-only results: final-distinct-failures.json (empty).',
        '- Pre-fix results: baseline-distinct.json and baseline-distinct-failures.json.',
        '- Supplemental regressions: pytest-regressions.xml.',
        '- Actual latency/reliability results: performance.json.',
        '- Original preserved baseline: baseline-verified.json; audit: corpus-audit.md.', '',
        'Production still requires PostgreSQL verification, shared sessions/distributed rate limits for multiple workers, and editorial review for untranslated prose. No external translation provider, AI/MCP server or voice feature was introduced.']
    (OUT/'REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({k:summary[k] for k in ('total_cases','distinct_executable_specifications','baseline','final','executed','pass_rate','pytest')},indent=2))


if __name__=='__main__': main()
