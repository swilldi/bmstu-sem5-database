-- Задание 5. Цикл «таблица → файл → таблица» (team → json_import → team_copy, проверка EXCEPT)

-- таблица-журнал загруженных файлов
create table if not exists json_import (
    id serial primary key,
    file_name text unique,
    data jsonb
);

-- загрузка teams_array.json одним документом
insert into json_import(file_name, data) values (
    'teams_array.json',
    pg_read_file('/workspace/lab-05/teams_array.json')::jsonb
) on conflict (file_name) do nothing;


-- копия структуры team
create table if not exists team_copy (like team including all);
-- заполнение team_copy из журнала
insert into team_copy 
select * from jsonb_populate_recordset(null::team, (select data from json_import where file_name = 'teams_array.json'));

-- проверка совпадения: 0 строк в обе стороны
(select * from team except select * from team_copy)
union all
(select * from team_copy except select * from team);

-- удаление копии
drop table team_copy;

