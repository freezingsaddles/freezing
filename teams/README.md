# Freezing Teams

Assign freezing teams whose points should come out even at the end of the season, with each team's
riders living near their captain.

Most of how teams finish can't be predicted: riders fade, get hurt or drop out, and in past seasons
teams balanced to within a couple of percent in January still finished around 10% apart. So the
solver treats points as a constraint rather than the goal. Every team's predicted points must be
within a tolerance of the target, 2% by default, and within that it keeps riders near their
captains and splits up last season's teammates. Antagonists never share a team, couples are never
split, and riders with no points yet are spread evenly.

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
`--priorWeight`; the default, 0.25, predicted final points best in 2022 to 2026. Riders with no prior
seasons are judged on this season alone.

### Points tolerance

`--tolerance` sets how far a team's predicted points may stray from the target, as a fraction; the
default is 0.02. Tighter costs locality and buys little, since the prediction itself is only so good.

### Zip codes

The zip codes file places riders, so the solver can keep them near their captains. Without one it
only balances the points. `--map` writes a map file, suitable for upload to Google My Maps.

```
sbt "run --registrations registrations.csv --zipCodes US.csv --out assignments.csv --map map.csv"
```

### Radius and reunions

Riders within `--radius` miles of their captain, 2 by default, are all as near as each other, so
teams mix within that distance rather than packing in the nearest neighbours. Beyond it, each mile
counts against the team.

Each pair of riders who rode for the same competition team last season costs the team `--reunion`
miles, 25 by default. Raise it to split old teams further apart; 0 ignores last season.

### Antagonists and couples

Should some individuals wish to avoid co-teaming, specify an antagonists CSV; should some wish to be
on the same team, a couples CSV.

```
sbt "run --registrations registrations.csv --zipCodes US.csv --antagonists antagonists.csv --couples couples.csv --out assignments.csv"
```

### Another assignment

The search is random but seeded, by default with the year, so a run gives the same assignment every
time that year and a different one the next. Another `--seed` gives another assignment that is just
as good. `--iterations` sets how long it searches, a million
exchanges by default, which takes a few seconds.

## CSV format

The CSVs need headers.

### Registrations

[registrations.sql](registrations.sql) exports them from the database, in registration order:

```
athlete_id,first_name,last_name,email,discord,zip_code,captain,daily_points,prior_daily_points,prior_team
101,"Chris","Christofferson","chris@example.org","chrisc","12345",yes,41.25,38.7,1343049
202,"Kris","Kristey","kris@example.org","","54321",no,0,,
```

`daily_points` is this season's points so far over the days so far; `prior_daily_points` is the
points over the days of the prior seasons the rider rode, blank if they rode none. A season's
length is the most days anyone rode in it. `prior_team` is the competition team the rider rode for
last season, blank if none.

### Zip codes

This should be a CSV with the zip code, latitude and longitude. Take the US TSV from http://download.geonames.org/export/zip/
and make a CSV of it with a header row.

### Antagonists

This should be a CSV with header, with each row containing pairs of athlete ids who do not wish to be on the same
team.

### Couples

This should be a CSV with header, with each row containing the athlete ids, two or more, who wish to
be on the same team.

### Assignments

The assignments file will contain team id and athlete id.

```
Team,Strava ID,Name,Discord,Email,Captain
1,101,Chris Christofferson,chrisc,chris@example.org,Yes
1,202,Kris Kristey,,kris@example.org,
```

Team ids are somewhat arbitrarily assigned.
