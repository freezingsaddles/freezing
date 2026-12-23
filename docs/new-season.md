# Starting a new season

The production database is emptied at the start of each season. One script
does most of it, from the backup to a site ready for registrations.

## Steps

* Ensure that someone creates a new Strava main group. Usually the person running the sign-up process does this. [Search for "Freezing"](https://www.strava.com/clubs/search?utf8=%E2%9C%93&text=freezing&location=&%5Bcountry%5D=&%5Bstate%5D=&%5Bcity%5D=&%5Blat_lng%5D=&sport_type=cycling&club_type=all) and you may be surprised to see it has already been created!
* Get the numeric club ID from the URL of the Strava *Recent Activity* page for the club.
* Once the season is over, SSH to the production server and run, with that id:

```bash
/opt/compose/bin/new-season 1234567
```

It says what it is about to do and asks before doing any of it:

* backs up the database and `.env` into `~/backups`
* files each athlete's results in `athlete_seasons`, where their profile page
  shows them in the years to come
* deauthorizes last season's athletes, so Strava stops sending their webhook
  events
* stops Freezebot, so it doesn't read the emptied `ride_photos` as photos to
  take down from Discord
* empties the season's tables with
  [year-start.sql](../deploy/sql/year-start.sql) and adds the main club to
  `teams`
* moves `START_DATE`, `REGISTRATION_DATE` and `COMPETITION_TITLE` on a year,
  sets `MAIN_TEAM`, clears `END_DATE`, and drops the old `TEAMS` and
  `OBSERVER_TEAMS`
* clears the activity and weather caches, and starts everything again

It connects to the database as the `mysql-freezing` aliases do, when
`MYSQL_ROOT_USER`, `MYSQL_ROOT_PASSWORD` and `MYSQL_HOST` are set, and as the
application otherwise. It refuses to run before `END_DATE`, because
deauthorizing would disconnect a live competition.

If it stops partway, run it again: once the rides are gone it skips the
archiving and the deauthorizing. If it stops after moving `.env` on, it
refuses to run again, so finish what it hadn't done by hand. Check the
comments in `.env` too, which it leaves alone.

## Teams

* The competition's teams come from the team allocation that the organizers
  email to the registration address, and from the captains linking their clubs
  on the site; see [the registration receiver](../infra/README.md#the-team-allocation).
  Nothing goes in `.env` for them.
* Nor do club leaderboards (ringer teams): a registered rider adds the club
  from their profile, at `/my/clubs`. To link its leaderboard from the header,
  add `url: /pointless/club/<id>` to `leaderboards/pointless.yml`. To take one
  away, delete its row from `teams`. The rollover empties `teams`, so clubs are
  added afresh each season.
* Riders only in the main club drop off the leaderboards by themselves once
  the allocation names riders beyond the captains.

## Past seasons from backups

Seasons that ended before `athlete_seasons` existed can be filed from their
backups. [archive-backup.sh](../packages/model/bin/archive-backup.sh)
restores a dump into a throwaway MySQL container, works around what keeps each
old dump from loading into a fresh server, and prints the SQL to load into
production:

```bash
packages/model/bin/archive-backup.sh ~/backups/freezing-2024-11-24.sql.xz > season-2024.sql
mysql freezing < season-2024.sql
```
