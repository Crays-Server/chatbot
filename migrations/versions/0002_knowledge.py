"""Add isolated document/version/chunk metadata; calendar tables are unchanged."""
from alembic import op
from calendar_db.knowledge_schema import metadata

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
