from datetime import date, datetime
from typing import Any

import requests

from freezing.model import meta, orm
from freezing.sync.config import config
from freezing.sync.data import BaseSync

# Documented at https://www.opm.gov/developer/documentation/status-history-api/
HISTORY_URL = "https://www.opm.gov/json/operatingstatushistory.json"

# Newest first. A winter's announcements run to a few dozen, so this reaches
# back past the start of any season the sync is running in.
HISTORY_COUNT = 200


def closures(
    records: list[dict[str, Any]], first: date, last: date
) -> dict[date, dict[str, Any]]:
    """Return the closing announcement for each closed day from first to last.

    OPM posts an announcement per change, and may revise a day's status, so a
    day counts only if its latest announcement closes the offices. Announcements
    for a range of days ("until further notice") are not snow days and are
    skipped.
    """
    latest: dict[date, dict[str, Any]] = {}
    for record in records:
        try:
            day = datetime.strptime(record["AppliesTo"].strip(), "%B %d, %Y").date()
        except KeyError, ValueError:
            continue
        if first <= day <= last and record["Id"] > latest.get(day, {"Id": -1})["Id"]:
            latest[day] = record
    return {day: r for day, r in latest.items() if r.get("Icon") == "Closed"}


class OpmSync(BaseSync):
    name = "sync-opm"
    description = "Sync the days OPM closed federal offices."

    def sync_closures(self):
        response = requests.get(
            HISTORY_URL, params={"count": HISTORY_COUNT}, timeout=30
        )
        response.raise_for_status()
        first = config.START_DATE.astimezone(config.TIMEZONE).date()
        last = config.END_DATE.astimezone(config.TIMEZONE).date()
        closed = closures(response.json(), first, last)

        sess = meta.scoped_session()
        sess.query(orm.OpmClosure).delete()
        for day, record in closed.items():
            sess.add(
                orm.OpmClosure(
                    day=day, opm_id=record["Id"], status=record["StatusType"]
                )
            )
        sess.commit()
        self.logger.info(
            "OPM closures this season: %s",
            ", ".join(str(d) for d in sorted(closed)) or "none",
        )
