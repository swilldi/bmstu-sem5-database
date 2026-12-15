import redis
import psycopg
import json
import time
import csv
from statistics import mean


DSN = "postgresql://postgres:postgres@localhost:5433/study"
REDIS_PORT = 6379
TTL = 300
DURATION = 60
MODES = ("static", )

SQL = """
    SELECT status, COUNT(*) as entries, SUM(laps_completed) as laps
    FROM pg_temp.lab09_entry
    GROUP BY status
    ORDER BY status;
"""
KEY = "lab09:race:by_status:01"

CHANGES = {
    "insert": """
        INSERT INTO pg_temp.lab09_entry (status, laps_completed)
        VALUES ('dnf', 7)
    """,
    "delete": """
        DELETE FROM pg_temp.lab09_entry
        WHERE id = (SELECT MIN(id) FROM pg_temp.lab09_entry)
    """,
    "update": """
        UPDATE pg_temp.lab09_entry SET laps_completed = laps_completed + 1
        WHERE id = 1
    """
}


def prepare(pg: psycopg.Connection):
    pg.execute("""
        CREATE TEMP TABLE lab09_entry (
            id SERIAL PRIMARY KEY,
            status text NOT NULL,
            laps_completed integer NOT NULL
        )
    """)

    copied = pg.execute("""
        INSERT INTO pg_temp.lab09_entry (status, laps_completed)
        SELECT status, laps_completed from public.race_entry
        ORDER BY race_date, driver_id
    """)

    if copied.rowcount == 0:
        print("Таблица race_entry пуста. Загружаем CSV")
        pg.execute("""
            CREATE TEMP TABLE lab09_source (LIKE public.race_entry)
        """)
        pg.execute("""
            COPY pg_temp.lab09_source FROM '/workspace/data/race_entry.csv'
            WITH (FORMAT csv, HEADER true)
        """)
        copied = pg.execute("""
            INSERT INTO pg_temp.lab09_entry (status, laps_completed)
            SELECT status, laps_completed FROM pg_temp.lab09_source
            ORDER BY race_date, driver_id
        """)

    if copied.rowcount < DURATION // 10 + 1:
        raise RuntimeError("Слишком мало заездов для опыта с удалением")

    pg.execute("ANALYZE pg_temp.lab09_entry")



def read_pg(pg: psycopg.Connection):
    return [list(row) for row in pg.execute(SQL).fetchall()]

def read_cached(pg: psycopg.Connection, r: redis.Redis):
    raw = r.get(KEY)
    if raw is not None:
        return json.loads(raw), "HIT"

    rows = read_pg(pg)
    r.set(KEY, json.dumps(rows), ex=TTL)
    return rows, "MISS"

def timed(func, *args):
    start = time.perf_counter_ns()
    result = func(*args)
    end = time.perf_counter_ns()
    ms = (end - start) / 1_000_000
    return result, ms

def change(pg: psycopg.Connection, r: redis.Redis, mode: str):
    with pg.transaction():
        result = pg.execute(CHANGES[mode])
        if result.rowcount != 1:
            raise RuntimeError("Ожидалось изменение ровно одной строки")
    r.delete(KEY)


def run(pg: psycopg.Connection, r: redis.Redis, mode: str, writer):
    prepare(pg)
    pg.execute("""
        INSERT INTO pg_temp.lab09_entry (status, laps_completed)
        SELECT status, laps_completed
        FROM pg_temp.lab09_entry
        CROSS JOIN generate_series(1, 9)
    """)

    read_pg(pg)
    r.delete(KEY)
    direct, cached = [], []
    hits = 0
    start = time.perf_counter()

    for sec in range(0, DURATION + 1, 5):
        deadline = start + sec
        time.sleep(max(0, deadline - time.perf_counter()))
        changed = mode != "static" and sec > 0 and sec % 10 == 0
        if changed:
            change(pg, r, mode)

        read_pg(pg)  

        elapsed = time.perf_counter() - start
        if (sec // 10) % 2 == 0:
            rows, pg_ms = timed(read_pg, pg)
            (other, state), cache_ms = timed(read_cached, pg, r)
        else:
            (other, state), cache_ms = timed(read_cached, pg, r)
            rows, pg_ms = timed(read_pg, pg)

        if rows != other:
            raise RuntimeError(f"устаревший ответ в {mode} на {sec} с")

        direct.append(pg_ms)
        cached.append(cache_ms)
        hits += int(state == "HIT")
        writer.writerow([mode, sec, round(elapsed, 3), int(changed), pg_ms, cache_ms, state])
        print(f"{mode:6} {sec:3} с  PG {pg_ms:7.3f} мс  "
              f"кэш {cache_ms:7.3f} мс  {state}", flush=True)

    print(f"{mode} | HIT {hits}/{len(cached)} | "
          f"среднее PG {mean(direct):.3f} мс | "
          f"среднее с кэшем {mean(cached):.3f} мс | "
          f"ускорение {mean(direct) / mean(cached):.2f}x")


def main():
    with redis.Redis(host="localhost", port=REDIS_PORT, decode_responses=True) as r:
        r.ping()
        with open("results.csv", "w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(["mode", "sec", "elapsed_s", "changed", "pg_ms", "cache_ms", "state"])
            for mode in MODES:
                with psycopg.connect(DSN, autocommit=True) as pg:
                    run(pg, r, mode, writer)
                file.flush()
                r.delete(KEY)

if __name__ == "__main__":
    main()
                        

