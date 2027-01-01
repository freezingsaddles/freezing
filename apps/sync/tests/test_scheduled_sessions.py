"""Scheduler threads are reused, so a job must not leave its session behind."""

from unittest.mock import MagicMock, patch

import pytest

from freezing.sync.data.photos import PhotoSync
from freezing.sync.run import own_session


def test_the_session_is_given_up_after_a_job():
    job = MagicMock(__name__="job")
    with patch("freezing.sync.run.meta") as meta:
        own_session(job)()
    job.assert_called_once_with()
    meta.scoped_session.remove.assert_called_once_with()


def test_the_session_is_given_up_after_a_failure():
    job = MagicMock(__name__="job", side_effect=RuntimeError("no"))
    with patch("freezing.sync.run.meta") as meta, pytest.raises(RuntimeError):
        own_session(job)()
    meta.scoped_session.remove.assert_called_once_with()


def test_the_logs_still_name_the_job():
    job = own_session(PhotoSync().sync_photos)
    assert job.__qualname__ == "PhotoSync.sync_photos"
