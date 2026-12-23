"""Functions for interacting with the datastore and the strava apis."""

import time

from stravalib import Client

from freezing.common import allocation, athletes, teams
from freezing.model import meta
from freezing.web import config


def register_athlete(strava_athlete, token_dict):
    """
    Ensure specified athlete is added to database, returns athlete orm.

    Thin binding of :func:`freezing.common.athletes.register_athlete` that hands
    it the token trio from an OAuth exchange; see that function for the naming
    rules.
    """
    return athletes.register_athlete(
        strava_athlete,
        access_token=token_dict["access_token"],
        refresh_token=token_dict["refresh_token"],
        expires_at=token_dict["expires_at"],
    )


def register_athlete_team(strava_athlete, athlete_model):
    """
    Update db with configured team that matches the athlete's teams.

    Thin binding of :func:`freezing.common.teams.register_athlete_team` to this
    app's configuration and the clubs captains have linked; see that function
    for the rules and exceptions.
    """
    return teams.register_athlete_team(
        strava_athlete,
        athlete_model,
        competition_teams=allocation.competition_teams(meta.scoped_session()),
        observer_teams=allocation.off_leaderboard(
            meta.scoped_session(), config.MAIN_TEAM
        ),
        main_team=config.MAIN_TEAM,
    )


def fetch_strava_athlete(athlete_model):
    """Read the athlete and their clubs from Strava now."""
    client = strava_client(athlete_model)
    return teams.fill_clubs(client, client.get_athlete())


def strava_client(athlete_model) -> Client:
    """
    Make a Strava client acting as the athlete.

    Renews the access token first if it is about to expire.
    """
    client = Client(access_token=athlete_model.access_token)
    if (
        athlete_model.access_token is None
        or athlete_model.expires_at < time.time() + 60
    ):
        token = client.refresh_access_token(
            client_id=config.STRAVA_CLIENT_ID,
            client_secret=config.STRAVA_CLIENT_SECRET,
            refresh_token=athlete_model.refresh_token,
        )
        athlete_model.access_token = token["access_token"]
        athlete_model.refresh_token = token["refresh_token"]
        athlete_model.expires_at = token["expires_at"]
        # Strava may retire the old refresh token, so keep the new one even if
        # what follows fails.
        meta.scoped_session().commit()
        client.access_token = token["access_token"]
    return client
