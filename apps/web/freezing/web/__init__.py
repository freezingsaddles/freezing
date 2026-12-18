"""
This is the main entry point for the freezing-web application.

It sets up the Flask app and initializes the database and logging.
It also sets up a fault handler with a signal early to ensure stack traces happen.
"""

import freezing.web._faulthandler  # noqa isort: skip
import freezing.web.utils.sqlog  # noqa isort: skip

import os
import re
from datetime import datetime
from socket import gethostbyname
from time import sleep
from urllib.parse import urlparse

import yaml
from flask import Flask, g, session, url_for
from marshmallow import fields

from freezing.common import allocation
from freezing.model import init_model, meta
from freezing.model.msg import BaseMessage, BaseSchema
from freezing.model.orm import Athlete, Team
from freezing.web.autolog import log
from freezing.web.utils.genericboard import load_board
from freezing.web.utils.hashboard import load_hashboard
from freezing.web.utils.segboard import load_segments

from .config import config, init_logging

init_logging(color=config.DEBUG is False)


_BANNER = "*************************"


def _get_app():
    log.info(
        f"{_BANNER} Configuring Flask app with instance_path={config.INSTANCE_PATH} {_BANNER}"
    )
    # Thanks https://stackoverflow.com/a/17073583
    app = Flask(
        __name__,
        static_folder="static",
        static_url_path="/",
        instance_path=config.INSTANCE_PATH,
    )
    app.config.from_object(config)
    return app


def _register_blueprints(app):
    # This needs to be after the app is created, unfortunately.
    from freezing.web.views import (
        api,
        chartdata,
        discord,
        explore,
        general,
        leaderboard,
        people,
        photos,
        pointless,
        teams,
        tribes,
        user,
    )

    app.register_blueprint(general.blueprint)
    app.register_blueprint(leaderboard.blueprint, url_prefix="/leaderboard")
    app.register_blueprint(explore.blueprint, url_prefix="/explore")
    app.register_blueprint(chartdata.blueprint, url_prefix="/chartdata")
    app.register_blueprint(people.blueprint, url_prefix="/people")
    app.register_blueprint(pointless.blueprint, url_prefix="/pointless")
    app.register_blueprint(photos.blueprint, url_prefix="/photos")
    app.register_blueprint(user.blueprint, url_prefix="/my")
    app.register_blueprint(api.blueprint, url_prefix="/api")
    app.register_blueprint(teams.blueprint, url_prefix="/teams")
    app.register_blueprint(tribes.blueprint, url_prefix="/tribes")
    app.register_blueprint(discord.blueprint, url_prefix="/discord")


# This has to be done before we define the functions with @app decorators
app = _get_app()
_register_blueprints(app)


@app.before_request
def set_logged_in_global():
    athlete_id = session.get("athlete_id")
    g.athlete = meta.scoped_session().get(Athlete, athlete_id) if athlete_id else None
    # The new season's wipe deletes every athlete, but not their login cookies.
    if athlete_id and g.athlete is None:
        session.clear()
    g.logged_in = g.athlete is not None


@app.before_request
def set_no_team_global():
    start = config.START_DATE.date()
    now_tz = datetime.now(config.TIMEZONE)
    today = min(now_tz, config.END_DATE).date()
    total_days = 1 + (today - start).days
    g.finished = now_tz > config.END_DATE
    g.registration_open = (
        config.REGISTRATION_DATE is not None and config.REGISTRATION_DATE <= now_tz
    )

    g.competition_teams = allocation.competition_teams(meta.scoped_session())
    # The allocation's banner says it better, to the riders it names.
    g.team_prompt = allocation.team_prompt(meta.scoped_session(), g.athlete)
    unassigned = (
        g.athlete is None
        or g.athlete.team is None
        or g.athlete.team.leaderboard_exclude
    )
    g.no_team = (
        total_days <= 31
        and unassigned
        and bool(g.competition_teams)
        and g.team_prompt is None
    )


@app.before_request
def set_discord_global():
    g.discord_username = g.athlete.discord_username if g.athlete else None


@app.teardown_request
def teardown_request(exception):
    session = meta.scoped_session()
    if exception:
        session.rollback()
    else:
        session.commit()
    meta.scoped_session.remove()


class PointlessCategory(BaseMessage):
    id: str | None = None
    name: str | None = None


class PointlessCategorySchema(BaseSchema):
    _model_class = PointlessCategory

    id = fields.Str(required=True)
    name = fields.Str(required=True)


class PointlessPrize(BaseMessage):
    url: str | None = None
    name: str | None = None
    discord: int | None = None
    category: str | None = None
    # For the list of active prizes: from the prize's own board, or given here
    # for a prize with no board.
    description: str | None = None
    sponsors: list[int] | None = None


class PointlessPrizeSchema(BaseSchema):
    _model_class = PointlessPrize

    url = fields.Str()
    category = fields.Str(required=True)
    name = fields.Str()
    discord = fields.Int()
    description = fields.Str()
    sponsors = fields.List(fields.Int())


class PointlessPrizes(BaseMessage):
    categories: list[PointlessCategory] = []
    prizes: list[PointlessPrize] = []

    def get(self, category: str) -> list[PointlessPrize]:
        prizes = [p for p in self.prizes if p.category == category]
        prizes.sort(key=lambda p: _sort_name(p.name))
        return prizes


def _sort_name(name: str | None) -> str:
    """File "The Bridge" with the Bs."""
    return re.sub(r"^the\s+", "", (name or "").strip(), flags=re.IGNORECASE).lower()


class PointlessPrizesSchema(BaseSchema):
    _model_class = PointlessPrizes

    categories = fields.Nested(PointlessCategorySchema, many=True, required=True)
    prizes = fields.Nested(PointlessPrizeSchema, many=True, required=True)


def _load_pointless() -> PointlessPrizes:
    # doesn't belong in leaderboards but guess what? idk
    path = os.path.join(config.LEADERBOARDS_DIR, "pointless.yml")
    with open(path, encoding="utf-8") as fp:
        doc = yaml.safe_load(fp)
    schema = PointlessPrizesSchema()
    prizes: PointlessPrizes = schema.load(doc)
    # mix in hashtag/generic data for prizes that have it, so we can link to the discord channels and such
    hashtags = {t.tag.lower(): t for t in load_hashboard().tags}
    segments = {s.segment: s for s in load_segments().segments}
    for prize in prizes.prizes:
        if prize.url and prize.url.startswith("/pointless/hashtag/"):
            tag = hashtags.get(prize.url.removeprefix("/pointless/hashtag/").lower())
            if tag:
                prize.name = prize.name or tag.name
                prize.discord = prize.discord or tag.discord
                prize.description = tag.description
                prize.sponsors = tag.sponsors
        elif prize.url and prize.url.startswith("/pointless/segment/"):
            seg = segments.get(int(prize.url.removeprefix("/pointless/segment/")))
            if seg:
                prize.name = prize.name or seg.name
                prize.discord = prize.discord or seg.discord
                prize.description = seg.description
                prize.sponsors = seg.sponsors
        elif prize.url and prize.url.startswith("/pointless/club/"):
            club = meta.scoped_session().get(
                Team, int(prize.url.removeprefix("/pointless/club/"))
            )
            if club:
                prize.name = prize.name or club.name
        elif prize.url and prize.url.startswith("/pointless/generic/"):
            board_name = prize.url.removeprefix("/pointless/generic/")
            try:
                board = load_board(board_name)
                if board:
                    prize.name = prize.name or board.name or board.title
                    prize.discord = prize.discord or board.discord
                    prize.description = board.description
                    prize.sponsors = board.sponsors
            except Exception:
                log.warning(
                    f"Could not load generic board {board_name} for pointless prize: {str(prize)}"
                )
    return prizes


@app.context_processor
def inject_config():
    return {
        "competition_title": config.COMPETITION_TITLE,
        # Link previews need an absolute url, and the proxy in front of
        # gunicorn does not say the request came in over https.
        "og_image": url_for(
            "static",
            filename="img/logo-blue.png",
            _external=True,
            _scheme="http" if config.ENVIRONMENT == "localdev" else "https",
        ),
        "environment": config.ENVIRONMENT,
        "registration_site": config.REGISTRATION_SITE,
        "discord_invitation": config.DISCORD_INVITATION,
        "discord_linking": bool(config.DISCORD_CLIENT_ID),
        "discord_joining": bool(config.DISCORD_BOT_TOKEN),
        "version_string": config.VERSION_STRING,
        "end_date": config.END_DATE,
        "pointless_prizes": _load_pointless(),
    }


def init_db():
    """Initialize the database. If the database is not available, keep trying for a bit."""
    TRIES = 6
    delay = 2
    for x in range(1, TRIES + 1):
        try:
            # Use urllib to extract the host and test whether it can be resolved
            url = urlparse(config.SQLALCHEMY_URL)
            host = gethostbyname(url.hostname)
            log.debug(f"gethostbyname({url.hostname})=={host}")
            log.info(f"{_BANNER} Connecting to database on {url.hostname} {_BANNER}")
            init_model(config.SQLALCHEMY_URL)
            break
        except Exception as ex:
            if x == TRIES:
                raise
            log.warning(
                f"Failed to connect to database, retrying in {delay}s ({x}) - error was {str(ex)}"
            )
            delay = delay * 2
            sleep(delay)


init_db()

log.info(f"{_BANNER} freezing-web initialized in {config.ENVIRONMENT} mode {_BANNER}")
