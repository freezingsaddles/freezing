from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from freezing.sync.data.activity import ActivitySync


@pytest.fixture
def activity_sync():
    return ActivitySync()


@pytest.fixture
def detailed_activity():
    """Return a lightweight DetailedActivity-like object with required attributes."""
    from stravalib.model import Distance, Velocity

    class DummyActivity(SimpleNamespace):
        pass

    activity = DummyActivity()
    activity.id = 123
    activity.name = "Test Activity"
    activity.private = False
    activity.photo_count = 1
    activity.total_photo_count = 1
    activity.start_date_local = datetime.now()
    activity.start_date = datetime.now(UTC)
    activity.distance = Distance(1000.0)
    activity.average_speed = Velocity(10.0)
    activity.average_temp = 99
    activity.max_speed = Velocity(20.0)
    activity.elapsed_time = timedelta(hours=1)
    activity.moving_time = timedelta(hours=1)
    activity.location_city = "Test City"
    activity.location_state = "Test State"
    activity.commute = False
    activity.sport_type = None
    activity.visibility = "everyone"
    activity.total_elevation_gain = Distance(100.0)

    # Provide a timezone-like object matching production access pattern
    class _TZ:
        def timezone(self):
            return ZoneInfo("UTC")

    activity.timezone = _TZ()
    # Photos container with primary attribute
    activity.photos = SimpleNamespace(primary=None)
    activity.segment_efforts = []
    return activity


@pytest.fixture
def ride():
    class DummyRide(SimpleNamespace):
        pass

    r = DummyRide()
    r.id = 999
    r.resync_count = 0
    r.photos_fetched = None
    r.track_fetched = None
    r.athlete = SimpleNamespace(name="Test Athlete")
    return r


def test_update_ride_basic(activity_sync, detailed_activity, ride):
    session = MagicMock()
    with patch("freezing.sync.data.activity.meta.scoped_session", return_value=session):
        activity_sync.update_ride_basic(detailed_activity, ride)
        assert ride.name == detailed_activity.name
        assert ride.private == detailed_activity.private
        assert ride.start_date == detailed_activity.start_date.replace(tzinfo=None)
        assert ride.local_start_date == detailed_activity.start_date_local
        # Use approximate comparisons for float values from unit conversions
        assert ride.distance == pytest.approx(0.621, rel=1e-3)  # 1000m to miles
        assert ride.average_speed == pytest.approx(22.369, rel=1e-3)  # 10 m/s to mph
        assert ride.maximum_speed == pytest.approx(44.738, rel=1e-3)  # 20 m/s to mph
        assert ride.average_temp == 210  # 99 C to F
        assert ride.elapsed_time == detailed_activity.elapsed_time.total_seconds()
        assert ride.moving_time == detailed_activity.moving_time.total_seconds()
        assert ride.location == "Test City, Test State"
        assert ride.commute == detailed_activity.commute
        assert ride.ride_type == detailed_activity.sport_type
        assert ride.visibility == detailed_activity.visibility
        assert ride.elevation_gain == pytest.approx(328.084, rel=1e-3)  # 100m to feet
        assert ride.timezone == detailed_activity.timezone.timezone().key


def test_write_ride_efforts(activity_sync, detailed_activity, ride):
    session = MagicMock()
    detailed_activity.segment_efforts = [
        SimpleNamespace(
            id=1,
            elapsed_time=timedelta(seconds=300),
            segment=SimpleNamespace(name="Segment 1", id=1),
            achievements=[],
        ),
        SimpleNamespace(
            id=2,
            elapsed_time=timedelta(seconds=600),
            segment=SimpleNamespace(name="Segment 2", id=2),
            achievements=[],
        ),
    ]
    with patch("freezing.sync.data.activity.meta.scoped_session", return_value=session):
        activity_sync.write_ride_efforts(detailed_activity, ride)
        assert session.add.call_count == 2
        assert session.flush.call_count == 2
        assert session.merge.call_count == 2


def test_write_ride_efforts_records_segments_once(
    activity_sync, detailed_activity, ride
):
    session = MagicMock()
    hill = SimpleNamespace(
        name="Hill",
        id=7,
        distance=804.672,
        average_grade=6.5,
        maximum_grade=11.0,
        elevation_high=60.0,
        elevation_low=30.0,
        climb_category=0,
    )
    detailed_activity.segment_efforts = [
        SimpleNamespace(
            id=n,
            elapsed_time=timedelta(seconds=90),
            segment=hill,
            achievements=[],
            start_index=100 * n,
            end_index=100 * n + 50,
        )
        for n in (1, 2, 3)
    ]
    with patch("freezing.sync.data.activity.meta.scoped_session", return_value=session):
        activity_sync.write_ride_efforts(detailed_activity, ride)
    (segment,) = [c.args[0] for c in session.merge.call_args_list]
    assert (segment.id, segment.name) == (7, "Hill")
    assert segment.distance == pytest.approx(0.5)
    assert segment.elevation_high - segment.elevation_low == pytest.approx(98.4252)
    assert (segment.average_grade, segment.maximum_grade) == (6.5, 11.0)
    efforts = [c.args[0] for c in session.add.call_args_list]
    assert [(e.start_index, e.end_index) for e in efforts] == [
        (100, 150),
        (200, 250),
        (300, 350),
    ]


def test_write_ride_photo_primary(activity_sync, detailed_activity, ride):
    session = MagicMock()
    primary_photo = SimpleNamespace(
        unique_id="test_photo_123",
        urls={
            "100": "https://example.com/100.jpg",
            "600": "https://example.com/600.jpg",
        },
    )
    detailed_activity.photos.primary = primary_photo
    detailed_activity.total_photo_count = 1
    with patch("freezing.sync.data.activity.meta.scoped_session", return_value=session):
        session.get.return_value = None  # the photo isn't in the session
        activity_sync.write_ride_photo_primary(detailed_activity, ride)
        assert session.add.call_count == 1
        assert session.flush.call_count == 1


def test_update_ride_complete(activity_sync, detailed_activity, ride):
    session = MagicMock()
    detailed_activity.total_photo_count = 0
    with patch("freezing.sync.data.activity.meta.scoped_session", return_value=session):
        activity_sync.update_ride_complete(detailed_activity, ride)
        assert getattr(ride, "detail_fetched", False) is True
        assert ride.distance == pytest.approx(0.621, rel=1e-3)
        # Strava serves streams late, so each visit here asks again.
        assert ride.track_fetched is False
