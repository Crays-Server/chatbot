import os
import sqlalchemy as sa
from sqlalchemy import event


def make_engine(url: str | None = None) -> sa.Engine:
    environment = os.environ.get('APP_ENV', 'development')
    if environment not in ('development', 'test', 'production'):
        raise ValueError('APP_ENV must be development, test, or production.')
    url = url or os.environ.get('DATABASE_URL')
    if not url:
        raise ValueError('DATABASE_URL is required; SQLite is allowed only for development/tests.')
    parsed = sa.engine.make_url(url)
    if environment == 'production' and parsed.get_backend_name() != 'postgresql':
        raise ValueError('Production requires PostgreSQL.')
    if parsed.get_backend_name() not in ('postgresql', 'sqlite'):
        raise ValueError('Only PostgreSQL and development SQLite are supported.')
    options = {'pool_pre_ping': True, 'hide_parameters': True}
    if parsed.get_backend_name() == 'postgresql':
        options.update(pool_size=5, max_overflow=0, pool_timeout=15,
            connect_args={'connect_timeout': 10, 'options':
                (parsed.query.get('options', '') + ' -c statement_timeout=120000 -c lock_timeout=15000').strip()})
    engine = sa.create_engine(url, **options)
    if parsed.get_backend_name() == 'sqlite':
        @event.listens_for(engine, 'connect')
        def configure(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
            connection.execute('PRAGMA busy_timeout=15000')
    return engine
