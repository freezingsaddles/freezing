# Freezing Teams

Assign freezing teams based on individual performance at the start of the competition and in prior
competitions and optionally spatial locality of the team.

## Install scala build tool

[Install sbt](https://www.scala-sbt.org/1.x/docs/Setup.html).

## Run it

Export the registrations from the database, then run the solver on them. Yes, the quotes are sadly
required.

```
mysql-freezing-non-interactive --batch --raw --skip-column-names < registrations.sql > registrations.csv
sbt "run --registrations registrations.csv --zipCodes US.csv --out assignments.csv"
```

This will write out `assignments.csv` with the team assignments, ready to email to the registration
address.

### Prior seasons weighting

Each rider's points per day this season are blended with their points per day over all the prior
seasons they rode, from `athlete_seasons`. Choose the weighting for the prior seasons with
`--priorWeight` (0.33 to weight the prior seasons 33%, this season 67%; the default is 0.5). Riders
with no prior seasons are judged on this season alone.

```
sbt "run --registrations registrations.csv --zipCodes US.csv --priorWeight 0.33 --out assignments.csv"
```

### Zip code weighting

To factor in spatial locality of the team, specify a zip codes file with zip code latitudes and longitutes.
This will take more time to process.

```
sbt "run --registrations registrations.csv --zipCodes US.csv --out assignments.csv --map map.csv"
```

The locality is weighted by the scaled distance; by default 1 mile is treated like 1 point. A map file is
output, suitable for upload to Google My Maps.

### Antagonists

Should some individuals wish to avoid co-teaming, specify an antagonists CSV. 

```
sbt "run --registrations registrations.csv --zipCodes US.csv --antagonists anta.csv --out assignments.csv"
```

## CSV format

The CSVs need headers.

### Registrations

[registrations.sql](registrations.sql) exports them from the database, in registration order:

```
athlete_id,first_name,last_name,email,discord,zip_code,captain,daily_points,prior_daily_points
101,"Chris","Christofferson","chris@example.org","chrisc","12345",yes,41.25,38.7
202,"Kris","Kristey","kris@example.org","","54321",no,0,
```

`daily_points` is this season's points so far over the days so far; `prior_daily_points` is the
points over the days of the prior seasons the rider rode, blank if they rode none. A season's
length is the most days anyone rode in it.

### Zip codes

This should be a CSV with the zip code, latitude and longitude. Take the US TSV from http://download.geonames.org/export/zip/
and make a CSV of it with a header row.

### Antagonists

This should be a CSV with header, with each row containing pairs of athlete ids who do not wish to be on the same
team.

### Assignments

The assignments file will contain team id and athlete id.

```
Team,Strava ID,Name,Discord,Email,Captain
1,101,Chris Christofferson,chrisc,chris@example.org,Yes
1,202,Kris Kristey,,kris@example.org,
```

Team ids are somewhat arbitrarily assigned.
