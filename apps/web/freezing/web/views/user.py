import json
import logging
from datetime import datetime
from math import atan, pi
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from freezing.common import allocation
from freezing.model import meta
from freezing.model.orm import Ride, Team
from freezing.web import config, data
from freezing.web.exc import MultipleTeamsError, NoTeamsError
from freezing.web.utils.auth import requires_auth


def bt_jsonify(data):
    """Override eto handle raw lists expected by bootrap table."""
    return current_app.response_class(
        json.dumps(data, default=json_seralizer), mimetype="application/json"
    )


blueprint = Blueprint("user", __name__)


def json_seralizer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


@blueprint.route("/rides")
@requires_auth
def rides():
    return render_template("user/rides.html")


@blueprint.route("/team", methods=["GET", "POST"])
@requires_auth
def team():
    """
    Let an allocated captain link the club they made on Strava to their team.

    Lists the captain's clubs from Strava, so the club is one they are in.
    """
    athlete = g.athlete
    alloc = athlete.allocation
    if alloc is None or not alloc.captain:
        return redirect(url_for("general.index"))
    linked = meta.scoped_session().query(Team).filter_by(number=alloc.team_number)
    taken = {
        config.MAIN_TEAM,
        *allocation.club_leaderboards(meta.scoped_session(), config.MAIN_TEAM),
    }
    error = None
    clubs = []
    all_clubs = []
    try:
        client = data.strava_client(athlete)
        all_clubs = list(client.get_athlete_clubs())
        # Strava numbers clubs as they are made, so the newest comes first.
        clubs = sorted(
            (c for c in all_clubs if c.id not in taken),
            key=lambda c: c.id,
            reverse=True,
        )
    except Exception:
        logging.exception(f"Could not list athlete {athlete.id}'s clubs")
        error = "Strava wouldn't tell us your clubs just now. Please try again."

    if request.method == "POST" and not error:
        _same_origin()
        club = next((c for c in clubs if str(c.id) == request.form.get("club")), None)
        if club is None:
            error = "That isn't one of your clubs on Strava."
        else:
            try:
                allocation.link_club(
                    meta.scoped_session(),
                    alloc.team_number,
                    club,
                    main_team=config.MAIN_TEAM,
                )
            except allocation.LinkError as e:
                error = str(e)
            else:
                logging.info(
                    f"Captain {athlete.id} linked club {club.id} to "
                    f"team #{alloc.team_number}"
                )
                # The captain is in the club, so on the team now. The athlete's
                # profile may be slower than this list to show a new club.
                try:
                    strava_athlete = client.get_athlete()
                    strava_athlete.clubs = all_clubs
                    data.register_athlete_team(strava_athlete, athlete)
                except (MultipleTeamsError, NoTeamsError) as e:
                    logging.info(f"Captain {athlete.id} has no team yet: {e}")
                meta.scoped_session().commit()
                return redirect(url_for(".team"))

    return render_template(
        "user/team.html",
        number=alloc.team_number,
        linked=linked.first(),
        clubs=clubs,
        error=error,
    )


@blueprint.route("/clubs", methods=["GET", "POST"])
@requires_auth
def clubs():
    """
    Let a registered rider give one of their Strava clubs a leaderboard of its own.

    The club's members are recorded from then on: the rider now, the rest as the
    hourly athlete sync reaches them.
    """
    athlete = g.athlete
    if not athlete.registered or athlete.friend:
        return redirect(url_for("people.people_show_person", user_id=athlete.id))
    taken = {
        config.MAIN_TEAM,
        *allocation.competition_teams(meta.scoped_session()),
        *allocation.club_leaderboards(meta.scoped_session(), config.MAIN_TEAM),
    }
    error = None
    clubs = []
    all_clubs = []
    try:
        client = data.strava_client(athlete)
        all_clubs = list(client.get_athlete_clubs())
        clubs = sorted(
            (c for c in all_clubs if c.id not in taken), key=lambda c: c.name.lower()
        )
    except Exception:
        logging.exception(f"Could not list athlete {athlete.id}'s clubs")
        error = "Strava wouldn't tell us your clubs just now. Please try again."

    if request.method == "POST" and not error:
        _same_origin()
        club = next((c for c in clubs if str(c.id) == request.form.get("club")), None)
        if club is None:
            error = "That isn't one of your clubs on Strava, or it already has a leaderboard."
        else:
            try:
                allocation.add_club_leaderboard(
                    meta.scoped_session(), club, main_team=config.MAIN_TEAM
                )
            except allocation.LinkError as e:
                error = str(e)
            else:
                logging.info(f"Athlete {athlete.id} added club {club.id}")
                try:
                    strava_athlete = client.get_athlete()
                    strava_athlete.clubs = all_clubs
                    data.register_athlete_team(strava_athlete, athlete)
                except (MultipleTeamsError, NoTeamsError) as e:
                    logging.info(f"Athlete {athlete.id} has no team: {e}")
                meta.scoped_session().commit()
                return redirect(url_for("pointless.club", team_id=club.id))

    return render_template("user/clubs.html", clubs=clubs, error=error)


def _same_origin():
    """Refuse a form another site posted on the athlete's behalf."""
    origin = request.headers.get("Origin")
    if origin and urlsplit(origin).netloc != request.host:
        abort(403)


@blueprint.route("/refetch_ride_photos", methods=["POST"])
@requires_auth
def ride_refetch_photos():
    ride_id = request.form["id"]
    ride = (
        meta.scoped_session()
        .query(Ride)
        .filter(Ride.id == ride_id)
        .filter(Ride.athlete_id == session.get("athlete_id"))
        .one()
    )
    ride.photos_fetched = 0
    ride.photos_resync_date = datetime.now()
    logging.info(f"Marking photos to be refetched for ride {ride}")
    meta.scoped_session().commit()
    return jsonify(success=True)  # I don't really have anything useful to spit back.


@blueprint.route("/rides.json")
@requires_auth
def rides_data():
    athlete_id = session.get("athlete_id")

    rides_q = (
        meta.scoped_session()
        .query(Ride)
        .filter(Ride.athlete_id == athlete_id)
        .order_by(Ride.start_date.desc())
    )
    results = []

    for r in rides_q:
        w = r.weather
        results.append(
            {
                "avg_temp": w.ride_temp_avg if w else None,
                "avg_windchill": w.ride_windchill_avg if w else None,
                "distance": r.distance,
                "elapsed_time": r.elapsed_time,
                "id": r.id,
                "moving_time": r.moving_time,
                "name": r.name,
                "photos_fetched": r.photos_fetched,
                "private": r.private,
                "start_date": r.start_date,
                "freeze_points": (
                    (11 * (atan((r.distance + 4) - 2 * pi) + 1.4) - 2.66)
                    * (1.2 + atan((32 - w.ride_temp_start) / 5))
                    if w
                    else None
                ),
            }
        )
    return bt_jsonify(results)
