import json
from datetime import UTC, datetime

from freezing.model.msg.mq import ActivityUpdate, DefinedTubes
from freezing.model.msg.strava import AspectType
from freezing.nq.config import config
from freezing.nq.publish import ActivityPublisher


def test_get_webhook(client):
    d = {
        "hub.challenge": "asdf",
        "hub.mode": "mode",
        "hub.verify_token": config.STRAVA_VERIFY_TOKEN,
    }

    result = client.simulate_get("/webhook", params=d)
    assert result.json == {"hub.challenge": "asdf"}


def test_get_webhook_bad_token(client):
    d = {"hub.challenge": "asdf", "hub.mode": "mode", "hub.verify_token": "wrong"}

    result = client.simulate_get("/webhook", params=d)
    assert result.status_code == 403


def test_post_webhook(client, publisher: ActivityPublisher):
    d = {
        "subscription_id": 111,
        "owner_id": 222,
        "object_type": "activity",
        "object_id": 999,
        "aspect_type": "update",
        "updates": {"title": "Hello world."},
        "event_time": 1358919359,
    }

    result = client.simulate_post(
        "/webhook", body=json.dumps(d), headers={"content-type": "application/json"}
    )
    assert result.status_code == 200

    message = ActivityUpdate()
    message.athlete_id = d["owner_id"]
    message.event_time = datetime.fromtimestamp(d["event_time"], UTC)
    message.activity_id = d["object_id"]
    message.operation = AspectType(d["aspect_type"])
    message.updates = d["updates"]

    called_with = {
        "activity_id": d["object_id"],
        "athlete_id": d["owner_id"],
        "operation": d["aspect_type"],
        "event_time": "2013-01-23T05:35:59+00:00",
        "updates": d["updates"],
    }

    publisher.publish_message.assert_called_with(
        called_with, dest=DefinedTubes.activity_update
    )


def test_post_webhook_athlete_deauthorization(client, publisher: ActivityPublisher):
    """The earliest we can know a rider's tokens are dead."""
    d = {
        "subscription_id": 111,
        "owner_id": 222,
        "object_type": "athlete",
        "object_id": 222,
        "aspect_type": "update",
        "updates": {"authorized": "false"},
        "event_time": 1358919359,
    }

    result = client.simulate_post(
        "/webhook", body=json.dumps(d), headers={"content-type": "application/json"}
    )
    assert result.status_code == 200

    publisher.publish_message.assert_called_with(
        {
            "athlete_id": d["owner_id"],
            "operation": d["aspect_type"],
            "event_time": "2013-01-23T05:35:59+00:00",
            "updates": d["updates"],
        },
        dest=DefinedTubes.athlete_update,
    )


def test_post_webhook_ignores_fields_we_do_not_know(client, publisher):
    """Strava adds to its payloads without notice, as it did the _str ids."""
    d = {
        "subscription_id": 111,
        "owner_id": 222,
        "owner_id_str": "222",
        "object_type": "activity",
        "object_id": 999,
        "object_id_str": "999",
        "upload_id_str": "333",
        "aspect_type": "create",
        "updates": {},
        "event_time": 1358919359,
    }

    result = client.simulate_post(
        "/webhook", body=json.dumps(d), headers={"content-type": "application/json"}
    )
    assert result.status_code == 200

    publisher.publish_message.assert_called_with(
        {
            "activity_id": d["object_id"],
            "athlete_id": d["owner_id"],
            "operation": d["aspect_type"],
            "event_time": "2013-01-23T05:35:59+00:00",
            "updates": d["updates"],
        },
        dest=DefinedTubes.activity_update,
    )


def test_post_without_json_content_type(client):
    result = client.simulate_post("/", body="x=1", content_type="text/plain")
    assert result.status_code == 415


def test_post_without_content_type(client):
    result = client.simulate_post("/")
    assert result.status_code == 415


def test_request_not_accepting_json(client):
    result = client.simulate_get("/health", headers={"accept": "text/html"})
    assert result.status_code == 406
