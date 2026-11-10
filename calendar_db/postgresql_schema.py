"""PostgreSQL bootstrap compatibility without mutating the frozen v1 metadata."""
import sqlalchemy as sa

from .schema_v1 import metadata


def bootstrap_metadata():
    copied = sa.MetaData()
    for table in metadata.sorted_tables:
        table.to_metadata(copied)
    for table in copied.tables.values():
        for constraint in table.constraints:
            if isinstance(constraint, sa.UniqueConstraint):
                # v1 names use the first column only. PostgreSQL backs UNIQUE
                # constraints with schema-wide index names, so duplicates fail.
                columns = '_'.join(column.name for column in constraint.columns)
                constraint.name = sa.sql.elements.conv(f'uq_{table.name}_{columns}')
    return copied
