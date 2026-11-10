"""Explicit administrative migration/import command; never invoked by API startup."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from alembic import command
from alembic.config import Config
from calendar_db.settings import make_engine
from calendar_db.importer import import_workbook


def main():
    source=Path(sys.argv[1])
    command.upgrade(Config('alembic.ini'),'head')
    engine=make_engine()
    try:
        report=import_workbook(engine,source)
        print(report['result'])
    finally:
        engine.dispose()


if __name__=='__main__':
    main()
