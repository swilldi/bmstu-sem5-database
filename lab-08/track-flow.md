# Загрузка трасс в PostgreSQL через NiFi

Группа `Track` в Apache NiFi 2.6.0 читает CSV, JSON и XML и вставляет новые записи в `public.track`. PostgreSQL присваивает `track_id` из последовательности. [Экспорт группы для импорта в NiFi](track-flow.json)

## Схема потока

```mermaid
flowchart TD
    A[GetFile] --> B[UpdateAttribute]
    B --> C[LogAttribute · TRACK_RECEIVED]
    C --> D[RouteOnAttribute]
    D -->|CSV| E[ConvertRecord · CSV]
    D -->|JSON| F[ConvertRecord · JSON]
    D -->|XML| G[ConvertRecord · XML]
    E & F & G --> H[SplitJson]
    H --> I[ValidateJson]
    I -->|valid| J[PutDatabaseRecord · INSERT]
    J -->|success| K[LogAttribute · TRACK_INSERTED]
    D -->|unmatched| L[LogAttribute · TRACK_REJECTED]
    E & F & G & H -->|failure| L
    I -->|invalid / failure| L
    J -->|failure / retry| L
    L --> M[UpdateAttribute · имя файла ошибки]
    M --> N[PutFile]
    N -->|failure| O[LogAttribute · TRACK_ARCHIVE_ERROR]
```

`ConvertRecord` приводит входные данные к JSON-массиву, а `SplitJson` с выражением `$[*]` передаёт каждую трассу на отдельную проверку. `ValidateJson` требует пять полей и отклоняет лишние.

| Поле | Проверка |
| --- | --- |
| `name` | Строка |
| `country` | Строка |
| `length_km` | Число от 0,4 до 26 с точностью до сотых |
| `track_type` | Одно из значений `permanent`, `street`, `oval` |
| `opened_year` | Целое число от 1900. PostgreSQL проверяет, что год не позже текущего |

PostgreSQL также проверяет уникальность пары `(name, country)`. При ошибке одной записи другие валидные записи из того же файла могут быть загружены.

## Запуск и проверка

1. Открой NiFi и запусти группу `Track`. Если группа импортирована из JSON на другом экземпляре, задай пароль в сервисе `PostgreSQL` (`DBCPConnectionPool`) и включи сервисы группы.
2. Из папки `lab-08` запусти генератор. Он положит в `../nifi/input/` по одному CSV, JSON и XML с тремя уникальными трассами в каждом. `GetFile` удалит файлы после считывания.

   ```bash
   python3 generate_track.py
   ```

3. Проверь записи в PostgreSQL.

   ```bash
   docker compose -f ../docker-compose.yml exec -T postgres psql -d study \
     -c "SELECT track_id, name, country, length_km, track_type, opened_year FROM public.track ORDER BY track_id;"
   ```

Для проверки отклонения запусти `python3 generate_track.py --with-error`. Помимо трёх корректных файлов появится JSON с длиной трассы 0,1 км, которая ниже допустимого минимума.

Флаг `--all-errors` создаёт десять файлов за один запуск. В режиме `--watch` он сначала выдаёт YAML, затем по одному примеру за интервал. Для отдельного генератора ошибочных данных запусти `python3 generate_track.py --watch --interval 10 --all-errors`.

| Метка в имени | Что проверяет | Примеры |
| --- | --- | --- |
| `_bad-extension` | Выход `unmatched` у `RouteOnAttribute` | Корректный YAML с расширением `.yaml` |
| `_bad-type` | Тип полей | Текст вместо длины и года, дробный год |
| `_bad-format` | Разбор содержимого согласно расширению | Незакрытая кавычка в CSV, CSV под расширением `.json`, незакрытый тег в XML |
| `_bad-data` | Допустимые значения | Длина 0,1 км, неизвестный тип трассы, год 1899 |

Файлы `_bad-extension` отклоняются при маршрутизации, а `_bad-format` — при разборе. Файлы `_bad-type` и `_bad-data` разбираются, затем NiFi отклоняет каждую строку отдельно.

Команда `python3 generate_track.py --watch` создаёт первый файл сразу, затем по умолчанию пишет по одному файлу каждые пять минут, чередуя CSV, JSON и XML. Чтобы сократить интервал до десяти секунд, запусти `python3 generate_track.py --watch --interval 10`. Имя файла содержит UUID, имя таблицы `track`, время формирования в UTC и PID генератора в виде `_pid12345`. При параллельных запусках PID показывает, какой процесс создал файл, а UUID обеспечивает уникальность имени. Чтобы завершить генерацию, нажми Ctrl+C.

Отклонённые файлы и записи появляются в `../nifi/errors/`. В журнале `nifi-app.log` события `TRACK_RECEIVED`, `TRACK_INSERTED` и `TRACK_REJECTED` можно связать по атрибуту `source.id`.

## Хранение потока на хосте

Запускай NiFi из корня репозитория через Docker Compose 2.30 или новее.

```bash
docker compose up -d nifi
```

При первом старте Compose загружает `track-flow.json`, если группы `Track` ещё нет. Для существующего экземпляра NiFi переносит текущий рабочий поток из тома конфигурации в `lab-08/.nifi-state/flow.json.gz`. Дальше NiFi обновляет этот файл при изменениях на холсте и читает его после перезапуска.

При штатной остановке Compose также экспортирует актуальную группу в `lab-08/.nifi-state/track-flow.json`. Для остановки только NiFi выполни команду.

```bash
docker compose stop nifi
```

Экспорт выполняется и при `docker compose down`. При принудительном удалении контейнера предостановочная команда пропускается. При следующем запуске NiFi читает последние записанные на диск изменения из `flow.json.gz`. Файлы в `lab-08/.nifi-state/` исключены из Git.
