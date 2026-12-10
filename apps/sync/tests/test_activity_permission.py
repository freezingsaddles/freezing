"""A rider can connect Strava without letting us read their activities."""

from types import SimpleNamespace

import pytest
from stravalib.exc import AccessUnauthorized, Fault

from freezing.sync.data import lacks_activity_permission


def unauthorized(payload):
    return AccessUnauthorized(
        "Unauthorized", response=SimpleNamespace(status_code=401, json=lambda: payload)
    )


NO_ACTIVITIES = {
    "message": "Authorization Error",
    "errors": [
        {
            "resource": "AccessToken",
            "field": "activity:read_permission",
            "code": "missing",
        }
    ],
}


def test_a_missing_activity_permission_is_recognised():
    assert lacks_activity_permission(unauthorized(NO_ACTIVITIES))


@pytest.mark.parametrize(
    "example",
    [
        unauthorized(
            {
                "errors": [
                    {"resource": "Athlete", "field": "access_token", "code": "invalid"}
                ]
            }
        ),
        unauthorized({}),
        Fault(
            "boom",
            response=SimpleNamespace(status_code=403, json=lambda: NO_ACTIVITIES),
        ),
        Fault("no response at all"),
    ],
)
def test_a_dead_token_is_not_a_missing_permission(example):
    """Those still lose their token; only this one keeps it."""
    assert not lacks_activity_permission(example)
