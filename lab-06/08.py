from database import connect

# Вызов системной функции.

# Выведи «паспорт» базы: version(), current_database(), current_user,
# pg_size_pretty(pg_database_size(current_database())), а также размер каждой
# таблицы через pg_total_relation_size.

with connect() as db:
    resp = db.execute("select version(), current_database(), current_user, pg_size_pretty(pg_database_size(current_database()))")
    res = zip(["version", "db", "user", "size"], *resp)
    for k, v in res:
        print(k, v)
    
    tables = db.execute("""
    select
        c.relname,
        pg_size_pretty(pg_total_relation_size(c.oid::regclass))
    from pg_class as c
    join pg_namespace as n on n.oid = c.relnamespace
    where n.nspname = 'public'
      and c.relkind IN ('r', 'p')
    order by c.relname
""").fetchall()

for table_name, size in tables:
    print(f"{table_name}: {size}")
