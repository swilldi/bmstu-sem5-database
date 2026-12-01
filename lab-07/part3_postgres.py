from uuid import uuid4

from sqlalchemy import select, text

from database import Car, Session, Team

SEASON = 2025
CAR_CLASS = "formula"


# Однотабличная выборка машин заданного класса по убыванию мощности.
def task_1(session):
    cars = session.scalars(
        select(Car)
        .where(Car.car_class == CAR_CLASS)
        .order_by(Car.horsepower.desc(), Car.car_id)
    ).all()
    for car in cars:
        print(car.model, car.season_year, car.horsepower, sep=" | ")


# Соединить машины с командами и вывести участников выбранного сезона.
def task_2(session):
    rows = session.execute(
        select(Car.model, Car.season_year, Team.name)
        .join(Team)
        .where(Car.season_year == SEASON)
        .order_by(Car.car_id)
    ).all()
    for model, season, team in rows:
        print(model, season, team, sep=" | ")


# Добавить машину, изменить её мощность и удалить в одной транзакции.
def task_3(session):
    team_id = session.scalar(select(Team.team_id).order_by(Team.team_id).limit(1))
    if team_id is None:
        raise ValueError("Для добавления машины нужна команда из первой лабораторной.")
    car = Car(model=f"Lab07-{uuid4().hex}", season_year=SEASON, car_class=CAR_CLASS,
              horsepower=500, weight_kg=800, team_id=team_id)
    session.add(car)
    session.flush()
    session.refresh(car)
    car_id = car.car_id
    print(f"Добавлена машина {car_id}, мощность {car.horsepower}")
    car.horsepower = 550
    session.flush()
    session.refresh(car)
    if car.horsepower != 550:
        raise ValueError("Мощность не обновилась.")
    print(f"Новая мощность машины {car_id}: {car.horsepower}")
    session.delete(car)
    session.flush()
    if session.get(Car, car_id) is not None:
        raise ValueError("Машина осталась в базе.")
    print(f"Удалена машина {car_id}")
    return team_id


# Получить число машин команды одним вызовом хранимой процедуры.
def task_4(session, team_id):
    count = session.execute(text("CALL pr_count_cars_by_team(:team_id, NULL)"),
                       {"team_id": team_id}).scalar_one()
    print(f"Команда {team_id}: {count} машин")


if __name__ == "__main__":
    with Session.begin() as session:
        session.execute(text("""
            CREATE OR REPLACE PROCEDURE pr_count_cars_by_team(IN p_team_id integer, OUT p_car_count integer)
            LANGUAGE sql AS $$
                SELECT count(*)::integer FROM car WHERE team_id = p_team_id;
            $$
        """))
        task_1(session)
        task_2(session)
        team_id = task_3(session)
        task_4(session, team_id)
