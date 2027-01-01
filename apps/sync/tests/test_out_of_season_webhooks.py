"""Strava keeps sending events while riders stay authorised, season or not."""

from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from freezing.model.msg.mq import ActivityUpdateSchema, DefinedTubes
from freezing.model.orm import Athlete
from freezing.sync.config import config
from freezing.sync.subscribe import ActivityUpdateSubscriber, too_late_to_matter

DEADLINE = config.END_DATE + config.UPLOAD_GRACE_PERIOD


def message(operation, when, activity_id=2):
    return ActivityUpdateSchema().load(
        {
            "operation": operation,
            "athlete_id": 1,
            "activity_id": activity_id,
            "event_time": when.isoformat(),
            "updates": {},
        }
    )


@pytest.fixture
def subscriber():
    sub = ActivityUpdateSubscriber(
        beanstalk_client=MagicMock(), shutdown_event=MagicMock()
    )
    sub.activity_sync = MagicMock()
    sub.streams_sync = MagicMock()
    sub.photos_sync = MagicMock()
    return sub


@contextmanager
def a_session(first_ride_id=None):
    session = MagicMock()
    session.get.return_value = Athlete(id=1, name="A Rider", team_id=None)
    session.query.return_value.scalar.return_value = first_ride_id

    @contextmanager
    def transaction_context(*args, **kwargs):
        yield session

    with patch("freezing.sync.subscribe.meta") as meta:
        meta.transaction_context = transaction_context
        yield


@pytest.mark.parametrize("operation", ["create", "update"])
def test_a_ride_uploaded_out_of_season_is_not_fetched(subscriber, operation):
    """A live Strava call and a cache file, to decide it is not our ride."""
    with a_session():
        subscriber.handle_message(message(operation, DEADLINE + timedelta(days=180)))
    assert not subscriber.activity_sync.fetch_and_store_activity_detail.called
    assert not subscriber.streams_sync.fetch_and_store_activity_streams.called
    assert not subscriber.photos_sync.sync_photos.called


def test_a_deletion_is_honoured_whenever_it_comes(subscriber):
    """It costs no Strava call, and we should not keep what a rider removed."""
    with a_session():
        subscriber.handle_message(message("delete", DEADLINE + timedelta(days=180)))
    assert subscriber.activity_sync.delete_activity.called


def test_a_ride_from_the_season_is_fetched(subscriber):
    with a_session():
        subscriber.handle_message(message("create", DEADLINE - timedelta(days=30)))
    assert subscriber.activity_sync.fetch_and_store_activity_detail.called


def test_the_grace_period_is_inclusive():
    assert not too_late_to_matter(message("create", DEADLINE))
    assert too_late_to_matter(message("create", DEADLINE + timedelta(seconds=1)))


def test_an_event_with_no_time_is_not_assumed_stale():
    m = ActivityUpdateSchema().load(
        {"operation": "create", "athlete_id": 1, "activity_id": 2, "updates": {}}
    )
    assert not too_late_to_matter(m)


def test_an_edit_to_a_ride_from_before_the_season_is_not_fetched(subscriber):
    """Riders retitle years of old rides in one go."""
    with a_session(first_ride_id=1000):
        called_strava = subscriber.handle_message(
            message("update", config.START_DATE, activity_id=999)
        )
    assert not called_strava
    assert not subscriber.activity_sync.fetch_and_store_activity_detail.called
    assert not subscriber.streams_sync.fetch_and_store_activity_streams.called
    assert not subscriber.photos_sync.sync_photos.called


@pytest.mark.parametrize(
    ("operation", "activity_id", "first_ride_id"),
    [
        ("update", 1000, 1000),
        # Not one we hold, but uploaded since the season began.
        ("update", 1001, 1000),
        # Nothing to compare with until the season's first ride is in.
        ("update", 999, None),
        ("create", 999, 1000),
    ],
)
def test_a_ride_that_may_be_from_the_season_is_fetched(
    subscriber, operation, activity_id, first_ride_id
):
    with a_session(first_ride_id=first_ride_id):
        called_strava = subscriber.handle_message(
            message(operation, config.START_DATE, activity_id=activity_id)
        )
    assert called_strava
    assert subscriber.activity_sync.fetch_and_store_activity_detail.called


@pytest.mark.parametrize(("activity_id", "pauses"), [(999, 0), (1000, 1)])
def test_only_a_message_that_called_strava_is_throttled(
    subscriber, activity_id, pauses
):
    """A burst of old rides must not hold up everyone else's new ones."""
    body = ActivityUpdateSchema().dumps(
        message("update", config.START_DATE, activity_id=activity_id)
    )
    job = SimpleNamespace(body=body)
    subscriber.shutdown_event.is_set.side_effect = [False, True]
    subscriber.client.reserve.return_value = job
    subscriber.client.stats_job.return_value = {
        "tube": DefinedTubes.activity_update.value
    }
    with a_session(first_ride_id=1000), patch("freezing.sync.subscribe.sleep") as sleep:
        subscriber.run_forever()
    assert sleep.call_count == pauses
    subscriber.client.delete.assert_called_once_with(job)
