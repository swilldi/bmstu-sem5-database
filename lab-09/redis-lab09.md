# ЛР № 9. Redis как кэш для PostgreSQL

**Что будем считать** — сколько заездов завершилось с каждым статусом и сколько кругов в сумме проехали участники в каждой группе. Данные возьмём из `study.public.race_entry`. Из десятков тысяч строк получится всего четыре. Redis будет хранить эти четыре строки под одним ключом.

**Что проверим** — сколько времени Python ждёт один и тот же ответ при прямом запросе в PostgreSQL и при обращении через кэш. Главная проверка на каждом шаге — оба ответа совпадают, в том числе сразу после изменения данных.

[1. Compose](#compose) · [2. Команды Redis](#cli) · [3. Python](#python) · [4. Запрос](#sql) · [5. Кэш](#cache) · [6. Приложение](#app) · [7. Графики](#plots) · [8. Разбор результатов](#results) · [9. Ошибки](#errors)

Все команды терминала ниже запускай **из каталога `DB/lab-09`**. Сначала пройди короткие опыты руками. Затем из четырёх блоков раздела 6 собери `lab09.py`, а из раздела 7 — `plot.py`. Примеры из разделов 1–5 в эти файлы переносить не нужно.

<a id="compose"></a>
## 1. Добавляем Redis в существующий Docker Compose

В [общем docker-compose.yml](../docker-compose.yml) уже есть сервисы `postgres` и `nifi`. Открой этот файл. Внутри `services:` вставь следующий блок **после всего блока `nifi`, перед корневой строкой `volumes:`**. У `redis:` два пробела слева, как у `postgres:`. Второй раздел `services:` создавать не нужно.

```yaml
  redis:
    image: redis:7-alpine
    ports:
      - "127.0.0.1:6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 5
```

- `image` задаёт готовый образ с сервером Redis и клиентом `redis-cli`. Собирать свой Dockerfile для Redis не требуется.
- В записи порта слева направо идут адрес на Mac, порт на Mac и порт внутри контейнера. Привязка к `127.0.0.1` ограничивает публикацию порта этим компьютером. Пример рассчитан на локальную разработку.
- `healthcheck` проверяет, отвечает ли Redis. Это отдельная проверка Docker, к замерам приложения она отношения не имеет.
- Кэш можно заполнить заново из PostgreSQL. Именованный том для него в этом опыте не нужен. Существующие `pgdata` и `nifi_conf` оставь как есть.

Проверь отступы и запусти нужные сервисы. Если PostgreSQL уже работает, достаточно запустить только `redis`.

```bash
docker compose -f ../docker-compose.yml config --services
docker compose -f ../docker-compose.yml up -d postgres redis
docker compose -f ../docker-compose.yml ps postgres redis
docker compose -f ../docker-compose.yml exec redis redis-cli PING
docker compose -f ../docker-compose.yml exec postgres psql -U postgres -d study -c 'SELECT count(*) FROM public.race_entry;'
```

Ожидай `postgres`, `nifi`, `redis` в списке сервисов и `PONG` от Redis. Последняя команда покажет число заездов в PostgreSQL.

> **Если видишь 0, можно продолжать.** При проверке в твоей базе `study` таблица `race_entry` была пустой. В [исходном CSV](../data/race_entry.csv) есть 54 560 записей без заголовка. Код из раздела 6 автоматически загрузит их во временную таблицу PostgreSQL, если исходная таблица пуста. Сбрасывать том `pgdata` или повторно запускать все скрипты инициализации не нужно.

| Откуда подключается программа | PostgreSQL | Redis |
|---|---|---|
| Из твоей `.venv` на Mac | `127.0.0.1:5433` | `127.0.0.1:6379` |
| Из другого сервиса той же сети Compose | `postgres:5432` | `redis:6379` |

Внутри контейнера `localhost` указывает на сам контейнер. На Mac для PostgreSQL важен порт **5433** из строки `5433:5432`. Подробнее в документации [Docker Compose о сетях](https://docs.docker.com/compose/how-tos/networking/) и [Redis о запуске в Docker](https://redis.io/docs/latest/operate/oss_and_stack/install/install-stack/docker/).

<a id="cli"></a>
## 2. Пробуем Redis руками

Redis хранит данные в оперативной памяти и позволяет получать значение по ключу. Ключ можно сравнить с ключом словаря Python. Разница в том, что Redis работает отдельным процессом, к которому могут обращаться разные программы. Даже простой `GET` включает обмен данными с сервером.

Зайди в интерактивный клиент внутри контейнера.

```bash
docker compose -f ../docker-compose.yml exec redis redis-cli
```

Теперь вводи команды по одной **внутри redis-cli**.

```text
PING
SET lab09:demo:count 42 EX 30
GET lab09:demo:count
TYPE lab09:demo:count
TTL lab09:demo:count
DEL lab09:demo:count
GET lab09:demo:count
TTL lab09:demo:count
EXIT
```

| Команда | Что увидишь | Что это значит |
|---|---|---|
| `PING` | `PONG` | Клиент достучался до сервера |
| `SET … 42 EX 30` | `OK` | Записали строку со сроком жизни 30 секунд |
| Первый `GET` | `"42"` | Ключ найден, если ещё не прошло 30 секунд |
| `TYPE` | `string` | Даже число в этом примере записано строкой |
| `TTL` | от 0 до 30 | Осталось столько секунд до истечения срока |
| `DEL` | `1` или `0` | Число удалённых ключей. Ноль возможен, если ключ уже истёк |
| Второй `GET` | `(nil)` | Значения по этому ключу нет |
| Последний `TTL` | `-2` | Ключ отсутствует. У существующего ключа без срока жизни было бы `-1` |

**Мини-опыт.** Повтори `SET` с `EX 3`, подожди четыре секунды и выполни `GET` без `DEL`. Так работает TTL (time to live). Обычный `GET` срок жизни не продлевает. Повторный `SET` без `EX` по умолчанию снимает старое ограничение, поэтому в приложении зададим срок сразу при каждой записи. Справка по [SET](https://redis.io/docs/latest/commands/set/) и [TTL](https://redis.io/docs/latest/commands/ttl/).

Двоеточия в `lab09:demo:count` — соглашение об именовании ключей. Redis воспринимает имя целиком. Для очистки опыта достаточно удалить свой ключ командой `DEL`.

### Как выбрать тип данных

| Тип | Пример для автогонок | Команды |
|---|---|---|
| String | Готовый ответ SQL в виде JSON | `SET`, `GET` |
| Hash | Поля одного гонщика по его ID | `HSET`, `HGET` |
| List | Последние события гонки по порядку | `LPUSH`, `LRANGE` |
| Set | Уникальные участники заезда | `SADD`, `SMEMBERS` |
| Sorted set | Рейтинг гонщиков по очкам | `ZADD`, `ZRANGE` |

Здесь приложение всякий раз читает всю сводку. Поэтому удобно хранить её одной строкой JSON. Одного `GET` хватит на все группы, а одного `DEL` — на сброс всей сводки.

<a id="python"></a>
## 3. Подключаемся из Python

В `lab-09/.venv` уже есть Python 3.9 и пакет `redis`. Он играет роль клиента. Сам сервер запущен в Docker. Добавь драйвер PostgreSQL и библиотеку графиков. Диапазоны версий ниже подобраны под это окружение.

```bash
source .venv/bin/activate
python -m pip install "redis>=5,<8" "psycopg[binary]>=3.2,<3.3" "matplotlib>=3.8,<3.10"
python -c "import redis, psycopg, matplotlib; print(redis.__version__, psycopg.__version__, matplotlib.__version__)"
```

Проверь обмен данными. Выполни блок целиком в терминале.

```bash
python - <<'PY'
import json
import redis

r = redis.Redis(host="127.0.0.1", port=6379, decode_responses=True)
print(r.ping())                         # True
key = "lab09:demo:stats"
rows = [["finished", 2, 120], ["dnf", 1, 8]]
r.set(key, json.dumps(rows), ex=60)
value = r.get(key)
print(type(value), value)               # str и текст JSON
print(json.loads(value) == rows)        # True
r.delete(key)
print(r.get(key))                       # None
r.close()
PY
```

`decode_responses=True` заставляет клиент декодировать байты в строку Python. Дальше `json.loads` превращает строку в список, а `json.dumps` выполняет обратное преобразование. Отсутствующему ключу соответствует `None`. Поэтому проверяем `value is not None`. Даже пустой результат запроса `[]` можно закэшировать. [Руководство по redis-py](https://redis.io/docs/latest/develop/clients/redis-py/).

<a id="sql"></a>
## 4. Строим статистический запрос

Открой psql через Compose.

```bash
docker compose -f ../docker-compose.yml exec postgres psql -U postgres -d study
```

Если в первом разделе получил 0, сначала выполни в psql эти две команды. Они создают таблицу только для текущего подключения. Путь начинается с `/workspace`, потому что сервер читает файл внутри контейнера через уже настроенное в Compose подключение каталога проекта.

```sql
CREATE TEMP TABLE lab09_source (LIKE public.race_entry);
COPY pg_temp.lab09_source FROM '/workspace/data/race_entry.csv' WITH (FORMAT csv, HEADER true);
```

Теперь выполни запрос. Если загрузил CSV, замени в нём `FROM public.race_entry` на `FROM pg_temp.lab09_source`. Для выхода из psql используй `\q`.

```sql
SELECT status,
       COUNT(*) AS entries,
       SUM(laps_completed) AS laps
FROM public.race_entry
GROUP BY status
ORDER BY status;
```

`GROUP BY` собирает заезды с одинаковым статусом. `COUNT(*)` считает записи, `SUM` складывает круги. `ORDER BY` обеспечивает одинаковый порядок строк при сравнении результатов. Вот контрольные значения, рассчитанные по исходному CSV.

| Статус | Заезды | Круги |
|---|---:|---:|
| dnf — сход | 13 269 | 575 843 |
| dns — не стартовал | 955 | 0 |
| dsq — дисквалифицирован | 444 | 56 212 |
| finished — финишировал | 39 892 | 5 131 030 |

**Зачем здесь сумма кругов?** Если увеличить `laps_completed` у одного участника на 1, количество заездов останется прежним. С одним `COUNT(*)` ошибка сброса кэша при таком `UPDATE` была бы незаметна. Теперь её покажет отличие в сумме.

Для эксперимента скопируем из `race_entry` только нужные поля во временную таблицу PostgreSQL. У оригинала есть [составной ключ, внешние ключи и ограничения](../lab-01/define_restrictions.sql). В копии дадим каждой записи простой номер `id`. Так мы сможем менять ровно одну строку и повторять сценарии с одной исходной выборкой. Замеры будут характеризовать запрос к этой копии. У исходной таблицы другая ширина строк и другие индексы.

<a id="cache"></a>
## 5. Кто решает, когда идти в PostgreSQL

Эта схема называется [cache-aside](https://redis.io/docs/latest/develop/use-cases/cache-aside/). Ветку выбирает код Python. Redis не выполняет SQL и сам по себе не узнаёт, что в PostgreSQL поменялись заезды.

```text
Прямой путь    Python ── SELECT в PostgreSQL ──► список строк

Через кэш      Python ── GET в Redis
                          ├─ HIT   есть JSON ──► распаковать и вернуть
                          └─ MISS  ключа нет ──► SELECT в PostgreSQL
                                                 └─► записать JSON в Redis
                                                     и вернуть результат
```

**HIT** — попадание в кэш. Экономим выполнение группировки. **MISS** — промах. Делаем запрос к БД и дополнительно тратим время на `GET`, упаковку JSON и `SET`. Поэтому промах может стоить дороже прямого запроса.

Ключ должен однозначно описывать ответ. Для одного запроса достаточно `lab09:race:by_status:v1`. Если потом добавишь фильтр по году, включи его в ключ, например `lab09:race:by_status:v1:2025`. Иначе два разных запроса получат одну и ту же сводку.

### Почему TTL недостаточно

Представь, что в 0 секунд мы закэшировали 13 269 сходов на пять минут. На 10-й секунде добавили ещё один. PostgreSQL уже вернёт 13 270, а Redis по-прежнему вернёт 13 269. Нужно **инвалидировать кэш** — удалить устаревший ответ.

1. Измени строку в PostgreSQL.
2. Дождись успешной фиксации изменения (`COMMIT`).
3. Удали ключ через `DEL`. Следующее чтение пересчитает сводку и снова заполнит кэш.

Если удалить ключ до фиксации, другой читатель успеет заново положить в Redis старые данные. В опыте все операции выполняет одна программа последовательно. TTL в 300 секунд служит запасным ограничением срока жизни и превышает длительность сценария.

Для общей таблицы с несколькими писателями этого алгоритма самого по себе недостаточно. Внешний клиент может изменить данные в обход приложения, а между фиксацией и `DEL` возможен сбой. В таком случае нужны согласованные действия всех писателей или обработка событий изменений БД. В этой лабораторной проблему изолируем, используя одну сессию и её временную таблицу.

<a id="app"></a>
## 6. Собираем приложение из четырёх частей

Создай в `lab-09` файл **`lab09.py`**. Добавляй в него следующие четыре блока по порядку. В конце получится программа, которая запускает четыре опыта и записывает пары замеров в `results.csv`.

### А. Подключения и подготовка таблицы

```python
import csv
import json
import os
import time
from statistics import mean

import psycopg
import redis

DSN = os.getenv("LAB09_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/study")
REDIS_PORT = int(os.getenv("LAB09_REDIS_PORT", "6379"))
KEY = "lab09:race:by_status:v1"
TTL = 300
DURATION = 60
MODES = ("static", "insert", "delete", "update")

SQL = """
    SELECT status, COUNT(*) AS entries, SUM(laps_completed) AS laps
    FROM pg_temp.lab09_entry
    GROUP BY status
    ORDER BY status
"""


def prepare(pg):
    pg.execute("""
        CREATE TEMP TABLE lab09_entry (
            id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            status text NOT NULL,
            laps_completed integer NOT NULL
        )
    """)
    copied = pg.execute("""
        INSERT INTO pg_temp.lab09_entry (status, laps_completed)
        SELECT status, laps_completed FROM public.race_entry
        ORDER BY race_date, driver_id
    """)
    if copied.rowcount == 0:
        print("Таблица race_entry пуста. Загружаю CSV во временную таблицу.")
        pg.execute("CREATE TEMP TABLE lab09_source (LIKE public.race_entry)")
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
```

В каждом сценарии откроем новое соединение. [Временная таблица PostgreSQL](https://www.postgresql.org/docs/17/sql-createtable.html) существует только в своей сессии и автоматически исчезнет при закрытии соединения. Префикс `pg_temp` в запросах гарантирует, что они обращаются именно к временной таблице. В отдельном окне psql эту копию увидеть нельзя.

`ANALYZE` собирает статистику для планировщика. Копирование, подключение и подготовка базы выполняются до запуска таймера. Не запускай два экземпляра программы одновременно с одним ключом Redis.

### Б. Два способа получить один ответ

```python
def read_pg(pg):
    return [list(row) for row in pg.execute(SQL).fetchall()]


def read_cached(pg, r):
    raw = r.get(KEY)
    if raw is not None:
        return json.loads(raw), "HIT"

    rows = read_pg(pg)
    r.set(KEY, json.dumps(rows), ex=TTL)
    return rows, "MISS"


def timed(func, *args):
    start = time.perf_counter_ns()
    result = func(*args)
    ms = (time.perf_counter_ns() - start) / 1_000_000
    return result, ms
```

Драйвер PostgreSQL обычно возвращает список кортежей. JSON после распаковки даёт список списков. В `read_pg` сразу приводим строки к спискам, чтобы сравнение по `==` проверяло содержимое в одинаковом формате.

`timed(read_pg, pg)` передаёт функцию и её аргумент отдельно, чтобы отсчёт начался **до** вызова. Деление на миллион переводит наносекунды в миллисекунды. Для PostgreSQL включаем получение всех строк. Для кэша учитываем весь путь до готового ответа, в том числе SQL и `SET` при промахе. Если измерить только `r.get`, быстрый ответ «ключа нет» ошибочно попадёт в график как быстрое получение статистики.

### В. Вносим одно изменение и сбрасываем кэш

```python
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
    """,
}


def change(pg, r, mode):
    with pg.transaction():
        result = pg.execute(CHANGES[mode])
        if result.rowcount != 1:
            raise RuntimeError("Ожидалось изменение ровно одной строки")
    r.delete(KEY)
```

Соединение ниже открывается с `autocommit=True`. Это позволяет не держать транзакцию открытой в паузах между чтениями. Блок [pg.transaction()](https://www.psycopg.org/psycopg3/docs/basic/transactions.html) явно объединяет изменение и проверку в транзакцию. При исключении PostgreSQL откатит изменение. При успехе выход из блока фиксирует его, и только затем вызывается `r.delete(KEY)`. Обрати внимание на отступ.

В `insert` к группе `dnf` каждый раз прибавятся один заезд и семь кругов. В `delete` исчезнет одна запись с минимальным оставшимся номером. В `update` число заездов сохранится, общая сумма кругов вырастет на один. Для каждого сценария копия создаётся заново, поэтому в начале `update` строка с `id = 1` снова существует.

### Г. Расписание и запись замеров

В задании есть два периода. Удобно обойтись одним циклом, потому что 10 делится на 5. В момент совпадения событий сначала меняем данные, затем делаем оба чтения. Так сравниваем одно и то же состояние PostgreSQL.

| Секунда | Действие в сценарии `insert` | Прямой путь | Путь через кэш |
|---:|---|---|---|
| 0 | Ключ удалён перед стартом | SQL | MISS, SQL и заполнение |
| 5 | Без изменений | SQL | HIT |
| 10 | INSERT, COMMIT, DEL | SQL | MISS, SQL и заполнение |
| 15 | Без изменений | SQL | HIT |
| 20 | INSERT, COMMIT, DEL | SQL | MISS, SQL и заполнение |

```python
def run(pg, r, mode, writer):
    prepare(pg)
    read_pg(pg)                   # Прогрев SQL вне замеров
    r.delete(KEY)                 # Первый запрос через кэш будет холодным
    direct, cached = [], []
    hits = 0
    start = time.perf_counter()

    for sec in range(0, DURATION + 1, 5):
        deadline = start + sec
        time.sleep(max(0, deadline - time.perf_counter()))
        changed = mode != "static" and sec > 0 and sec % 10 == 0
        if changed:
            change(pg, r, mode)

        elapsed = time.perf_counter() - start
        if (sec // 10) % 2 == 0:
            rows, pg_ms = timed(read_pg, pg)
            (other, state), cache_ms = timed(read_cached, pg, r)
        else:
            (other, state), cache_ms = timed(read_cached, pg, r)
            rows, pg_ms = timed(read_pg, pg)

        if rows != other:
            raise RuntimeError(f"Устаревший ответ в {mode} на {sec} с")

        direct.append(pg_ms)
        cached.append(cache_ms)
        hits += int(state == "HIT")
        writer.writerow([mode, sec, round(elapsed, 3), int(changed),
                         pg_ms, cache_ms, state])
        print(f"{mode:6} {sec:3} с  PG {pg_ms:7.3f} мс  "
              f"кэш {cache_ms:7.3f} мс  {state}", flush=True)

    print(f"{mode} | HIT {hits}/{len(cached)} | "
          f"среднее PG {mean(direct):.3f} мс | "
          f"среднее с кэшем {mean(cached):.3f} мс | "
          f"ускорение {mean(direct) / mean(cached):.2f}x")


def main():
    with redis.Redis(host="127.0.0.1", port=REDIS_PORT,
                     decode_responses=True) as r:
        r.ping()
        with open("results.csv", "w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(["mode", "sec", "elapsed_s", "changed",
                             "pg_ms", "cache_ms", "state"])
            for mode in MODES:
                with psycopg.connect(DSN, autocommit=True) as pg:
                    run(pg, r, mode, writer)
                file.flush()
                r.delete(KEY)


if __name__ == "__main__":
    main()
```

**Как читать цикл**

- `sec` — плановая секунда опыта. `elapsed_s` — фактически прошедшее время к началу пары чтений. Ожидание до `start + sec` предотвращает накопление задержки, которое возникло бы при безусловном `sleep(5)` после каждой пары.
- Условие `sec > 0` оставляет первую точку без изменения. В режиме `static` изменения пропускаются весь опыт.
- Каждые 10 секунд меняем порядок чтений. Так на одних промахах PostgreSQL будет первым, на других — вторым. Это уменьшает влияние прогрева страниц и планов запросов.
- Для проверки свежести прямой ответ сравнивается с результатом через кэш. Прямой вызов `read_pg` сам по себе никогда не заполняет Redis. В точке с MISS SQL действительно выполняется дважды — по одному разу для каждого сравниваемого пути.
- Время записи, инвалидации, пауз, сравнения и вывода в CSV не входит во время чтения. Для анализа полной стоимости системы запись и `DEL` стоило бы измерить отдельно.

### Первый запуск

```bash
python lab09.py
```

Для короткой проверки можно временно задать `DURATION = 15`. За 15 секунд увидишь первый промах, попадание, изменение и повторное попадание. Для графиков верни `60` или увеличь длительность. Одна минута на сценарий — выбор для примера. Интервалы **5 и 10 секунд** заданы в самой работе.

Полный запуск с `DURATION = 60` займёт около четырёх минут. В `results.csv` будет 52 строки данных плюс заголовок. При следующем запуске файл перезапишется. Сохрани его под другим именем, если хочешь сравнить несколько прогонов.

<a id="plots"></a>
## 7. Строим четыре графика по CSV

Создай рядом файл **`plot.py`**. Для каждого сценария строим две линии. По горизонтали откладываем время от старта сценария в секундах, по вертикали — задержку одного чтения в миллисекундах. Крестиком отмечаем промахи, пунктиром — изменения БД. Масштаб по вертикали общий для всех четырёх графиков.

```python
import csv
from statistics import mean

import matplotlib.pyplot as plt

titles = {
    "static": "Без изменений",
    "insert": "Добавление строки",
    "delete": "Удаление строки",
    "update": "Изменение числа кругов",
}

with open("results.csv", encoding="utf-8") as file:
    data = list(csv.DictReader(file))

fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharey=True)
for ax, (mode, title) in zip(axes.flat, titles.items()):
    rows = [row for row in data if row["mode"] == mode]
    x = [float(row["elapsed_s"]) for row in rows]
    pg = [float(row["pg_ms"]) for row in rows]
    cache = [float(row["cache_ms"]) for row in rows]

    for t, row in zip(x, rows):
        if row["changed"] == "1":
            ax.axvline(t, color="0.7", linestyle="--", linewidth=1, zorder=0)

    ax.plot(x, pg, "o-", color="#2356A0", label="PostgreSQL")
    ax.plot(x, cache, "s-", color="#00816D", label="Через кэш")
    misses = [i for i, row in enumerate(rows) if row["state"] == "MISS"]
    ax.scatter([x[i] for i in misses], [cache[i] for i in misses],
               marker="x", color="#B32C13", s=90, linewidths=2,
               label="MISS", zorder=4)
    ax.set(title=title, xlabel="Время от старта, с", ylabel="Время чтения, мс")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.25)

    for state in ("HIT", "MISS"):
        times = [float(r["cache_ms"]) for r in rows if r["state"] == state]
        if times:
            print(f"{mode:6} {state:4}  n={len(times):2}  "
                  f"среднее {mean(times):.3f} мс")

handles, labels = axes[0, 0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False)
fig.text(0.5, 0.02, "Вертикальный пунктир — изменение данных в PostgreSQL",
         ha="center")
fig.tight_layout(rect=(0, 0.05, 1, 0.94))
fig.savefig("timings.png", dpi=180)
```

Запусти скрипт из той же папки, где лежит `results.csv`.

```bash
python plot.py
```

Открой получившийся `timings.png`. Если хочешь поменять оформление, достаточно заново выполнить `plot.py`. Повторять эксперимент для этого не требуется.

<a id="results"></a>
## 8. Как проверить эксперимент и объяснить графики

### Сначала проверь число попаданий

При длительности 60 секунд точки идут от 0 до 60 **включительно**. Для одного сценария получается 13 пар чтений. Изменения идут на секундах 10, 20, 30, 40, 50 и 60. Если ключ не истекает и никто посторонний его не трогает, ожидаются следующие числа.

| Сценарий | Изменений | HIT | MISS | Доля HIT |
|---|---:|---:|---:|---:|
| Без изменений | 0 | 12 | 1 | 92,3 % |
| INSERT | 6 | 6 | 7 | 46,2 % |
| DELETE | 6 | 6 | 7 | 46,2 % |
| UPDATE | 6 | 6 | 7 | 46,2 % |

Первый запрос всегда холодный. В сценариях с записью каждый `DEL` добавляет ещё один промах. Поэтому получается 7 промахов и 6 попаданий. Если исключить первую точку, попаданий будет ровно половина. У трёх сценариев с изменениями одинаковое расписание сброса ключа, поэтому похожая форма графиков естественна.

### Затем сравни время

Для каждого сценария возьми из вывода `lab09.py` средние времена и ускорение, а из `plot.py` — среднее отдельно для HIT и MISS. Общее среднее по кэшу должно включать промахи. Для отчёта можно заполнить такую таблицу своими измерениями.

| Сценарий | PostgreSQL, мс | Через кэш, мс | HIT, мс | MISS, мс | Ускорение, раз |
|---|---:|---:|---:|---:|---:|
| Без изменений | | | | | |
| INSERT | | | | | |
| DELETE | | | | | |
| UPDATE | | | | | |

- **Доля попаданий** = число HIT / число всех обращений через кэш.
- **Среднее время с кэшем** = (число HIT × среднее HIT + число MISS × среднее MISS) / число обращений.
- **Ускорение** = среднее время PostgreSQL / среднее время с кэшем. Значение 1,5 означает ускорение в полтора раза. Значение 0,8 означает, что путь через кэш занял в среднем в 1,25 раза больше времени.

**Пример по короткому проверочному запуску.** В сценарии INSERT длительностью 20 секунд получилось 5 точек. Прямое чтение заняло в среднем 11,062 мс. Было 2 попадания со средним временем 1,657 мс и 3 промаха со средним временем 9,593 мс. Считаем среднее время через кэш и ускорение.

```text
(2 × 1,657 + 3 × 9,593) / 5 ≈ 6,419 мс
11,062 / 6,419 ≈ 1,72 раза
```

Если учесть только попадания, получится `11,062 / 1,657 ≈ 6,68` раза. Это завысило бы выигрыш для всего сценария. Короткий прогон нужен для проверки кода. Для выводов используй свои полные серии замеров.

### Что обсудить на защите

1. **Где выигрыш?** На попадании получаем четыре готовые строки без повторной группировки десятков тысяч записей. PostgreSQL тоже кэширует страницы в памяти. Даже с прогретыми страницами агрегаты нужно вычислять.
2. **Почему видны пики?** Сопоставь точки MISS с пунктирными линиями. После изменения кэш приходится заново заполнять. Первый пик возможен даже без записей из-за пустого ключа на старте.
3. **Почему Redis может проиграть?** Если SQL дешёвый, обмен с отдельным сервером и преобразование JSON могут стоить дороже сэкономленной работы. При частых изменениях растёт доля промахов.
4. **Как доказать актуальность?** Покажи `rows != other` и объясни, почему `SUM` реагирует на `UPDATE`. Для самопроверки в учебной копии кода временно закомментируй только `r.delete(KEY)` внутри `change`. На первом изменении в `insert` должна сработать проверка. Верни строку перед итоговым запуском.
5. **Что именно измерено?** Задержка чтения с точки зрения одного клиента. По этим графикам нельзя судить о пропускной способности под нагрузкой или о скорости самих операций записи.

В отчёте укажи источник строк, размер выборки, параметры опыта, SQL, схему сброса ключа, четыре графика и вывод по фактическим средним. Если использовался CSV, уточни, что PostgreSQL выполнял запрос к временной таблице, заполненной из него до начала замеров.

<a id="errors"></a>
## 9. Если что-то пошло не так

| Симптом | Что проверить |
|---|---|
| `no such service: redis` | Проверь путь `../docker-compose.yml`, отступы и вывод `config --services` |
| Порт 6379 занят | Поменяй публикацию на `127.0.0.1:6380:6379`, повтори `up -d redis`. Для приложения запусти `LAB09_REDIS_PORT=6380 python lab09.py`. В ручном опыте Python тоже поставь 6380 |
| `Connection refused` | Проверь `docker compose -f ../docker-compose.yml ps` и `PING`. Для PostgreSQL на Mac используется 5433 |
| `ModuleNotFoundError` | Проверь `python -c "import sys; print(sys.executable)"`. Путь должен вести в `lab-09/.venv` |
| `COPY` не находит файл | Проверь наличие `../data/race_entry.csv` и монтирование `./:/workspace:ro` у сервиса `postgres` |
| Все чтения дают MISS | Проверь, что TTL больше интервала чтения, ключ одинаковый, а `DEL` не стоит перед каждым `GET` |
| После изменения остался HIT и результаты расходятся | Проверь порядок `COMMIT → DEL → чтение` и имя удаляемого ключа |
| Неясно, что лежит в Redis | Во втором терминале во время замеров выполни `docker compose -f ../docker-compose.yml exec redis redis-cli GET lab09:race:by_status:v1`. В конце сценария программа удаляет ключ |

После работы можно остановить только Redis. Команда не затронет PostgreSQL и NiFi.

```bash
docker compose -f ../docker-compose.yml stop redis
```
