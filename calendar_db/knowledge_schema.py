"""Additive knowledge schema, independent of immutable calendar schema v1."""
import sqlalchemy as sa

metadata = sa.MetaData()
documents = sa.Table('knowledge_documents', metadata,
    sa.Column('id', sa.String(36), primary_key=True),
    sa.Column('tenant_id', sa.String(200), nullable=False, index=True),
    sa.Column('owner_id', sa.String(200), nullable=False),
    sa.Column('title', sa.String(300), nullable=False),
    sa.Column('source', sa.String(1000), nullable=False),
    sa.Column('kind', sa.String(30), nullable=False),
    sa.Column('sha256', sa.String(64), nullable=False),
    sa.Column('fingerprint', sa.String(64), nullable=False),
    sa.Column('logical_id', sa.String(36), nullable=False),
    sa.Column('version', sa.Integer, nullable=False),
    sa.Column('allowed_users', sa.JSON, nullable=False),
    sa.Column('allowed_roles', sa.JSON, nullable=False),
    sa.Column('storage_key', sa.String(100), nullable=False),
    sa.Column('status', sa.String(20), nullable=False),
    sa.Column('error_code', sa.String(64)),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint('tenant_id','fingerprint',name='uq_knowledge_fingerprint'),
    sa.UniqueConstraint('tenant_id','logical_id','version',name='uq_knowledge_version'),
    sa.CheckConstraint('version > 0',name='ck_knowledge_version'),
    sa.CheckConstraint("status IN ('PENDING','PROCESSING','EXTRACTED','READY','FAILED','DELETED')",name='ck_knowledge_status'))
chunks = sa.Table('knowledge_chunks', metadata,
    sa.Column('id', sa.String(36), primary_key=True),
    sa.Column('document_id', sa.ForeignKey('knowledge_documents.id'), nullable=False, index=True),
    sa.Column('ordinal', sa.Integer, nullable=False),
    sa.Column('page', sa.Integer),
    sa.Column('section', sa.String(300)),
    sa.Column('text', sa.Text, nullable=False),
    sa.UniqueConstraint('document_id','ordinal',name='uq_knowledge_chunk_ordinal'))
