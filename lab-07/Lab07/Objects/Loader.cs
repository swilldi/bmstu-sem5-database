using Npgsql;

namespace Lab07.Objects;

public static class Loader
{
    public static async Task<List<RaceEntryRow>> LoadEntries(NpgsqlDataSource ds)
    {
        var list = new List<RaceEntryRow>(60_000);
        await using var cmd = ds.CreateCommand("""
            SELECT driver_id, car_id, track_id, status, grid_position, finish_position,
                   best_lap, total_time, race_date, laps_completed
            FROM race_entry
            """);
        await using var r = await cmd.ExecuteReaderAsync();
        while (await r.ReadAsync())
        {
            list.Add(new RaceEntryRow(
                r.GetInt32(0), r.GetInt32(1), r.GetInt32(2), r.GetString(3),
                r.GetInt16(4),
                r.IsDBNull(5) ? null : r.GetInt16(5),
                r.IsDBNull(6) ? null : r.GetTimeSpan(6),
                r.IsDBNull(7) ? null : r.GetTimeSpan(7),
                r.GetFieldValue<DateOnly>(8),
                r.GetInt16(9)));
        }
        return list;
    }

    public static async Task<List<DriverRow>> LoadDrivers(NpgsqlDataSource ds)
    {
        var list = new List<DriverRow>();
        await using var cmd = ds.CreateCommand("""
            SELECT driver_id, full_name, birth_date, birth_city, country, license_class, debut_year
            FROM driver
            """);
        await using var r = await cmd.ExecuteReaderAsync();
        while (await r.ReadAsync())
            list.Add(new DriverRow(r.GetInt32(0), r.GetString(1), r.GetFieldValue<DateOnly>(2),
                r.GetString(3), r.GetString(4), r.GetString(5), r.GetInt16(6)));
        return list;
    }

    public static async Task<List<TrackRow>> LoadTracks(NpgsqlDataSource ds)
    {
        var list = new List<TrackRow>();
        await using var cmd = ds.CreateCommand(
            "SELECT track_id, name, country, length_km, track_type, opened_year FROM track");
        await using var r = await cmd.ExecuteReaderAsync();
        while (await r.ReadAsync())
            list.Add(new TrackRow(r.GetInt32(0), r.GetString(1), r.GetString(2),
                r.GetDecimal(3), r.GetString(4), r.GetInt16(5)));
        return list;
    }
}
