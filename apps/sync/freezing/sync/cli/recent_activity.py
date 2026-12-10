import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from stravalib.exc import AccessUnauthorized
from stravalib.model import SummaryActivity

from freezing.common.teams import looks_blank
from freezing.model import meta
from freezing.model.orm import Athlete
from freezing.sync.data import (
    StravaClientForAthlete,
    has_strava_authorization,
    lacks_activity_permission,
)
from freezing.sync.exc import AthleteDeauthorized

from . import BaseCommand

_METERS_PER_MILE = 1609.344

# Strava sends at most this many activities in one page, so a single request
# covers anyone who has not logged more than this in the window.
_PAGE = 200


@dataclass
class Seen:
    activities: int = 0
    rides: int = 0
    miles: float = 0.0
    only_me: int = 0
    followers: int = 0
    trainer_or_manual: int = 0

    def add(self, activity: SummaryActivity) -> None:
        self.activities += 1
        if activity.type not in ("Ride", "EBikeRide"):
            return
        if activity.trainer or activity.manual:
            self.trainer_or_manual += 1
            return
        self.rides += 1
        self.miles += float(activity.distance or 0) / _METERS_PER_MILE
        if activity.private or activity.visibility == "only_me":
            self.only_me += 1
        elif activity.visibility == "followers_only":
            self.followers += 1


class RecentActivityScript(BaseCommand):
    """
    Reports what Strava shows us of each registered rider's recent activity.

    Strava hides "Only Me" activities from riders who connected with the
    public scope, so a rider with nothing at all to show either has not
    been out, or keeps everything private and did not grant private access.
    Riders who did grant it show their private rides in the only-me column.

    A rider who made a new, empty account to register shows it in when the
    account was made: joining the club to register means it no longer looks
    blank.
    """

    name = "recent-activity"

    description = "Report each registered rider's recent rides and miles."

    def build_parser(self):
        parser = super().build_parser()

        parser.add_argument(
            "--days",
            type=int,
            default=30,
            help="How far back to look (default 30).",
        )

        parser.add_argument(
            "--athlete-id",
            type=int,
            nargs="+",
            help="Just these athletes, rather than every registered one.",
            metavar="ID",
        )

        parser.add_argument(
            "--new-days",
            type=int,
            default=90,
            help="Count Strava accounts made in this many days as new (default 90).",
        )

        parser.add_argument(
            "--new-only",
            action="store_true",
            default=False,
            help="Only list riders whose Strava account is new.",
        )

        return parser

    def execute(self, args):
        now = datetime.now(UTC)
        after = now - timedelta(days=args.days)
        new_after = now - timedelta(days=args.new_days)
        out = sys.stdout

        q = (
            meta.scoped_session()
            .query(Athlete)
            .filter(Athlete.registered.is_(True), has_strava_authorization())
            .order_by(Athlete.id)
        )
        if args.athlete_id:
            q = q.filter(Athlete.id.in_(args.athlete_id))

        out.write(
            f"{'athlete':>10}  {'created':10}  {'blank':5}  {'acts':>4}  {'rides':>5}  "
            f"{'miles':>7}  {'only_me':>7}  {'follow':>6}  {'trn/man':>7}  name\n"
        )

        totals: dict[str, int] = {}

        def tally(key: str) -> None:
            totals[key] = totals.get(key, 0) + 1

        for athlete in q.all():
            seen = Seen()
            try:
                client = StravaClientForAthlete(athlete, logger=self.logger)
                strava_athlete = client.get_athlete()
                blank = looks_blank(strava_athlete)
                created = strava_athlete.created_at
                new = created is not None and created >= new_after
                if args.new_only and not new:
                    tally("older account, skipped")
                    continue
                for activity in client.get_activities(after=after, limit=_PAGE):
                    seen.add(activity)
                readable = True
            except AthleteDeauthorized:
                tally("disconnected")
                continue
            except AccessUnauthorized as e:
                if not lacks_activity_permission(e):
                    self.logger.exception(f"Could not read athlete {athlete.id}")
                    tally("failed")
                    continue
                athlete.activity_access = False
                meta.scoped_session().commit()
                readable = False
            except Exception:
                self.logger.exception(f"Could not read athlete {athlete.id}")
                tally("failed")
                continue

            counts = (
                f"{seen.activities:>4}  {seen.rides:>5}  {seen.miles:>7.1f}  "
                f"{seen.only_me:>7}  {seen.followers:>6}  {seen.trainer_or_manual:>7}"
                if readable
                else f"{'no permission to read activities':<49}"
            )
            out.write(
                f"{athlete.id:>10}  {created.date() if created else '?'!s:10}  "
                f"{'yes' if blank else '':5}  {counts}  {athlete.name}\n"
            )
            out.flush()

            group = "new account" if new else "older account"
            if not readable:
                tally(f"{group}: no permission to read activities")
            elif seen.rides and seen.only_me == seen.rides:
                tally(f"{group}: every ride only-me")
            elif seen.rides:
                tally(f"{group}: rides showing")
            elif seen.activities:
                tally(f"{group}: activities but no outdoor rides")
            else:
                tally(f"{group}: nothing visible")

        out.write(
            f"\nActivity in the last {args.days} days; accounts made in the last "
            f"{args.new_days} are new:\n"
        )
        for key in sorted(totals):
            out.write(f"  {totals[key]:>5}  {key}\n")


def main():
    RecentActivityScript().run()


if __name__ == "__main__":
    main()
