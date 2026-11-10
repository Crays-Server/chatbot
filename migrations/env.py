from alembic import context
from calendar_db.settings import make_engine
from calendar_db.schema_v1 import metadata
from calendar_db.knowledge_schema import metadata as knowledge_metadata

if context.is_offline_mode():
    import os
    context.configure(url=os.environ['DATABASE_URL'], target_metadata=[metadata, knowledge_metadata], literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine()
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=[metadata, knowledge_metadata], render_as_batch=engine.dialect.name == 'sqlite')
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
