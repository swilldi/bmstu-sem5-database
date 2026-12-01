import os
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, SmallInteger, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Team(Base):
    __tablename__ = "team"

    team_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    country: Mapped[str] = mapped_column(Text)
    founded_year: Mapped[int] = mapped_column(SmallInteger)
    is_active: Mapped[bool]
    team_parent_id: Mapped[int | None] = mapped_column(ForeignKey("team.team_id"))


class Car(Base):
    __tablename__ = "car"

    car_id: Mapped[int] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(Text)
    season_year: Mapped[int] = mapped_column(SmallInteger)
    car_class: Mapped[str] = mapped_column(Text)
    horsepower: Mapped[int]
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    team_id: Mapped[int] = mapped_column(ForeignKey("team.team_id"))


class Track(Base):
    __tablename__ = "track"

    track_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    country: Mapped[str] = mapped_column(Text)
    length_km: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    track_type: Mapped[str] = mapped_column(Text)
    opened_year: Mapped[int] = mapped_column(SmallInteger)


class RaceEntry(Base):
    __tablename__ = "race_entry"

    driver_id: Mapped[int] = mapped_column(ForeignKey("driver.driver_id"), primary_key=True)
    car_id: Mapped[int] = mapped_column(ForeignKey("car.car_id"))
    track_id: Mapped[int] = mapped_column(ForeignKey("track.track_id"))

    status: Mapped[str] = mapped_column(Text)
    grid_position: Mapped[int] = mapped_column(SmallInteger)
    finish_position: Mapped[int | None] = mapped_column(SmallInteger)

    best_lap: Mapped[timedelta | None]
    total_time: Mapped[timedelta | None]

    race_date: Mapped[date] = mapped_column(primary_key=True)
    laps_completed: Mapped[int] = mapped_column(SmallInteger)


class Contract(Base):
    __tablename__ = "contract"

    driver_id: Mapped[int] = mapped_column(ForeignKey("driver.driver_id"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.team_id"))

    start_date: Mapped[date] = mapped_column(primary_key=True)
    end_date: Mapped[date | None]


class Driver(Base):
    __tablename__ = "driver"

    driver_id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(Text)
    birth_date: Mapped[date]
    birth_city: Mapped[str] = mapped_column(Text)
    country: Mapped[str] = mapped_column(Text)
    license_class: Mapped[str] = mapped_column(Text)
    debut_year: Mapped[int] = mapped_column(SmallInteger)


url = os.getenv("LAB_DB", "postgresql+psycopg://postgres:postgres@localhost:5433/study")
Session = sessionmaker(create_engine(url))
