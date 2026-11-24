-- Задание 1. Строка таблицы → JSON (объект, свои ключи, массив-кортеж)

\t on
\a

-- трассы целиком объектами
\o 'track_full.json'
select to_jsonb(t) from track t;

-- пилоты объектами со своими ключами
\o 'pilot_part.json'
select jsonb_build_object(
    'id', d.driver_id,
    'name', d.full_name,
    'born', d.birth_date,
    'country', d.country
)
from driver d;

-- трассы массивами [name, country, length_km]
\o 'track_arrray_part.json'
select jsonb_build_array(
    name, country, length_km
)
from track;

\o
