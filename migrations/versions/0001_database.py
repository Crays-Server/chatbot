"""Initial database schema, including lossless source and provenance tables."""
from alembic import op
from calendar_db.schema_v1 import metadata

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        from calendar_db.postgresql_schema import bootstrap_metadata
        bootstrap_metadata().create_all(bind, checkfirst=False)
    else:
        metadata.create_all(bind, checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
