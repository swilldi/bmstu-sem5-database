namespace Lab07.Objects;

// один в один со столбцами таблиц
public record RaceEntryRow(
    int DriverId,
    int CarId,
    int TrackId,
    string Status,
    short GridPosition,
    short? FinishPosition,    
    TimeSpan? BestLap,        
    TimeSpan? TotalTime,      
    DateOnly RaceDate,
    short LapsCompleted);

public record DriverRow(
    int DriverId,
    string FullName,
    DateOnly BirthDate,
    string BirthCity,
    string Country,
    string LicenseClass,
    short DebutYear);

public record TrackRow(
    int TrackId,
    string Name,
    string Country,
    decimal LengthKm,
    string TrackType,
    short OpenedYear);
