-- 2. Procedura przebudowująca tabelę faktów z dbo.Trip
CREATE   PROCEDURE dbo.usp_BuildTripAnalytics
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @LoadedAtUtc DATETIME2(6) = CAST(SYSUTCDATETIME() AS DATETIME2(6));

    TRUNCATE TABLE dbo.fact_TripAnalytics;

    INSERT INTO dbo.fact_TripAnalytics (
        DateID,
        MedallionID,
        HackneyLicenseID,
        PickupTimeID,
        DropoffTimeID,
        PickupGeographyID,
        DropoffGeographyID,
        PickupLatitude,
        PickupLongitude,
        PickupLatLong,
        DropoffLatitude,
        DropoffLongitude,
        DropoffLatLong,
        PassengerCount,
        TripDurationSeconds,
        TripDistanceMiles,
        PaymentType,
        FareAmount,
        SurchargeAmount,
        TaxAmount,
        TipAmount,
        TollsAmount,
        RecordedTotalAmount,
        CalculatedTotalAmount,
        ReconciliationDifference,
        IsFinanciallyReconciled,
        AverageSpeedMph,
        RevenuePerMile,
        TipRate,
        _warehouse_loaded_at_utc
    )
    SELECT
        t.DateID,
        t.MedallionID,
        t.HackneyLicenseID,
        t.PickupTimeID,
        t.DropoffTimeID,
        t.PickupGeographyID,
        t.DropoffGeographyID,
        t.PickupLatitude,
        t.PickupLongitude,
        t.PickupLatLong,
        t.DropoffLatitude,
        t.DropoffLongitude,
        t.DropoffLatLong,
        t.PassengerCount,
        t.TripDurationSeconds,
        t.TripDistanceMiles,
        t.PaymentType,
        CAST(t.FareAmount AS DECIMAL(18, 2)) AS FareAmount,
        CAST(t.SurchargeAmount AS DECIMAL(18, 2)) AS SurchargeAmount,
        CAST(t.TaxAmount AS DECIMAL(18, 2)) AS TaxAmount,
        CAST(t.TipAmount AS DECIMAL(18, 2)) AS TipAmount,
        CAST(t.TollsAmount AS DECIMAL(18, 2)) AS TollsAmount,
        CAST(t.TotalAmount AS DECIMAL(18, 2)) AS RecordedTotalAmount,
        CAST(
            t.FareAmount
            + t.SurchargeAmount
            + t.TaxAmount
            + t.TipAmount
            + t.TollsAmount
            AS DECIMAL(18, 2)
        ) AS CalculatedTotalAmount,
        CAST(
            t.TotalAmount
            - (
                t.FareAmount
                + t.SurchargeAmount
                + t.TaxAmount
                + t.TipAmount
                + t.TollsAmount
            )
            AS DECIMAL(18, 2)
        ) AS ReconciliationDifference,
        CASE
            WHEN ABS(
                t.TotalAmount
                - (
                    t.FareAmount
                    + t.SurchargeAmount
                    + t.TaxAmount
                    + t.TipAmount
                    + t.TollsAmount
                )
            ) <= 0.01
            THEN 1
            ELSE 0
        END AS IsFinanciallyReconciled,
        CAST(
            t.TripDistanceMiles
            / NULLIF(CAST(t.TripDurationSeconds AS FLOAT) / 3600.0, 0)
            AS DECIMAL(18, 2)
        ) AS AverageSpeedMph,
        CAST(
            t.TotalAmount / NULLIF(t.TripDistanceMiles, 0)
            AS DECIMAL(18, 2)
        ) AS RevenuePerMile,
        CAST(
            t.TipAmount / NULLIF(t.FareAmount, 0)
            AS DECIMAL(18, 4)
        ) AS TipRate,
        @LoadedAtUtc AS _warehouse_loaded_at_utc
    FROM dbo.Trip AS t;
END;

GO