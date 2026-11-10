import pytest

from calendar_db.settings import make_engine


@pytest.mark.parametrize('environment', ['Production', 'prod', '', 'staging'])
def test_invalid_environment_is_rejected(monkeypatch, environment):
    monkeypatch.setenv('APP_ENV', environment)
    with pytest.raises(ValueError, match='APP_ENV'):
        make_engine('sqlite:///:memory:')


def test_parameters_hidden_and_sqlite_foreign_keys(monkeypatch):
    monkeypatch.setenv('APP_ENV', 'test')
    engine = make_engine('sqlite:///:memory:')
    try:
        assert engine.hide_parameters
        with engine.connect() as connection:
            assert connection.exec_driver_sql('PRAGMA foreign_keys').scalar() == 1
    finally:
        engine.dispose()
