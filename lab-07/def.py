"""Выгрузка всех таблиц лабораторной в один JSON-файл."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from database import Car, Contract, Driver, RaceEntry, Session, Team, Track
from part2_json import save


def json_value(value):
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, (date, Decimal)):
        return str(value)
    return value


tables = {}
with Session() as session:
    for model in (Driver, Team, Track, Car, Contract, RaceEntry):
        table = model.__table__
        statement = select(model).order_by(*table.primary_key.columns)
        objects = session.scalars(statement)

        rows = []
        for obj in objects:
            row = {}
            for column in table.columns:
                value = getattr(obj, column.key)
                row[column.name] = json_value(value)
            rows.append(row)


        tables[table.name] = rows

save(Path("tables.json"), tables)
