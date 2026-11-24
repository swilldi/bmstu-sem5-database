-- Задание 10. Извлечение фрагмента (->, #>, jsonb_path_query_array)

-- engine целиком и hybrid по пути
select model, specs -> 'engine', specs #> '{engine, hybrid}'
from car;

-- первый и последний пит-стоп заезда
select pit_stops -> 0 first_pit_stop, pit_stops -> -1 as last_pit_stop
from race_entry
where pit_stops != '[]';

-- имена спонсоров с долей > 0.2
select model,
    jsonb_path_query_array(specs, '$.sponsors[*] ? (@.share > 0.2).name') as sponsors
from car;

