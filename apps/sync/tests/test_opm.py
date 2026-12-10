"""Snow days come from OPM's announcements, latest word per day."""

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from freezing.model.orm import OpmClosure
from freezing.sync.data.opm import OpmSync, closures

# Trimmed from the feed's January 2026 announcements.
RECORDS = [
    {
        "Id": 3182,
        "AppliesTo": "All Federal Government, until further notice",
        "StatusType": "Custom Status Message",
        "Icon": "Alert",
    },
    {
        "Id": 3159,
        "AppliesTo": "January 28, 2026",
        "StatusType": "Open - X hour(s) Delayed Arrival - With Option for "
        "Unscheduled Leave or Unscheduled Telework",
        "Icon": "Alert",
    },
    {
        "Id": 3153,
        "AppliesTo": "January 27, 2026",
        "StatusType": "Office Closure",
        "Icon": "Closed",
    },
    {
        "Id": 3149,
        "AppliesTo": "January 26, 2026",
        "StatusType": "Office Closure",
        "Icon": "Closed",
    },
    {
        "Id": 3001,
        "AppliesTo": "February 20, 2025",
        "StatusType": "Office Closure",
        "Icon": "Closed",
    },
]

SEASON = (date(2026, 1, 1), date(2026, 3, 19))


def test_closed_days_in_season():
    assert sorted(closures(RECORDS, *SEASON)) == [date(2026, 1, 26), date(2026, 1, 27)]


def test_a_later_announcement_reopens_a_day():
    reopened = RECORDS + [
        {
            "Id": 3155,
            "AppliesTo": "January 27, 2026",
            "StatusType": "Open",
            "Icon": "Open",
        }
    ]
    assert sorted(closures(reopened, *SEASON)) == [date(2026, 1, 26)]


def test_order_of_the_feed_does_not_matter():
    assert closures(list(reversed(RECORDS)), *SEASON) == closures(RECORDS, *SEASON)


def test_sync_replaces_the_season():
    response = MagicMock()
    response.json.return_value = RECORDS
    session = MagicMock()
    config = MagicMock()
    config.START_DATE.astimezone.return_value.date.return_value = SEASON[0]
    config.END_DATE.astimezone.return_value.date.return_value = SEASON[1]
    with (
        patch("freezing.sync.data.opm.requests.get", return_value=response),
        patch("freezing.sync.data.opm.meta") as meta,
        patch("freezing.sync.data.opm.config", config),
    ):
        meta.scoped_session.return_value = session
        OpmSync().sync_closures()
    session.query.return_value.delete.assert_called_once()
    added = [c.args[0] for c in session.add.call_args_list]
    assert all(isinstance(c, OpmClosure) for c in added)
    assert sorted(c.day for c in added) == [date(2026, 1, 26), date(2026, 1, 27)]
    session.commit.assert_called_once()


def test_an_unreachable_opm_keeps_what_we_had():
    response = MagicMock()
    response.raise_for_status.side_effect = RuntimeError("503")
    with (
        patch("freezing.sync.data.opm.requests.get", return_value=response),
        patch("freezing.sync.data.opm.meta") as meta,
    ):
        with pytest.raises(RuntimeError):
            OpmSync().sync_closures()
        meta.scoped_session.return_value.query.assert_not_called()
