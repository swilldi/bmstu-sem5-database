using Lab07.Objects;
using Npgsql;

var cs = Environment.GetEnvironmentVariable("LAB_DB")
         ?? throw new InvalidOperationException("Задай переменную LAB_DB");
await using var ds = NpgsqlDataSource.Create(cs);

var entries = await Loader.LoadEntries(ds);
var drivers = await Loader.LoadDrivers(ds);
var tracks = await Loader.LoadTracks(ds);

Console.WriteLine($"Загружено: {entries.Count} заездов, {drivers.Count} пилотов, {tracks.Count} трасс");

LinqToObjects.Basics(entries);
