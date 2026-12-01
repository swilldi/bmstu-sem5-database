import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import Integer, Text, case, cast, column, func, literal, select
from sqlalchemy.dialects.postgresql import JSONB

from database import Car, Session, Team

SEASON = 2025
ORIGINAL = Path("cars.json")
MODIFIED = Path("cars.modified.json")


def save(path, rows):
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def export_json():
    with Session() as session:
        rows = session.execute(
            select(
                Car.car_id.label("id"),
                Car.model,
                Car.season_year.label("season"),
                Car.horsepower,
                Team.name.label("team"),
            )
            .join(Team)
            .order_by(Car.car_id)
        ).mappings()
        cars = [dict(row) for row in rows]
    save(ORIGINAL, cars)
    print(f"Экспортировано машин: {len(cars)}")


def document(path):
    return cast(literal(path.read_text(encoding="utf-8"), type_=Text), JSONB)


def elements(doc):
    return func.jsonb_array_elements(doc).table_valued(column("value", JSONB))


# Выбрать модели и команды сезона из JSON-документа.
def task_1(session, path, season):
    cars = elements(document(path))
    car = cars.c.value
    rows = session.execute(
        select(car["model"].astext, car["team"].astext)
        .where(car["season"].as_integer() == season)
    )
    for model, team in rows:
        print(model, team, sep=" | ")


# Обновить мощность первой машины в документе и проверить запись на диске.
def task_2(session, path):
    doc = document(path)
    old_power = cast(func.jsonb_extract_path_text(doc, "0", "horsepower"), Integer)
    new_power = case((old_power < 1500, old_power + 1), else_=1499)
    result = session.execute(
        select(
            func.jsonb_set(doc, ["0", "horsepower"], func.to_jsonb(new_power)),
            old_power,
            new_power,
        ).where(func.jsonb_array_length(doc) > 0)
    ).one_or_none()
    if result is None:
        raise ValueError("Для изменения нужна хотя бы одна машина.")
    updated, before, after = result
    save(MODIFIED, updated)
    saved = read(MODIFIED)[0]
    if saved["horsepower"] != after:
        raise ValueError("Ошибка сохранения мощности.")
    print(f"ID {saved['id']}: {before} → {after} л. с.")


# Найти следующий ID и добавить новую машину в конец JSON-массива.
def task_3(session):
    doc = document(MODIFIED)
    cars = elements(doc)
    next_id = select((func.max(cars.c.value["id"].as_integer()) + 1).label("id")).cte("next_id")
    overrides = func.jsonb_build_object(
        literal("id", Text), next_id.c.id, literal("model", Text),
        func.concat(literal("Lab07-JSON-", Text), next_id.c.id)
    )
    first_car = func.jsonb_extract_path(doc, "0", type_=JSONB)
    added = first_car.concat(overrides)
    updated, new_id, before = session.execute(
        select(doc.concat(func.jsonb_build_array(added)), next_id.c.id, func.jsonb_array_length(doc))
    ).one()
    save(MODIFIED, updated)
    saved = read(MODIFIED)
    if len(saved) != before + 1 or saved[-1]["id"] != new_id:
        raise ValueError("Ошибка добавления машины.")
    print(f"Добавлена машина {new_id}. Записей: {before} → {len(saved)}")


if __name__ == "__main__":
    if not ORIGINAL.exists() and not MODIFIED.exists():
        export_json()
    path = MODIFIED if MODIFIED.exists() else ORIGINAL
    with Session() as session:
        task_1(session, path, SEASON)
        task_2(session, path)
        task_3(session)
