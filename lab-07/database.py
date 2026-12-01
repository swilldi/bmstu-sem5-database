import os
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


url = os.getenv("LAB_DB", "postgresql+psycopg://postgres:postgres@localhost:5433/study")
Session = sessionmaker(create_engine(url))
