import re
import warnings

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Computed,
    Date,
    DateTime,
    Double,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    Time,
    orm,
)
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import DeclarativeBase, DynamicMapped, Mapped

from . import meta, satypes
from .config import config


class Base(DeclarativeBase):
    metadata = meta.metadata


class _SqlView:
    """Empty class used to indicate that this is a SQL View and not to be created."""


class StravaEntity(Base):
    __abstract__ = True
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
    }

    id = Column(BigInteger, primary_key=True, autoincrement=False)
    name = Column(String(1024), nullable=False)

    # Callers pass id= by keyword, so the parameter keeps the builtin's name.
    def __init__(self, id=None, name=None, **kwargs):  # noqa: A002
        self.id = id
        self.name = name
        for k, v in kwargs.items():
            try:
                setattr(self, k, v)
            except AttributeError as e:
                raise AttributeError(
                    "Unable to set attribute {} on {}".format(
                        k, self.__class__.__name__
                    )
                ) from e

    def __repr__(self):
        return "<{} id={} name={!r}>".format(
            self.__class__.__name__, self.id, self.name
        )


class Team(StravaEntity):
    __tablename__ = "teams"
    athletes: Mapped[list["Athlete"]] = orm.relationship("Athlete", backref="team")
    leaderboard_exclude = Column(Boolean, nullable=False, default=False)
    cover_photo = Column(String(255), nullable=True)
    profile_photo = Column(String(255), nullable=True)
    # The allocation's number for this club, set when a captain links it. The
    # numbered clubs are the competition's teams.
    number = Column(Integer, nullable=True, unique=True)


class Athlete(StravaEntity):
    __tablename__ = "athletes"
    display_name = Column(String(255), nullable=True)
    team_id = Column(BigInteger, ForeignKey("teams.id", ondelete="set null"))
    access_token = Column(String(255), nullable=True)
    profile_photo = Column(String(255), nullable=True)
    refresh_token = Column(String(255), nullable=True)
    expires_at = Column(BigInteger, nullable=False, default=0)
    # Null, not false, for everyone who registered before this was recorded.
    registered = Column(Boolean, nullable=True)
    # Whether they registered as a Friend of BAFS; null if not recorded.
    friend = Column(Boolean, nullable=True)
    # Whether they let us read their activities; null until we know.
    activity_access = Column(Boolean, nullable=True)
    discord_user_id = Column(BigInteger, nullable=True, unique=True)
    discord_username = Column(String(255), nullable=True)

    rides: DynamicMapped["Ride"] = orm.relationship(
        "Ride",
        back_populates="athlete",
        lazy="dynamic",
        cascade="all, delete, delete-orphan",
    )
    clubs: Mapped[list["Team"]] = orm.relationship("Team", secondary="athlete_clubs")


# Every club we follow that an athlete is in, their team among them. Clubs that
# riders added have leaderboards of their own, so riders on a real team can be
# in one too.
athlete_clubs = Table(
    "athlete_clubs",
    Base.metadata,
    Column(
        "athlete_id",
        BigInteger,
        ForeignKey("athletes.id", ondelete="cascade"),
        primary_key=True,
    ),
    Column(
        "team_id",
        BigInteger,
        ForeignKey("teams.id", ondelete="cascade"),
        primary_key=True,
        index=True,
    ),
    mysql_engine="InnoDB",
    mysql_charset="utf8mb4",
)


class Registration(Base):
    """Each athlete's latest submission of the WordPress registration form.

    Written by the registration receiver in infra/ (a Lambda behind SES), from the form's
    confirmation emails and from submission exports mailed to it, never by the Python apps.
    WordPress keeps the history of submissions.
    """

    __tablename__ = "registrations"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
    }

    # The Strava athlete id they typed. The form comes after connecting Strava, so a real one is
    # always in athletes; the receiver drops the rest as typos.
    athlete_id = Column(
        BigInteger,
        ForeignKey("athletes.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    # The confirmation email's Message-Id, or the export's submission number.
    source = Column(String(255), nullable=False)
    registered_at = Column(DateTime, nullable=False)
    first_name = Column(String(255), nullable=False)
    last_name = Column(String(255), nullable=False)
    zip_code = Column(String(32), nullable=False)
    email = Column(String(255), nullable=False, index=True)
    team_captain = Column(Boolean, nullable=False, default=False, server_default="0")

    athlete: Mapped["Athlete"] = orm.relationship(
        "Athlete", backref=orm.backref("registration", uselist=False)
    )


class TeamAllocation(Base):
    """Each rider's place in the team allocation.

    Written by the registration receiver in infra/ from the allocation
    spreadsheet mailed to it, which replaces every row each time. A team's
    club is unknown until its captain links one; see ``Team.number``.
    """

    __tablename__ = "team_allocations"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
    }

    athlete_id = Column(
        BigInteger,
        ForeignKey("athletes.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    team_number = Column(Integer, nullable=False, index=True)
    captain = Column(Boolean, nullable=False, default=False, server_default="0")

    athlete: Mapped["Athlete"] = orm.relationship(
        "Athlete", backref=orm.backref("allocation", uselist=False)
    )


class RideError(StravaEntity):
    __tablename__ = "ride_errors"
    athlete_id = Column(
        BigInteger,
        ForeignKey("athletes.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
    start_date = Column(DateTime, nullable=False, index=True)  # 2010-02-28T08:31:35Z
    last_seen = Column(DateTime, nullable=False, index=True)
    reason = Column(String(1024), nullable=False)


class Ride(StravaEntity):
    __tablename__ = "rides"
    athlete_id = Column(
        BigInteger,
        ForeignKey("athletes.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
    # Spelled out rather than left to a backref on Athlete.rides: a backref is
    # only attached once the mappers are configured, and queries that select
    # columns rather than entities reach Ride.athlete before that happens.
    athlete: Mapped["Athlete"] = orm.relationship("Athlete", back_populates="rides")
    description = Column(String(1024), nullable=True)
    elapsed_time = Column(Integer, nullable=False)  # Seconds
    # in case we want to convert that to a TIME type, time.strftime with time.gmtime
    # would do it (using time for interval is kinda mysql-specific brokenness, though)
    moving_time = Column(Integer, nullable=False, index=True)  #
    elevation_gain = Column(Integer, nullable=True)  # 270 (feet)
    average_speed = Column(Float)  # mph
    maximum_speed = Column(Float)  # mph
    average_temp = Column(Integer, nullable=True)  # 99 (F)
    start_date = Column(DateTime, nullable=False, index=True)  # 2010-02-28T08:31:35Z
    # The rider's wall clock, for questions about the time of day they rode.
    # Strava reports this and the instant separately, so neither is derived.
    local_start_date = Column(DateTime, nullable=True, index=True)
    # Which day of the competition the ride counts towards. The database works
    # it out, so it cannot drift from start_date and nothing has to remember to
    # write it. A change of TIMEZONE is an alter, which is where it belongs.
    competition_date = Column(
        Date,
        Computed(
            f"date(CONVERT_TZ(start_date, 'UTC', '{config.TIMEZONE}'))", persisted=True
        ),
        index=True,
    )
    distance = Column(Float, nullable=False, index=True)  # 82369.1 (meters)
    location = Column(String(255), nullable=True)

    commute = Column(Boolean, nullable=True)

    efforts_fetched = Column(Boolean, default=False, nullable=False)

    timezone = Column(String(255), nullable=True)

    geo: Mapped["RideGeo | None"] = orm.relationship(
        "RideGeo", uselist=False, backref="ride", cascade="all, delete, delete-orphan"
    )
    weather: Mapped["RideWeather | None"] = orm.relationship(
        "RideWeather",
        uselist=False,
        backref="ride",
        cascade="all, delete, delete-orphan",
    )
    photos: Mapped[list["RidePhoto"]] = orm.relationship(
        "RidePhoto", backref="ride", cascade="all, delete, delete-orphan"
    )
    track: Mapped["RideTrack | None"] = orm.relationship(
        "RideTrack", uselist=False, backref="ride", cascade="all, delete, delete-orphan"
    )

    # How many times we have fetched this ride's photos. NULL means the ride has
    # no photos to fetch; the count drives the interval to the next fetch.
    photos_fetched = Column(Integer, default=None, nullable=True)
    # When the next photo fetch falls due. NULL means we have stopped looking.
    photos_resync_date = Column(DateTime, nullable=True, index=True)
    track_fetched = Column(Boolean, default=None, nullable=True)
    detail_fetched = Column(Boolean, default=False, nullable=False)
    resync_count = Column(Integer, default=0, nullable=False)
    resync_date = Column(DateTime, nullable=True)
    # Failed attempts at this ride's weather. A ride the forecaster has nothing
    # for is asked about again, but not for ever.
    weather_attempts = Column(Integer, default=0, server_default="0", nullable=False)

    private = Column(Boolean, default=False, nullable=False)
    visibility = Column(String(255), nullable=True)
    ride_type = Column(String(255), nullable=True)


class RideGeo(Base):
    __tablename__ = "ride_geo"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8",
    }

    ride_id = Column(
        BigInteger, ForeignKey("rides.id", ondelete="cascade"), primary_key=True
    )
    # Strava can report either end without the other. MySQL indexes only
    # NOT NULL geometry, and nothing searches by place.
    start_geo = Column(Geometry("POINT", spatial_index=False), nullable=True)
    end_geo = Column(Geometry("POINT", spatial_index=False), nullable=True)

    def __repr__(self):
        return "<{} ride_id={} start={}>".format(
            self.__class__.__name__, self.ride_id, self.start_geo
        )


class RideTrack(Base):
    __tablename__ = "ride_tracks"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8",
    }

    ride_id = Column(
        BigInteger, ForeignKey("rides.id", ondelete="cascade"), primary_key=True
    )
    gps_track = Column(Geometry("LINESTRING", spatial_index=False), nullable=False)
    elevation_stream = Column(satypes.JSONEncodedText, nullable=True)
    time_stream = Column(satypes.JSONEncodedText, nullable=True)

    def __repr__(self):
        return f"<{self.__class__.__name__} ride_id={self.ride_id}>"


class RideEffort(Base):
    __tablename__ = "ride_efforts"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
    }
    id = Column(BigInteger, primary_key=True, autoincrement=False)
    ride_id = Column(
        BigInteger,
        ForeignKey("rides.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
    segment_name = Column(String(255), nullable=False)
    segment_id = Column(BigInteger, nullable=False, index=True)
    elapsed_time = Column(Integer, nullable=False)
    personal_record = Column(Integer, nullable=True)
    local_legend = Column(Boolean, nullable=True)
    # Where in the ride's streams the effort starts and ends, so overlapping
    # efforts on one climb can be told apart from repeats of it.
    start_index = Column(Integer, nullable=True)
    end_index = Column(Integer, nullable=True)

    def __repr__(self):
        return "<{} id={} segment_name={!r}>".format(
            self.__class__.__name__, self.id, self.segment_name
        )


class OpmClosure(Base):
    """A day OPM closed federal offices in the Washington, DC area this season."""

    __tablename__ = "opm_closures"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
    }
    day = Column(Date, primary_key=True)
    opm_id = Column(BigInteger, nullable=False)  # the announcement's Id
    status = Column(String(255), nullable=False)

    def __repr__(self):
        return f"<{self.__class__.__name__} day={self.day}>"


class Segment(Base):
    """A Strava segment's shape, as an activity's efforts describe it.

    Not wiped with the season's rides: it says nothing about who rode it.
    """

    __tablename__ = "segments"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
    }
    id = Column(BigInteger, primary_key=True, autoincrement=False)
    name = Column(String(255), nullable=False)
    distance = Column(Double, nullable=True)  # miles
    # Strava's maximum_grade is left out: it is the steepest step in the elevation
    # profile, so one bad sample sets it, e.g. 191.6% on a 0.5% average segment.
    average_grade = Column(Float, nullable=True)  # percent
    elevation_high = Column(Double, nullable=True)  # feet
    elevation_low = Column(Double, nullable=True)  # feet
    # Strava's 0 (none) to 5 (hors catégorie).
    climb_category = Column(Integer, nullable=True)

    def __repr__(self):
        return f"<{self.__class__.__name__} id={self.id} name={self.name!r}>"


class RidePhoto(Base):
    __tablename__ = "ride_photos"

    id = Column(String(191), primary_key=True, autoincrement=False)
    ride_id = Column(BigInteger, ForeignKey("rides.id", ondelete="cascade"), index=True)
    caption = Column(Text().with_variant(MEDIUMTEXT, "mysql"), nullable=True)

    img_t = Column(String(255), nullable=True)
    img_l = Column(String(255), nullable=True)

    @property
    def img_l_dimensions(self):
        """The image's dimensions, if Strava spelled them into the URL."""
        width, height = (None, None)
        if self.img_l:
            match = re.match(".+-(\\d+)x(\\d+)\\.\\w+$", self.img_l)
            if match:
                width, height = match.groups()
            else:
                warnings.warn(
                    f"Unable to get width and height from image url: {self.img_l}",
                    stacklevel=2,
                )
        return (width, height)

    primary = Column(Boolean, nullable=False, default=False)

    def __repr__(self):
        return "<{} id={} primary={!r}>".format(
            self.__class__.__name__, self.id, self.primary
        )


class RideWeather(Base):
    __tablename__ = "ride_weather"
    ride_id = Column(
        BigInteger, ForeignKey("rides.id", ondelete="cascade"), primary_key=True
    )

    ride_temp_start = Column(Float, nullable=True)
    ride_temp_end = Column(Float, nullable=True)
    ride_temp_avg = Column(Float, nullable=True)

    ride_windchill_start = Column(Float, nullable=True)
    ride_windchill_end = Column(Float, nullable=True)
    ride_windchill_avg = Column(Float, nullable=True)

    ride_precip = Column(Float, nullable=True)  # In inches
    ride_rain = Column(Boolean, default=False, nullable=False)
    ride_snow = Column(Boolean, default=False, nullable=False)

    day_temp_min = Column(Float, nullable=True)
    day_temp_max = Column(Float, nullable=True)

    wind_speed = Column(Float, nullable=True)
    wind_gust = Column(Float, nullable=True)

    sunrise = Column(Time, nullable=True)
    sunset = Column(Time, nullable=True)

    def __repr__(self):
        return f"<{self.__class__.__name__} ride_id={self.ride_id}>"


class Tribe(Base):
    __tablename__ = "tribes"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    athlete_id = Column(
        BigInteger,
        ForeignKey("athletes.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )
    tribal_group = Column(String(255), nullable=False)
    tribe_name = Column(String(255), nullable=False)

    def __repr__(self):
        return "<{} id={} tribe_name={}>".format(
            self.__class__.__name__, self.id, self.tribe_name
        )


class PrizeRules(Base):
    """The rules of a sponsored pointless prize, in Markdown.

    The prize is named by its kind (hashtag, segment or generic) and its name
    within that kind, the same pair its leaderboard URL is built from.
    """

    __tablename__ = "prize_rules"
    kind = Column(String(16), primary_key=True)
    name = Column(String(191), primary_key=True)
    rules = Column(Text, nullable=False)
    # No foreign key: the rules outlive an athlete leaving the competition.
    updated_by = Column(BigInteger, nullable=True)
    updated_at = Column(DateTime, nullable=False)

    def __repr__(self):
        return f"<{self.__class__.__name__} kind={self.kind} name={self.name}>"


class AthleteSeason(Base):
    """An athlete's results from a finished season.

    Written before the yearly wipe, so it keeps no foreign keys: the athletes
    and teams it names are deleted with the season.
    """

    __tablename__ = "athlete_seasons"
    year = Column(Integer, primary_key=True, autoincrement=False)
    athlete_id = Column(BigInteger, primary_key=True, autoincrement=False)
    athlete_name = Column(String(255), nullable=False)
    team_id = Column(BigInteger, nullable=True)
    team_name = Column(String(1000), nullable=True)
    # As that season's own daily_scores view scored it; the rules have changed.
    points = Column(Double, nullable=False)
    distance = Column(Double, nullable=False)  # miles
    moving_time = Column(Integer, nullable=False)  # seconds
    rides = Column(Integer, nullable=False)
    days = Column(Integer, nullable=False)
    # Null for anyone who was not on the leaderboard, such as an observer team.
    rank = Column(Integer, nullable=True)
    team_rank = Column(Integer, nullable=True)

    def __repr__(self):
        return (
            f"<{self.__class__.__name__} year={self.year} athlete_id={self.athlete_id}>"
        )
