# Лабораторная работа: загрузка файлов в PostgreSQL через Apache NiFi

**Среда:** Apache NiFi 2.6.0, PostgreSQL 17, Docker Compose, macOS.

## 1. Задание и архитектура

Необходимо загрузить новые записи из JSON, CSV и XML в PostgreSQL исключительно операциями INSERT, реализовать проверку данных и логирование. В NiFi 2.x вместо ConvertJSONToSQL и PutSQL используется PutDatabaseRecord.

```mermaid
flowchart TD
 A[GetFile] --> B[UpdateAttribute: source metadata]
 B --> C[LogAttribute: RECEIVED]
 C --> D[RouteOnAttribute]
 D -->|csv| E[ConvertRecord CSV]
 D -->|json| F[ConvertRecord JSON]
 D -->|xml| G[ConvertRecord XML]
 E -->|success| H[ValidateRecord]
 F -->|success| H
 G -->|success| H
 H -->|valid| I[SplitJson]
 I -->|split| J[PutDatabaseRecord: INSERT]
 J -->|success| K[LogAttribute: INSERTED]
 D -->|unmatched| L[LogAttribute: ERROR]
 E -->|failure| L
 F -->|failure| L
 G -->|failure| L
 H -->|invalid / failure| L
 I -->|failure| L
 J -->|failure / retry| L
 L --> M[UpdateAttribute: error filename]
 M --> N[PutFile: errors]
```

Сначала рекомендуется собрать ветку JSON и проверить подключение к БД. Затем добавить CSV, XML, валидацию и журналирование. Пример использует отдельную учебную таблицу `public.nifi_students`, чтобы не затронуть существующие таблицы. Для сдачи можно заменить её собственной таблицей, согласовав поля файлов и схемы.

## 2. Docker Compose

NiFi и PostgreSQL работают в отдельных контейнерах в общей сети Compose. Существующий Dockerfile оставляем без изменений:

```dockerfile
FROM postgres:17
RUN apt-get update \
    && apt-get install -y postgresql-plpython3-17 \
    && rm -rf /var/lib/apt/lists/*
```

Полный `docker-compose.yml`:

```yaml
services:
  postgres:
    build: .
    container_name: study-pg
    working_dir: /workspace
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: postgres
      POSTGRES_DB: study
      PGUSER: postgres
      PGDATABASE: study
    ports:
      - "5433:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./:/workspace:ro
      - ./initdb:/docker-entrypoint-initdb.d:ro

  nifi:
    image: apache/nifi:2.6.0
    container_name: nifi
    ports:
      - "127.0.0.1:8443:8443"
    environment:
      SINGLE_USER_CREDENTIALS_USERNAME: "1"
      SINGLE_USER_CREDENTIALS_PASSWORD: "111111111111"
    volumes:
      - ./nifi/input:/data/input
      - ./nifi/drivers:/data/drivers:ro
      - ./nifi/errors:/data/errors
      - nifi_conf:/opt/nifi/nifi-current/conf
    depends_on:
      - postgres

volumes:
  pgdata:
  nifi_conf:
```

Пароль NiFi должен содержать минимум 12 символов. Пример с единицами — исключительно для локальной ЛР; лучше выбрать уникальный пароль. Порт NiFi привязан к localhost. `nifi_conf` сохраняет конфигурацию Flow, но не все репозитории очередей, содержимого и provenance. Не пересоздавай контейнер во время обработки. Не выполняй `docker compose down -v`: это удалит и данные PostgreSQL. Не меняй имя проекта Compose, если требуется использовать прежний том `pgdata`.

Из корня проекта:

```bash
mkdir -p nifi/{input,drivers,errors}
```

Скачай JDBC JAR с https://jdbc.postgresql.org/download/ (например, актуальный драйвер ветки 42.x для Java 8+) и сохрани под именем `nifi/drivers/postgresql.jar`.

```text
project/
├── Dockerfile
├── docker-compose.yml
├── initdb/
└── nifi/
    ├── input/
    ├── drivers/
    │   └── postgresql.jar
    └── errors/
```

```bash
docker compose config -q
docker compose up -d
docker compose ps
docker compose logs -f nifi
```

Если PostgreSQL уже работает как сервис `postgres` этого проекта, можно запустить только NiFi: `docker compose up -d --no-deps nifi`. Ctrl+C прекращает просмотр логов, не останавливая контейнер.

Открой https://localhost:8443/nifi. Логин `1`, пароль `111111111111`. При первом запуске браузер может предупредить о локальном самоподписанном сертификате. Если вход не работает, проверь логи и ранее сохранённую конфигурацию; не удаляй том с БД.

## 3. Таблица и тестовые данные

```bash
docker compose exec postgres psql -U postgres -d study
```

В psql:

```sql
CREATE TABLE IF NOT EXISTS public.nifi_students (
    id integer PRIMARY KEY,
    name varchar(100) NOT NULL,
    age integer NOT NULL CHECK (age > 0)
);
```

Выход: `\q`. Скрипты в `initdb` выполняются при первичной инициализации пустого тома PostgreSQL; для существующей БД таблицу создаём непосредственно через psql.

Подготовь файлы вне `input`, чтобы они не начали обрабатываться раньше времени.

`students.json`:

```json
[
  {"id": 1, "name": "Ivan", "age": 20},
  {"id": 2, "name": "Anna", "age": 21}
]
```

`students.csv` (UTF-8, запятая, первая строка — заголовок):

```csv
id,name,age
3,Alex,20
4,Maria,22
```

`students.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<students>
  <student><id>5</id><name>Peter</name><age>21</age></student>
  <student><id>6</id><name>Kate</name><age>20</age></student>
</students>
```

## 4. Основы интерфейса NiFi

На верхней панели перетащи Processor на холст, выбери тип. Открой Configure двойным щелчком либо контекстным меню. В Properties задаются параметры; в Scheduling — период запуска; в Relationships — автоматическое завершение выходов (Automatically Terminate). Для соединения перетащи стрелку от исходного процессора к целевому и выбери relationship. Все выходы должны быть соединены либо автоматически завершены. Не отмечай auto-terminate для выходов, которые нужны дальше.

FlowFile состоит из содержимого и атрибутов. Соединения являются очередями; через контекстное меню очереди → List queue можно посмотреть содержимое и атрибуты FlowFile. Для отладки запускай процессоры по одному, оставляя следующий остановленным. Controller Services создаются на уровне Process Group (контекстное меню холста → Configure или меню группы → Controller Services). Добавь сервис кнопкой `+`, настрой и включи (Enable).

## 5. Controller Services

### 5.1. DBCPConnectionPool — `Postgres Pool`

| Property | Value |
|---|---|
| Database Connection URL | `jdbc:postgresql://postgres:5432/study` |
| Database Driver Class Name | `org.postgresql.Driver` |
| Database Driver Location(s) | `/data/drivers/postgresql.jar` |
| Database User | `postgres` |
| Password | `postgres` |
| Validation Query | `SELECT 1` |

Внутри сети Docker используется имя сервиса `postgres` и порт 5432. С Mac подключение идёт через localhost:5433. `localhost` внутри NiFi — сам NiFi, а не PostgreSQL. Включение пула не всегда означает, что соединение уже успешно проверено; окончательная проверка — INSERT.

### 5.2. Readers и Writer

Создай четыре сервиса. Остальные параметры оставляй по умолчанию, если нет специальной причины менять их.

| Имя | Тип | Настройки |
|---|---|---|
| CSV Reader | CSVReader | Schema Access Strategy = Infer Schema; CSV Format = Custom Format; Treat First Line as Header = true; Value Separator = `,` |
| JSON Reader | JsonTreeReader | Schema Access Strategy = Infer Schema |
| XML Reader | XMLReader | Schema Access Strategy = Infer Schema; Expect Records as Array = true; Parse XML Attributes = false |
| JSON Writer | JsonRecordSetWriter | Schema Access Strategy = Inherit Record Schema; Schema Write Strategy = Do Not Write Schema; Output Grouping = Array; Pretty Print JSON = true |

XMLReader при `Expect Records as Array = true` рассматривает дочерние элементы корневого элемента как отдельные записи. Здесь это `<student>` внутри `<students>`.

Важно: Infer Schema применяется только для разбора и нормализации, а не как критерий правильности данных. Критерий зададим явно в ValidateRecord. CSV/XML могут представлять числа текстом; валидация ниже допускает преобразуемые типы.

## 6. Процессоры — пошаговая настройка

### 6.1. GetFile

| Property | Value |
|---|---|
| Input Directory | `/data/input` |
| File Filter | `.*` |
| Keep Source File | `false` |
| Recurse Subdirectories | `false` |
| Minimum File Age | `1 sec` |

Scheduling: Run Schedule = `5 sec` (Timer driven). Выход `success` → UpdateAttribute. Исходный файл удаляется из входной папки при получении NiFi, а не после успешной записи в БД. Храни тестовые оригиналы отдельно. Большие файлы сначала копируй во временный файл вне input и перемещай после завершения записи.

### 6.2. UpdateAttribute — Source metadata

В Properties нажми `+` и создай динамические свойства:

| Attribute | Value |
|---|---|
| source.filename | `${filename}` |
| source.id | `${uuid}` |
| source.received | `${now():format('yyyy-MM-dd HH:mm:ss')}` |

`success` → LogAttribute RECEIVED. Атрибуты сохраняются при дальнейших преобразованиях и разбиении.

### 6.3. LogAttribute — RECEIVED

Log Level = `info`, Log Prefix = `RECEIVED`, Log Payload = `false`. Оставь стандартный набор логируемых атрибутов. `success` → RouteOnAttribute.

### 6.4. RouteOnAttribute

Routing Strategy = Route to Property name. Добавь динамические свойства:

| Property | Value |
|---|---|
| csv | `${filename:toLower():endsWith('.csv')}` |
| json | `${filename:toLower():endsWith('.json')}` |
| xml | `${filename:toLower():endsWith('.xml')}` |

Соедини `csv`, `json`, `xml` со своими ConvertRecord; `unmatched` → LogAttribute ERROR. Расширение определяет ветку, а реальное содержимое проверяется на следующем этапе.

### 6.5. ConvertRecord — три экземпляра

| Name | Record Reader | Record Writer |
|---|---|---|
| ConvertRecord CSV | CSV Reader | JSON Writer |
| ConvertRecord JSON | JSON Reader | JSON Writer |
| ConvertRecord XML | XML Reader | JSON Writer |

У каждого `success` → ValidateRecord, `failure` → LogAttribute ERROR. Результат — JSON-массив, даже если исходный файл содержал одну запись. На данном этапе проверь очереди: должны быть плоские объекты с полями id, name, age, а не вложенные `student`.

### 6.6. ValidateRecord — проверка записей (пункт 5)

| Property | Value |
|---|---|
| Record Reader | JSON Reader |
| Record Writer | JSON Writer |
| Schema Access Strategy | Use Schema Text Property (вариант со Schema Text) |
| Schema Text | Avro-схема ниже |
| Allow Extra Fields | false |
| Strict Type Checking | false |
| Force Types From Reader Schema | false |
| Validation Details Attribute Name | `validation.errors` (если доступно) |

```json
{
  "type": "record",
  "name": "Student",
  "fields": [
    {"name": "id", "type": "int"},
    {"name": "name", "type": "string"},
    {"name": "age", "type": "int"}
  ]
}
```

Выходы `valid` → SplitJson, `invalid` и `failure` → LogAttribute ERROR. Схема задаёт обязательные ненулевые поля и типы. Нестрогий режим допускает преобразуемые значения, например строку с числом. Проверка не гарантирует, что значение будет нормализовано в нужный тип на выходе; JDBC/БД также проверяют допустимость. При смешанных данных вывод валидных и невалидных записей может быть разделён. Для диагностики смотри bulletin процессора и DEBUG-лог ValidateRecord.

Дополнительно можно проверять бизнес-ограничения в NiFi посредством ValidateJson **перед** SplitJson (см. раздел 9). Основная схема использует ограничения БД для возраста, длины имени и уникальности id.

### 6.7. SplitJson

JsonPath Expression = `$[*]`.

| Relationship | Destination |
|---|---|
| split | PutDatabaseRecord |
| original | Automatically Terminate |
| failure | LogAttribute ERROR |

Каждый элемент массива становится отдельным FlowFile. Атрибуты `fragment.identifier`, `fragment.index`, `fragment.count` позволяют связать части одной операции разбиения. Исходный массив не отправляем в БД, иначе записи будут вставляться повторно.

### 6.8. PutDatabaseRecord — INSERT

| Property | Value |
|---|---|
| Record Reader | JSON Reader |
| Database Connection Pooling Service | Postgres Pool |
| Database Type | PostgreSQL |
| Statement Type | INSERT |
| Schema Name | public |
| Table Name | nifi_students |
| Translate Field Names | false |
| Unmatched Field Behavior | Fail on Unmatched Fields |
| Unmatched Column Behavior | Fail on Unmatched Columns |

Если есть Catalog Name, оставь пустым. Не выбирай UPSERT, UPDATE или DELETE. Выход `success` → LogAttribute INSERTED; `failure` и `retry` → LogAttribute ERROR. Для ЛР временные сбои сохраняются для ручной диагностики, а не бесконечно повторяются.

Для `{"id":1,"name":"Ivan","age":20}` выполняется эквивалент:

```sql
INSERT INTO public.nifi_students (id, name, age)
VALUES (1, 'Ivan', 20);
```

PutDatabaseRecord формирует SQL с параметрами и выполняет транзакцию для входного FlowFile. После SplitJson одна запись соответствует одному FlowFile, поэтому успешная вставка одной строки не означает успех целого файла. Повторный первичный ключ приводит к ошибке; данные не обновляются.

### 6.9. LogAttribute — INSERTED и ERROR

| Property | INSERTED | ERROR |
|---|---|---|
| Log Level | info | error |
| Log Prefix | INSERTED | ERROR |
| Log Payload | false | false |

У INSERTED автоматически заверши `success`. У ERROR направь `success` на UpdateAttribute Error filename. В логах нужны `source.id`, `source.filename`, `source.received`, `uuid`, `fragment.identifier`, `fragment.index`, `fragment.count`, а при наличии `putdatabaserecord.error`, `validation.errors`. Для ЛР можно логировать все атрибуты; в реальных системах исключай чувствительные данные.

### 6.10. UpdateAttribute — Error filename

Динамическое свойство `filename` = `${uuid}_${filename}`. Выход `success` → PutFile. Это позволяет не перезаписывать ошибочные фрагменты с одинаковыми именами. Исходное имя остаётся в `source.filename`. Учти: после преобразования сохранённый фрагмент может содержать JSON, даже если имя заканчивается на .csv или .xml.

### 6.11. PutFile

| Property | Value |
|---|---|
| Directory | `/data/errors` |
| Conflict Resolution Strategy | fail |
| Create Missing Directories | true |

`success` → Automatically Terminate. `failure` → отдельный LogAttribute ARCHIVE_ERROR (error, Log Payload false), его `success` автоматически заверши. Так ошибка сохранения не образует цикл. Для производственной схемы лучше оставлять такие FlowFile в отдельной очереди для восстановления; для ЛР минимум — явный лог. Файлы в errors не считываются GetFile.

## 7. Итоговая таблица соединений

| Откуда | Relationship | Куда |
|---|---|---|
| GetFile | success | UpdateAttribute Source |
| UpdateAttribute Source | success | LogAttribute RECEIVED |
| LogAttribute RECEIVED | success | RouteOnAttribute |
| RouteOnAttribute | csv / json / xml | соответствующий ConvertRecord |
| RouteOnAttribute | unmatched | LogAttribute ERROR |
| Все ConvertRecord | success | ValidateRecord |
| Все ConvertRecord | failure | LogAttribute ERROR |
| ValidateRecord | valid | SplitJson |
| ValidateRecord | invalid, failure | LogAttribute ERROR |
| SplitJson | split | PutDatabaseRecord |
| SplitJson | original | auto-terminate |
| SplitJson | failure | LogAttribute ERROR |
| PutDatabaseRecord | success | LogAttribute INSERTED |
| PutDatabaseRecord | failure, retry | LogAttribute ERROR |
| LogAttribute INSERTED | success | auto-terminate |
| LogAttribute ERROR | success | UpdateAttribute Error filename |
| UpdateAttribute Error filename | success | PutFile |
| PutFile | success | auto-terminate |
| PutFile | failure | LogAttribute ARCHIVE_ERROR |
| LogAttribute ARCHIVE_ERROR | success | auto-terminate |

## 8. Журналирование загруженных файлов (пункт 4)

Журнал NiFi находится внутри контейнера:

```bash
docker compose exec nifi tail -f /opt/nifi/nifi-current/logs/nifi-app.log
```

Для поиска событий конкретной загрузки:

```bash
docker compose exec nifi grep -F 'students.json' /opt/nifi/nifi-current/logs/nifi-app.log
```

Лог RECEIVED фиксирует получение исходного файла, INSERTED — успешное добавление конкретной записи, ERROR — ошибку формата, валидации или БД. Общий `source.id` связывает все события одного исходного файла; одинаковые имена разных загрузок не мешают идентификации. В меню NiFi → Data Provenance можно найти события по имени файла или UUID, изучить lineage (происхождение и разбиение FlowFile).

**Критерий успешной загрузки всего файла:** все ожидаемые записи вставлены и нет событий ошибки для того же `source.id`. Количество исходных записей можно взять из `record.count` после ConvertRecord (при наличии) и сохранить в дополнительный атрибут `source.record.count` через UpdateAttribute перед ValidateRecord. В базовой схеме итог определяется по журналу и provenance; автоматическое сведение статуса файла не реализовано. `fragment.count` после валидации может отражать только валидное подмножество и поэтому не является универсальным счётчиком исходного файла.

Для автоматизированного итогового статуса можно отправлять события RECEIVED, INSERTED и ERROR в отдельный журнал с source.id, количеством записей и типом события; агрегатор должен учитывать ошибки до разбиения, количество отклонённых записей и завершение всех фрагментов. Это расширение не обязательно для демонстрации базового подхода.

Журналы и история provenance имеют ограниченный срок хранения. Том конфигурации не сохраняет их при удалении контейнера. Если нужно сохранить сам лог на хосте, дополнительно смонтируй именованный том в `/opt/nifi/nifi-current/logs` либо экспортируй файл:

```bash
docker cp nifi:/opt/nifi/nifi-current/logs/nifi-app.log ./nifi/nifi-app.log
```

## 9. Дополнительная проверка бизнес-правил в NiFi

Основной ValidateRecord проверяет поля и типы после нормализации, но не ограничивает возраст и длину имени. Если преподаватель требует проверять эти условия именно в NiFi, добавь ValidateJson после ValidateRecord и до SplitJson. Выход `valid` ValidateRecord направь на ValidateJson, а его `valid` — на SplitJson. `invalid` и `failure` — на LogAttribute ERROR. Выбери режим задания JSON Schema непосредственно в свойствах процессора и вставь:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "array",
  "minItems": 1,
  "items": {
    "type": "object",
    "required": ["id", "name", "age"],
    "additionalProperties": false,
    "properties": {
      "id": {"type": "integer", "minimum": -2147483648, "maximum": 2147483647},
      "name": {"type": "string", "minLength": 1, "maxLength": 100},
      "age": {"type": "integer", "minimum": 1, "maximum": 2147483647}
    }
  }
}
```

Внимание: JSON Schema строго различает числа и строки. Если ConvertRecord выдаёт числа в кавычках для XML/CSV, сначала проверь результат нормализации. При необходимости используй явную Avro-схему в отдельном ConvertRecord после проверки структуры, чтобы привести значения к integer; затем повторно проверь выход. Не заменяй исходную проверку структуры одной лишь конвертацией по фиксированной схеме: она может отбросить лишние поля. ValidateJson отклоняет весь поступивший массив, а не только отдельный неправильный элемент. Для проверки всего исходного массива до выделения валидных записей его можно разместить непосредственно после трёх ConvertRecord (при условии правильных типов в JSON). Уникальность ключей относительно уже существующих строк окончательно проверяет PostgreSQL.

## 10. Проверка работы и демонстрация преподавателю

1. Включи все Controller Services. Проверь отсутствие красных ошибок конфигурации.
2. Запусти процессоры, начиная с конечных обработчиков; GetFile запусти последним.
3. Скопируй три подготовленных файла в `nifi/input/`.
4. Проверь отсутствие накопившихся очередей и сообщения INSERTED.
5. Выполни запрос:

```bash
docker compose exec postgres psql -U postgres -d study -c 'SELECT * FROM public.nifi_students ORDER BY id;'
```

При первом запуске на пустой учебной таблице ожидается:

| id | name | age |
|---:|---|---:|
| 1 | Ivan | 20 |
| 2 | Anna | 21 |
| 3 | Alex | 20 |
| 4 | Maria | 22 |
| 5 | Peter | 21 |
| 6 | Kate | 20 |

Для проверки ошибок подготовь отдельные файлы (используй новые id):

| Имя | Содержимое / условие | Ожидаемый результат |
|---|---|---|
| broken.json | `[{"id":7,` | failure ConvertRecord |
| broken.xml | `<students><student>` | failure ConvertRecord |
| bad.csv | заголовок `id,name,age`, строка `8,Bob,abc` | invalid/failure валидации |
| missing.json | `[{"id":9,"age":20}]` | invalid валидации |
| extra.json | `[{"id":10,"name":"Bob","age":20,"extra":1}]` | invalid валидации |
| duplicate.json | `[{"id":1,"name":"Other","age":30}]` | failure PutDatabaseRecord; существующая строка не меняется |
| negative.json | `[{"id":11,"name":"Bob","age":-5}]` | failure БД либо invalid ValidateJson при его наличии |
| unsupported.txt | произвольный текст | unmatched RouteOnAttribute |

CSV- и XML-парсеры могут допускать некоторые отклонения синтаксиса; тестировать необходимо конкретные входные данные. Для повторной успешной демонстрации используй новые id. Не очищай существующие таблицы проекта. Сохрани скриншоты холста, Controller Services, SELECT и примеры ошибок из logs/errors.

## 11. Диагностика

| Проблема | Что проверить |
|---|---|
| NiFi не запускается | `docker compose logs nifi`, пароль от 12 символов, доступность порта 8443 |
| Не подключается к PostgreSQL | имя сервиса postgres, порт 5432, база study, учётные данные, общая Docker-сеть |
| JDBC driver not found | наличие JAR внутри контейнера по указанному пути |
| Процессор Invalid | обязательные свойства, включённые Controller Services и обработка всех relationships |
| GetFile не забирает файл | путь `/data/input`, права чтения и удаления, расписание, фильтр |
| XML превращается во вложенный объект | Expect Records as Array = true, структура XML |
| SplitJson failure | выход ConvertRecord должен быть массивом, JSONPath `$[*]` |
| Duplicate key | повторная загрузка id; INSERT намеренно не обновляет данные |
| Permission denied при PutFile | права записи в `nifi/errors` внутри контейнера |

Команды:

```bash
docker compose ps
docker compose logs --tail=100 nifi
docker compose exec nifi ls -l /data/drivers /data/input /data/errors
docker compose exec postgres pg_isready -U postgres -d study
docker compose exec nifi id
```

Если проверяешь сетевое подключение из NiFi, можно воспользоваться `getent hosts postgres`, если команда установлена. PostgreSQL должен быть готов принимать соединения; `depends_on` сам по себе гарантирует порядок запуска, но не готовность БД.

## 12. Ограничения и вывод

Реализация соответствует требованию загрузки только новых записей: PutDatabaseRecord использует INSERT, обновления и удаления отсутствуют. Формат определяется по расширению, а содержимое проверяется при разборе и по явной схеме. Ошибочные данные журналируются и по возможности сохраняются отдельно. Успешные вставки отслеживаются по идентификатору исходного файла.

Выбранная по заданию схема с SplitJson не обеспечивает транзакцию на целый исходный файл. При необходимости атомарной загрузки можно проверять весь массив и передавать его непосредственно в PutDatabaseRecord одной транзакцией, но это изменит обязательную схему ЛР. Не заявляй атомарность, exactly-once или автоматический итоговый статус файла для базового варианта.

Инструкция подготовлена по документации компонентов Apache NiFi и с учётом предоставленного Compose. Реальный запуск на твоём компьютере не выполнялся. Таблица nifi_students — учебный пример, поскольку схема твоих существующих таблиц не предоставлена. Некоторые названия свойств могут отличаться в конкретной сборке; сверяй их через Help процессора.

## 13. Официальная документация

- Docker-образ: https://hub.docker.com/r/apache/nifi
- JDBC: https://jdbc.postgresql.org/download/
- Компоненты NiFi: https://nifi.apache.org/components/
- ConvertRecord: https://nifi.apache.org/components/org.apache.nifi.processors.standard.ConvertRecord/
- XMLReader: https://nifi.apache.org/components/org.apache.nifi.xml.XMLReader/
- JsonRecordSetWriter: https://nifi.apache.org/components/org.apache.nifi.json.JsonRecordSetWriter/
- ValidateRecord: https://nifi.apache.org/components/org.apache.nifi.processors.standard.ValidateRecord/
- ValidateJson: https://nifi.apache.org/components/org.apache.nifi.processors.standard.ValidateJson/
- PutDatabaseRecord: https://nifi.apache.org/components/org.apache.nifi.processors.standard.PutDatabaseRecord/
- Docker Compose networking: https://docs.docker.com/compose/how-tos/networking/
