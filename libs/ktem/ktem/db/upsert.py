"""Dialect-aware upserts. Duplicate handling never masks other insert errors."""

from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert


def upsert(conn, table, rows, changes=None):
    if not rows:
        return
    keys = [column.name for column in table.primary_key.columns]
    if conn.dialect.name == "mysql":
        stmt = mysql_insert(table)
        values = changes(stmt.inserted) if changes else [(keys[0], table.c[keys[0]])]
        stmt = stmt.on_duplicate_key_update(values)
    else:
        stmt = sqlite_insert(table)
        stmt = (
            stmt.on_conflict_do_update(
                index_elements=keys, set_=dict(changes(stmt.excluded))
            )
            if changes
            else stmt.on_conflict_do_nothing(index_elements=keys)
        )
    conn.execute(stmt, rows)
