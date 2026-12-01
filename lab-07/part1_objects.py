from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from database import Car, Session


# Отобрать машины мощностью от 500 л. с.
def task_1(session):
    print("1. Модель | сезон | мощность")
    cars = session.scalars(
        select(Car)
        .where(Car.horsepower >= 500)
        .order_by(Car.car_id)
    ).all()
    for car in cars:
        print(car.model, car.season_year, car.horsepower, sep=" | ")


# Вычислить мощность на тонну и отсортировать по убыванию, затем по модели.
def task_2(session):
    print("2. Модель | л. с./т")
    ratio = (Car.horsepower * 1000 / Car.weight_kg).label("ratio")
    rows = session.execute(
        select(Car.model, ratio)
        .order_by(ratio.desc(), Car.model.asc())
    )
    for model, power in rows:
        print(f"{model} | {power:.2f}")


# Сгруппировать машины по классу и вычислить среднюю мощность.
def task_3(session):
    print("3. Класс | число машин | средняя мощность")
    count = func.count(Car.car_id)
    rows = session.execute(
        select(Car.car_class, count, func.avg(Car.horsepower))
        .group_by(Car.car_class)
        .order_by(count.desc(), Car.car_class)
    )
    for name, size, average in rows:
        print(f"{name} | {size} | {average:.2f}")


# Соединить машины одной команды, оставив каждую пару один раз.
def task_4(session):
    print("4. Команда | первая машина | вторая машина")
    other = aliased(Car)
    rows = session.execute(
        select(Car.team_id, Car.car_id, Car.model, other.car_id, other.model)
        .join(other, Car.team_id == other.team_id)
        .where(Car.car_id < other.car_id)
        .order_by(Car.car_id, other.car_id)
        .execution_options(yield_per=1000)
    )
    for team, first_id, first_model, second_id, second_model in rows:
        print(f"{team} | {first_id} {first_model} | {second_id} {second_model}")


# Посчитать машины каждой команды.
def task_5(session):
    print("5. Команда | число машин")
    rows = session.execute(
        select(Car.team_id, func.count())
        .group_by(Car.team_id)
        .order_by(Car.team_id)
    )
    for team_id, count in rows:
        print(team_id, count, sep=" | ")


if __name__ == "__main__":
    with Session() as session:
        task_1(session)
        task_2(session)
        task_3(session)
        task_4(session)
        task_5(session)
