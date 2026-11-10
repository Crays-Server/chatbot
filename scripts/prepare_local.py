"""Prepare a missing local database only; never migrate/replace an existing file."""
import os
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from alembic import command
from alembic.config import Config
from calendar_db.settings import make_engine
from calendar_db.importer import import_workbook


def main():
    target=ROOT/'calendar.local.db'
    if target.exists():
        print('Existing calendar.local.db retained unchanged')
        return
    temporary=ROOT/'.tmp'/('bootstrap-'+uuid.uuid4().hex+'.db')
    temporary.parent.mkdir(exist_ok=True)
    os.environ['APP_ENV']='development'
    os.environ['DATABASE_URL']='sqlite:///'+temporary.as_posix()
    engine=None
    try:
        command.upgrade(Config(str(ROOT/'alembic.ini')),'head')
        engine=make_engine()
        report=import_workbook(engine,ROOT/'CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx')
        engine.dispose()
        # Same-filesystem atomic create: an existing user target is never overwritten.
        os.link(temporary,target)
        print('Prepared new local database:',report['result'])
    finally:
        if engine:
            engine.dispose()
        temporary.unlink(missing_ok=True)


if __name__=='__main__':
    main()
