"""A ride whose photos have no primary must not call the detail sync for ever.

Only the ride's details name the primary photo, so photo sync asks for them
again when it cannot find one. The detail fetch schedules a photo fetch in
return, which is a cycle if the asking is unconditional.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from freezing.model.orm import Ride, RidePhoto
from freezing.sync.data.photos import (
    MAX_FETCHES,
    PhotoSync,
    _schedule_next_fetch,
    schedule_one_more_fetch,
)


def photo(unique_id, caption=""):
    return SimpleNamespace(
        unique_id=unique_id, caption=caption, urls={"1000": f"http://x/{unique_id}"}
    )


@pytest.fixture
def ride():
    r = Ride(1)
    r.detail_fetched = True
    r.photos_fetched = 3
    return r


@pytest.fixture
def sync():
    return PhotoSync()


def write(sync, ride, photos, stored):
    """Run a photo pass with `stored` already in the database."""
    session = MagicMock()
    session.query.return_value.filter_by.return_value = stored
    session.get.return_value = None
    with patch("freezing.sync.data.photos.meta") as meta:
        meta.scoped_session.return_value = session
        sync.write_ride_photos_nonprimary(photos, ride, 1000)


def test_a_new_photo_without_a_primary_asks_for_the_details(sync, ride):
    write(sync, ride, [photo("a")], stored=[])
    assert ride.detail_fetched is False


def test_the_same_photos_again_do_not(sync, ride):
    """The loop: this is the pass that used to ask a second, hundredth time."""
    stored = [RidePhoto(id="a", ride_id=1, primary=False)]
    write(sync, ride, [photo("a")], stored=stored)
    assert ride.detail_fetched is True


def test_a_deleted_photo_still_asks(sync, ride):
    """The primary may have been the one removed, so the answer has changed."""
    stored = [
        RidePhoto(id="a", ride_id=1, primary=False),
        RidePhoto(id="b", ride_id=1, primary=False),
    ]
    write(sync, ride, [photo("a")], stored=stored)
    assert ride.detail_fetched is False


def test_a_known_primary_never_asks(sync, ride):
    stored = [RidePhoto(id="a", ride_id=1, primary=True)]
    write(sync, ride, [photo("a"), photo("b")], stored=stored)
    assert ride.detail_fetched is True


def test_the_cycle_settles(sync, ride):
    """Drive both halves against each other and watch it stop."""
    # Where ride 17399521117 was found: past its budget, details re-armed.
    ride.photos_fetched = MAX_FETCHES
    ride.photos_resync_date = None
    ride.detail_fetched = False
    stored = [RidePhoto(id="a", ride_id=1, primary=False)]

    passes = 0
    while ride.detail_fetched is False or ride.photos_resync_date is not None:
        passes += 1
        assert passes < 10, "the photo and detail syncs are still calling each other"
        if ride.detail_fetched is False:
            # What the detail sync does on its way past.
            ride.detail_fetched = True
            schedule_one_more_fetch(ride)
        if ride.photos_resync_date is not None:
            write(sync, ride, [photo("a")], stored=stored)
            _schedule_next_fetch(ride)

    assert ride.detail_fetched is True
    assert ride.photos_resync_date is None


def test_the_count_stops_where_the_backoff_does(ride):
    """photos_fetched = 18 in production, on a cap of 14."""
    ride.photos_fetched = MAX_FETCHES
    for _ in range(5):
        _schedule_next_fetch(ride)
    assert ride.photos_fetched == MAX_FETCHES


def test_a_photo_another_sync_has_just_added_is_not_added_again(sync, ride):
    """It is not among the ride's photos as our transaction sees them."""
    theirs = RidePhoto(id="a", ride_id=1, primary=True)
    session = MagicMock()
    session.query.return_value.filter_by.return_value = []
    session.get.return_value = theirs
    with patch("freezing.sync.data.photos.meta") as meta:
        meta.scoped_session.return_value = session
        sync.write_ride_photos_nonprimary([photo("a", "#bridge")], ride, 1000)
    assert not session.add.called
    assert theirs.caption == "#bridge"
    assert ride.detail_fetched is True


def test_a_ride_whose_photos_cannot_be_written_backs_off(sync):
    """After a failed flush, the ride cannot be read until a rollback."""
    session = MagicMock()
    broken = []

    class FakeRide:
        photos_fetched = 0
        photos_resync_date = None
        id = 1

        @property
        def athlete(self):
            assert not broken, "read before the rollback"
            return MagicMock()

    def fail(*args):
        broken.append(True)
        raise RuntimeError("Duplicate entry")

    fake = FakeRide()
    session.rollback.side_effect = broken.clear
    session.get.return_value = fake
    session.query.return_value.filter_by.return_value.filter.return_value.filter.return_value = [
        SimpleNamespace(id=1)
    ]
    with (
        patch("freezing.sync.data.photos.meta") as meta,
        patch("freezing.sync.data.photos.StravaClientForAthlete"),
        patch.object(sync, "write_ride_photos_nonprimary", side_effect=fail),
    ):
        meta.scoped_session.return_value = session
        sync.sync_photos()
    assert fake.photos_fetched == 1
    assert fake.photos_resync_date is not None
    assert session.commit.called
