"""Immutable schema for migration 0001. Future changes require a new migration."""
import sqlalchemy as sa

metadata = sa.MetaData(naming_convention={
    'ix': 'ix_%(table_name)s_%(column_0_name)s',
    'uq': 'uq_%(table_name)s_%(column_0_name)s',
    'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
    'pk': 'pk_%(table_name)s',
    'ck': 'ck_%(table_name)s_%(constraint_name)s',
})

import_batches = sa.Table('import_batches', metadata,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('source_name', sa.Text, nullable=False),
    sa.Column('source_sha256', sa.String(64), nullable=False),
    sa.Column('rules_version', sa.String(40), nullable=False),
    sa.Column('status', sa.String(16), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True)),
    sa.Column('report', sa.JSON, nullable=False),
    sa.CheckConstraint("status IN ('RUNNING','COMPLETED','FAILED')", name='status'),
    sa.UniqueConstraint('source_sha256', 'rules_version'),
)
source_cells = sa.Table('source_cells', metadata,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('batch_id', sa.ForeignKey('import_batches.id'), nullable=False, index=True),
    sa.Column('worksheet', sa.String(64), nullable=False),
    sa.Column('row_number', sa.Integer, nullable=False),
    sa.Column('column_number', sa.Integer, nullable=False),
    sa.Column('coordinate', sa.String(16), nullable=False),
    sa.Column('header', sa.Text),
    sa.Column('raw_value', sa.JSON(none_as_null=True)),
    sa.Column('excel_type', sa.String(16), nullable=False),
    sa.Column('python_type', sa.String(32), nullable=False),
    sa.Column('number_format', sa.Text, nullable=False),
    sa.UniqueConstraint('batch_id', 'worksheet', 'coordinate'),
    sa.CheckConstraint('row_number > 0 AND column_number > 0', name='positive_coordinates'),
)
calendar_days = sa.Table('calendar_days', metadata,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('batch_id', sa.ForeignKey('import_batches.id'), nullable=False, index=True),
    sa.Column('source_row', sa.Integer, nullable=False),
    sa.Column('date', sa.Date, nullable=False, unique=True),
    sa.Column('serial_number', sa.Integer, nullable=False),
    sa.Column('english_day', sa.Integer, nullable=False),
    sa.Column('english_month_number', sa.Integer, nullable=False),
    sa.Column('english_year', sa.Integer, nullable=False),
    sa.Column('english_month_name', sa.Text, nullable=False),
    sa.Column('tamil_year_name', sa.Text, nullable=False),
    sa.Column('tamil_month', sa.Text, nullable=False),
    sa.Column('tamil_date', sa.Integer, nullable=False),
    sa.Column('weekday', sa.Text, nullable=False),
    sa.UniqueConstraint('batch_id', 'source_row'),
    sa.CheckConstraint('english_month_number BETWEEN 1 AND 12 AND english_day BETWEEN 1 AND 31', name='gregorian_components'),
    sa.CheckConstraint('tamil_date BETWEEN 1 AND 32', name='source_tamil_day_range'),
)


def child(name, *columns, constraints=()):
    return sa.Table(name, metadata,
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('day_id', sa.ForeignKey('calendar_days.id'), nullable=False, index=True),
        *columns, *constraints)


def source_fk(name='source_cell_id'):
    return sa.Column(name, sa.ForeignKey('source_cells.id'), nullable=False, index=True)


panchangam_events = child('panchangam_events',
    sa.Column('kind', sa.String(16), nullable=False),
    sa.Column('sequence', sa.Integer, nullable=False),
    sa.Column('value', sa.Text, nullable=False), source_fk(),
    sa.Column('timing_source_cell_id', sa.ForeignKey('source_cells.id'), index=True),
    sa.Column('timing_value', sa.Text), sa.Column('timing_status', sa.String(16)),
    constraints=(sa.UniqueConstraint('day_id', 'kind', 'sequence'),
        sa.CheckConstraint("kind IN ('NAKSHATRA','TITHI','YOGAM')", name='kind'),
        sa.CheckConstraint('sequence BETWEEN 1 AND 3', name='sequence'),
        sa.CheckConstraint("timing_status IS NULL OR timing_status IN ('MISSING','NO_TIMING','AFTER','FULL_DAY','RAW_TEXT')", name='timing_status'),))
festivals = child('festivals', sa.Column('kind', sa.String(24), nullable=False),
    sa.Column('label', sa.Text, nullable=False), sa.Column('search_key', sa.Text, nullable=False, index=True), source_fk(),
    constraints=(sa.UniqueConstraint('source_cell_id'), sa.CheckConstraint("kind IN ('FESTIVAL_SPECIAL_DAY','IMPORTANT_DAY')", name='kind')))
rasi_palan = child('rasi_palan', sa.Column('rasi_id', sa.Integer, nullable=False, index=True),
    sa.Column('rasi_name', sa.String(24), nullable=False), sa.Column('prediction_text', sa.Text, nullable=False),
    sa.Column('normalized_text', sa.Text, nullable=False), source_fk(),
    constraints=(sa.UniqueConstraint('day_id', 'rasi_id'), sa.CheckConstraint('rasi_id BETWEEN 1 AND 12', name='rasi_order')))
auspicious_timings = child('auspicious_timings', sa.Column('kind', sa.String(16), nullable=False),
    sa.Column('period', sa.String(8), nullable=False), sa.Column('timing_value', sa.Text),
    sa.Column('normalized_marker', sa.Text), sa.Column('status', sa.String(16), nullable=False), source_fk(),
    constraints=(sa.UniqueConstraint('day_id', 'kind', 'period'),
        sa.CheckConstraint("kind IN ('NALLA','GOWRI_NALLA')", name='kind'),
        sa.CheckConstraint("period IN ('MORNING','EVENING')", name='period'),
        sa.CheckConstraint("status IN ('MISSING','NO_TIMING','AFTER','FULL_DAY','RAW_TEXT')", name='status'),
        sa.CheckConstraint("(status IN ('MISSING','NO_TIMING') AND timing_value IS NULL) OR (status IN ('AFTER','FULL_DAY','RAW_TEXT') AND timing_value IS NOT NULL)", name='value_status'),))
daily_observances = child('daily_observances', sa.Column('kind', sa.String(24), nullable=False),
    sa.Column('sequence', sa.Integer, nullable=False), sa.Column('value', sa.Text),
    sa.Column('status', sa.String(16), nullable=False), source_fk(),
    constraints=(sa.UniqueConstraint('day_id', 'kind', 'sequence'),
        sa.CheckConstraint("status IN ('MARKED','UNMARKED','SOURCE_TEXT')", name='status')))


def config_table(name, fields, unique):
    return sa.Table(name, metadata,
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('batch_id', sa.ForeignKey('import_batches.id'), nullable=False, index=True),
        sa.Column('source_row', sa.Integer, nullable=False),
        *[sa.Column(field, sa.Text, nullable=(field != unique)) for field in fields],
        sa.UniqueConstraint('batch_id', unique), sa.UniqueConstraint('batch_id', 'source_row'))


chatbot_intents = config_table('chatbot_intents', ['intent_id', 'intent_name', 'description', 'required_fields', 'data_status', 'notes'], 'intent_id')
query_aliases = sa.Table('query_aliases', metadata,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('batch_id', sa.Integer, nullable=False, index=True),
    sa.Column('source_row', sa.Integer, nullable=False),
    sa.Column('phrase', sa.Text, nullable=False), sa.Column('language', sa.Text, nullable=False),
    sa.Column('intent_id', sa.Text, nullable=False), sa.Column('notes', sa.Text),
    sa.ForeignKeyConstraint(['batch_id', 'intent_id'], ['chatbot_intents.batch_id', 'chatbot_intents.intent_id']),
    sa.UniqueConstraint('batch_id', 'phrase', 'language'), sa.UniqueConstraint('batch_id', 'source_row'))
intent_column_mappings = config_table('intent_column_mappings', ['intent_id', 'excel_columns', 'lookup_strategy', 'required_slots', 'fallback_if_missing'], 'intent_id')
column_mappings = sa.Table('column_mappings', metadata,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('batch_id', sa.ForeignKey('import_batches.id'), nullable=False, index=True),
    sa.Column('source_column', sa.String(16), nullable=False), sa.Column('source_header', sa.Text, nullable=False),
    sa.Column('target_entity', sa.String(64), nullable=False), sa.Column('target_field', sa.Text, nullable=False),
    sa.Column('rule', sa.Text, nullable=False), sa.UniqueConstraint('batch_id', 'source_column'))
data_quality_issues = sa.Table('data_quality_issues', metadata,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('batch_id', sa.ForeignKey('import_batches.id'), nullable=False, index=True),
    sa.Column('source_cell_id', sa.ForeignKey('source_cells.id'), index=True),
    sa.Column('code', sa.String(64), nullable=False), sa.Column('severity', sa.String(16), nullable=False),
    sa.Column('details', sa.JSON, nullable=False))

TABLES = {t.name: t for t in metadata.sorted_tables}
