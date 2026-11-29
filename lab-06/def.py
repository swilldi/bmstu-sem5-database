from database import *

with connect() as db:
    db.execute("""
    with largest_table as (
    select 
        n.nspname AS table_schema,
        c.relname as table_name, 
        pg_total_relation_size(c.oid) as size_bytes
    from pg_catalog.pg_class c
    join pg_catalog.pg_namespace n on c.relnamespace = n.oid
    where n.nspname = 'public' and c.relkind = 'r'
    order by size_bytes desc, c.relname
    limit 1
    )

    select t.table_name,
        pg_size_pretty(t.size_bytes) AS table_size,
        col.column_name,
        col.data_type
    from largest_table as t
    join information_schema.columns as col 
        on col.table_schema = t.table_schema and col.table_name = t.table_name
    where col.is_nullable = 'YES'
    order by col.ordinal_position;
    """)