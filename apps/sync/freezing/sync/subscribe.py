import logging
import threading
from time import sleep

import greenstalk
from sqlalchemy import func
from sqlalchemy.orm import Session, scoped_session

from freezing.model import meta
from freezing.model.msg.mq import (
    ActivityUpdate,
    ActivityUpdateSchema,
    AthleteUpdate,
    AthleteUpdateSchema,
    DefinedTubes,
)
from freezing.model.msg.strava import AspectType
from freezing.model.orm import Athlete, Ride
from freezing.sync.autolog import log
from freezing.sync.config import Config, config, statsd
from freezing.sync.data import forget_athlete
from freezing.sync.data.activity import ActivitySync
from freezing.sync.data.photos import PhotoSync
from freezing.sync.data.streams import StreamSync
from freezing.sync.exc import (
    ActivityNotFound,
    AthleteDeauthorized,
    IneligibleActivity,
)


def too_late_to_matter(message: ActivityUpdate) -> bool:
    """Say whether this event is past everything the competition will take.

    Strava keeps sending events for as long as a rider leaves us authorised,
    and riders go on riding, so out of season every upload in the field arrives
    here. Reading one costs a Strava call and a cache file to decide it is not
    a competition ride. The upload grace period is the last date the scores
    move, so nothing after it is worth the fetch.
    """
    return (
        message.event_time is not None
        and message.event_time > config.END_DATE + config.UPLOAD_GRACE_PERIOD
    )


def too_early_to_matter(
    message: ActivityUpdate, session: Session | scoped_session[Session]
) -> bool:
    """Say whether this is an edit to a ride uploaded before the competition.

    Riders retitle years of old rides in one go. Strava does not say when a
    ride was, but it numbers them as they are uploaded, so one from before the
    first ride we hold is not ours. Should that ever be wrong, the scheduled
    sync lists the whole season and will find the ride.
    """
    if message.operation is not AspectType.update or message.activity_id is None:
        return False
    first_ride_id = session.query(func.min(Ride.id)).scalar()
    return first_ride_id is not None and message.activity_id < first_ride_id


class ActivityUpdateSubscriber:
    def __init__(
        self, beanstalk_client: greenstalk.Client, shutdown_event: threading.Event
    ):
        self.client = beanstalk_client
        self.shutdown_event = shutdown_event
        self.logger = logging.getLogger(__name__)
        self.activity_sync = ActivitySync(self.logger)
        self.streams_sync = StreamSync(self.logger)
        self.photos_sync = PhotoSync(self.logger)

        """Delay between requests to Strava API to avoid rate limiting."""
        self._THROTTLE_DELAY = 3.0

    def handle_message(self, message: ActivityUpdate) -> bool:
        """Act on a ride's event, and say whether that took a call to Strava."""
        self.logger.info(f"Processing activity update {message}")

        # A deletion is ours to honour whenever it comes: it costs no Strava
        # call, and a ride a rider has removed should not stay in our database.
        if message.operation is not AspectType.delete and too_late_to_matter(message):
            self.logger.info(f"Out of season, ignoring {message}")
            return False

        with meta.transaction_context() as session:
            athlete: Athlete = session.get(Athlete, message.athlete_id)
            if not athlete:
                self.logger.warning(
                    "Athlete {} not found in database, "
                    "ignoring activity update message {}".format(
                        message.athlete_id, message
                    )
                )
                return False
            if too_early_to_matter(message, session):
                self.logger.info(f"From before the season, ignoring {message}")
                return False
            try:
                if message.operation is AspectType.delete:
                    statsd.increment(
                        "strava.activity.delete",
                        tags=[f"team:{athlete.team_id}"],
                    )
                    self.activity_sync.delete_activity(
                        athlete_id=message.athlete_id, activity_id=message.activity_id
                    )

                elif message.operation is AspectType.update:
                    statsd.increment(
                        "strava.activity.update",
                        tags=[f"team:{athlete.team_id}"],
                    )
                    self.activity_sync.fetch_and_store_activity_detail(
                        athlete_id=message.athlete_id,
                        activity_id=message.activity_id,
                        photos_changed=True,
                    )
                    self.streams_sync.fetch_and_store_activity_streams(
                        athlete_id=message.athlete_id, activity_id=message.activity_id
                    )
                    self.photos_sync.sync_photos(
                        athlete_id=message.athlete_id,
                        activity_id=message.activity_id,
                        force=True,
                    )

                elif message.operation is AspectType.create:
                    statsd.increment(
                        "strava.activity.create",
                        tags=[f"team:{athlete.team_id}"],
                    )
                    self.activity_sync.fetch_and_store_activity_detail(
                        athlete_id=message.athlete_id, activity_id=message.activity_id
                    )
                    self.streams_sync.fetch_and_store_activity_streams(
                        athlete_id=message.athlete_id, activity_id=message.activity_id
                    )
                    self.photos_sync.sync_photos(
                        athlete_id=message.athlete_id, activity_id=message.activity_id
                    )
            except (ActivityNotFound, AthleteDeauthorized, IneligibleActivity) as x:
                log.info(str(x))
        return message.operation is not AspectType.delete

    def handle_athlete_message(self, message: AthleteUpdate) -> bool:
        """Act on a rider's event, and say whether that took a call to Strava."""
        self.logger.info(f"Processing athlete update {message}")

        if not message.deauthorized:
            self.logger.info(f"Nothing to do for {message}")
            return False

        with meta.transaction_context() as session:
            athlete: Athlete = session.get(Athlete, message.athlete_id)
            if not athlete:
                self.logger.info(
                    f"Athlete {message.athlete_id} not found in database, "
                    f"ignoring {message}"
                )
                return False
            statsd.increment(
                "strava.athlete.deauthorize",
                tags=[f"team:{athlete.team_id}"],
            )
            # Their rides stay: the competition is scored on what was ridden,
            # not on who is still connected. Only the tokens go.
            forget_athlete(athlete, self.logger)
        return False

    def run_forever(self):
        # This is expecting to run in the main thread. Needs a bit of redesign
        # if this is to be moved to a background thread.
        try:
            schemas = {
                DefinedTubes.activity_update.value: (
                    ActivityUpdateSchema(),
                    self.handle_message,
                ),
                DefinedTubes.athlete_update.value: (
                    AthleteUpdateSchema(),
                    self.handle_athlete_message,
                ),
            }

            while not self.shutdown_event.is_set():
                try:
                    job = self.client.reserve(timeout=30)
                except KeyboardInterrupt, SystemExit:
                    raise
                except greenstalk.TimedOutError:
                    self.logger.debug(
                        "Internal beanstalkd connection timeout; reconnecting."
                    )
                    continue
                else:
                    try:
                        tube = self.client.stats_job(job)["tube"]
                        self.logger.info(f"Received {tube} message: {job.body!r}")
                        schema, handle = schemas[tube]
                        called_strava = handle(schema.loads(job.body))
                    except Exception:
                        msg = "Error processing message, will requeue w/ delay of {} seconds."
                        self.logger.exception(msg.format(Config.REQUEUE_DELAY))
                        statsd.increment("strava.webhook.error")
                        self.client.release(
                            job, delay=Config.REQUEUE_DELAY
                        )  # We put it back with a delay
                    else:
                        self.client.delete(job)
                        # Throttle requests to avoid hitting rate limits
                        if called_strava:
                            sleep(self._THROTTLE_DELAY)

        except KeyboardInterrupt, SystemExit:
            raise
        except Exception:
            self.logger.exception("Unhandled error in tube subscriber loop, exiting.")
            self.shutdown_event.set()
            raise
