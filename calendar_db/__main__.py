import argparse
import json
import logging
from pathlib import Path

from .importer import import_workbook
from .settings import make_engine


def main():
    parser = argparse.ArgumentParser(description='Database-only Om Tamil Calendar import and full reconciliation')
    parser.add_argument('workbook', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    engine = make_engine()
    try:
        report = import_workbook(engine, args.workbook)
    except Exception as error:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({'result':'FAILED', 'error_type':type(error).__name__, 'error':str(error)}, indent=2), encoding='utf-8')
        logging.error('Import rejected; see report for details')
        raise SystemExit(1) from None
    finally:
        engine.dispose()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    logging.info('%s: %s', report['result'], report['entity_counts'])


if __name__ == '__main__':
    main()
