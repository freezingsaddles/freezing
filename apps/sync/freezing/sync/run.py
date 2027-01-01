import threading
from collections.abc import Callable
from datetime import datetime
from functools import wraps

from apscheduler.schedulers.background import BackgroundScheduler
from greenstalk import Client

from freezing.model import init_model, meta
from freezing.model.msg.mq import DefinedTubes
from freezing.sync.autolog import log
from freezing.sync.config import config, init_logging
from freezing.sync.data.activity import ActivitySync
from freezing.sync.data.athlete import AthleteSync
from freezing.sync.data.opm import OpmSync
from freezing.sync.data.photos import POLL_INTERVAL, PhotoSync
from freezing.sync.data.streams import StreamSync
from freezing.sync.data.weather import WeatherSync
from freezing.sync.exc import CompetitionOver
from freezing.sync.subscribe import ActivityUpdateSubscriber


def own_session(job: Callable[[], None]) -> Callable[[], None]:
    """Give each run of a scheduled job a database session of its own.

    The scheduler reuses its threads, and a session belongs to its thread. One
    left open goes on reading the database as it was when it was opened, and
    one left broken by an error fails whichever job comes along next.
    """

    @wraps(job)
    def run() -> None:
        try:
            job()
        finally:
            meta.scoped_session.remove()

    return run


def main():
    init_logging()

    try:
        from importlib.metadata import version as pkg_version

        app_version = pkg_version("freezing-sync")
    except Exception:
        app_version = "unknown"

    log.info(
        f"Starting freezing-sync version={app_version} environment={config.ENVIRONMENT}"
    )

    init_model(config.SQLALCHEMY_URL)

    shutdown_event = threading.Event()

    scheduler = BackgroundScheduler()

    activity_sync = ActivitySync()
    weather_sync = WeatherSync()
    athlete_sync = AthleteSync()
    photo_sync = PhotoSync()
    stream_sync = StreamSync()
    opm_sync = OpmSync()

    # Every hour run a sync on the activities for athletes
    # falling into the specified segment (those whose athlete_id modulo
    # total_segments equals the segment).
    # TODO: Probably it would be more prudent to split into 15-minute segments,
    # to match rate limits.  Admittedly that will make the time-based segment
    # calculation a little trickier.
    def segmented_sync_activities():
        try:
            activity_sync.sync_rides_distributed(
                total_segments=4, segment=(datetime.now().hour % 4)
            )
        except CompetitionOver as over:
            # Every hour of the closed season, so it is a remark and not a
            # traceback. Asking for this by hand still gets an argument back.
            log.info(str(over))

    scheduler.add_job(own_session(segmented_sync_activities), "cron", minute="50")

    # Fetch ride details. A ride comes here either without them -- new from the
    # hourly scan, or cropped since -- or because its efforts are due another
    # look, which happens to every ride four times over its first eleven days.
    # Photo sync asks for one too when a ride has photos but none of them is
    # the primary.
    scheduler.add_job(
        own_session(activity_sync.sync_rides_detail), "interval", minutes=5
    )

    # Fetch the GPS tracks of rides that have none. Strava serves streams
    # late, so a ride often arrives without one, and a trimmed ride needs its
    # track read again; the detail sync asks for both on its own schedule.
    scheduler.add_job(own_session(stream_sync.sync_streams), "interval", minutes=5)

    # Sync weather every hour
    scheduler.add_job(own_session(weather_sync.sync_weather), "cron", minute="45")

    # Sync athletes every hour
    scheduler.add_job(own_session(athlete_sync.sync_athletes), "cron", minute="30")

    # Federal office closures, for the Michigander prize's snow days. OPM
    # announces a closure the evening before or early that morning.
    scheduler.add_job(
        own_session(opm_sync.sync_closures),
        "cron",
        hour="6,18",
        timezone=config.TIMEZONE,
    )

    # Look for photos due a fetch. Only rides whose backoff has come round are
    # read, so this costs one indexed query on the passes where none have.
    scheduler.add_job(
        own_session(photo_sync.sync_photos),
        "interval",
        seconds=POLL_INTERVAL.total_seconds(),
        max_instances=1,
    )

    scheduler.start()

    beanclient = Client(
        (config.BEANSTALKD_HOST, config.BEANSTALKD_PORT),
        watch=[
            DefinedTubes.activity_update.value,
            DefinedTubes.athlete_update.value,
        ],
    )

    subscriber = ActivityUpdateSubscriber(
        beanstalk_client=beanclient, shutdown_event=shutdown_event
    )

    def shutdown_app():
        shutdown_event.wait()
        scheduler.shutdown()

    shutdown_monitor = threading.Thread(target=shutdown_app)
    shutdown_monitor.start()

    try:
        # This is here to simulate application activity
        # (which keeps the main thread alive).
        subscriber.run_forever()
    except KeyboardInterrupt, SystemExit:
        log.info("Exiting on user request.")
    except Exception:
        log.exception("Error running sync/listener.")
    finally:
        shutdown_event.set()
        shutdown_monitor.join()


if __name__ == "__main__":
    main()
