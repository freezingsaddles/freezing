import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from stravalib.model import SummaryActivity

from freezing.common.teams import looks_blank
from freezing.model import meta
from freezing.model.orm import Athlete
from freezing.sync.data import StravaClientForAthlete, has_strava_authorization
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
            "--blank-only",
            action="store_true",
            default=False,
            help="Only list activity for riders whose Strava account looks blank.",
        )

        return parser

    def execute(self, args):
        after = datetime.now(UTC) - timedelta(days=args.days)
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
            f"{'athlete':>10}  {'blank':5}  {'acts':>4}  {'rides':>5}  "
            f"{'miles':>7}  {'only_me':>7}  {'follow':>6}  {'trn/man':>7}  name\n"
        )

        totals: dict[str, int] = {}

        def tally(key: str) -> None:
            totals[key] = totals.get(key, 0) + 1

        for athlete in q.all():
            try:
                client = StravaClientForAthlete(athlete, logger=self.logger)
                blank = looks_blank(client.get_athlete())
                if args.blank_only and not blank:
                    tally("not blank, skipped")
                    continue
                seen = Seen()
                for activity in client.get_activities(after=after, limit=_PAGE):
                    seen.add(activity)
            except AthleteDeauthorized:
                tally("disconnected")
                continue
            except Exception:
                self.logger.exception(f"Could not read athlete {athlete.id}")
                tally("failed")
                continue

            out.write(
                f"{athlete.id:>10}  {'yes' if blank else '':5}  {seen.activities:>4}  "
                f"{seen.rides:>5}  {seen.miles:>7.1f}  {seen.only_me:>7}  "
                f"{seen.followers:>6}  {seen.trainer_or_manual:>7}  {athlete.name}\n"
            )
            out.flush()

            group = "blank" if blank else "not blank"
            if seen.rides and seen.only_me == seen.rides:
                tally(f"{group}: every ride only-me")
            elif seen.rides:
                tally(f"{group}: rides showing")
            elif seen.activities:
                tally(f"{group}: activities but no outdoor rides")
            else:
                tally(f"{group}: nothing visible")

        out.write(f"\nIn the last {args.days} days:\n")
        for key in sorted(totals):
            out.write(f"  {totals[key]:>5}  {key}\n")


def main():
    RecentActivityScript().run()


if __name__ == "__main__":
    main()
