namespace Lab07.Objects;

public static class LinqToObjects
{
    public static void Basics(List<RaceEntryRow> entries)
    {
        var wins = 
            from e in entries
            where e.FinishPosition == 1
            orderby e.RaceDate descending
            select new { e.RaceDate, e.DriverId, e.TotalTime };
        
        var wins2 = entries
            .Where(e => e.FinishPosition == 1)
            .OrderByDescending(e => e.RaceDate)
            .Select(e => new { e.RaceDate, e.DriverId, e.TotalTime });

                

        foreach (var w in wins.Take(5))
            Console.WriteLine($"{w.RaceDate} пилот {w.DriverId} {w.TotalTime:hh\\:mm\\:ss\\.fff}");
    }
}
