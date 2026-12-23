"""
The team allocation, and the clubs its captains link to it.

The allocation spreadsheet says who is on which numbered team and who
captains it; the registration receiver in infra/ stores it. A team's club
exists only once its captain makes it on Strava and links it here, which
numbers the club's row in ``teams``. The numbered clubs are the competition's
teams, and from then on membership of them, not the allocation, says who is
on which: riders moved between teams after the start change clubs, and the
spreadsheet is not sent again.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from freezing.model.orm import Athlete, Team, TeamAllocation


def competition_teams(session: Session) -> list[int]:
    """Club ids of the competition's teams: the clubs captains have linked."""
    return [
        id_ for (id_,) in session.query(Team.id).filter(Team.number.isnot(None)).all()
    ]


def has_club_leaderboard(team: Team | None, main_team: int | None) -> bool:
    """
    Say whether the club is one a rider added for a leaderboard of its own.

    Its riders are kept off the competition's leaderboards unless they are on a
    team too. The main club leaves those leaderboards when the teams are
    announced, but is no such club.
    """
    return team is not None and team.leaderboard_exclude and team.id != main_team


def club_leaderboards(session: Session, main_team: int | None) -> list[int]:
    """Club ids of the clubs riders have added for leaderboards of their own."""
    return [
        id_
        for (id_,) in session.query(Team.id)
        .filter(Team.leaderboard_exclude, Team.id != main_team)
        .all()
    ]


def announced(session: Session) -> bool:
    """Say whether the allocation names riders beyond the captains."""
    return (
        session.query(TeamAllocation).filter(TeamAllocation.captain.is_(False)).first()
        is not None
    )


def off_leaderboard(session: Session, main_team: int | None) -> list[int]:
    """
    Club ids whose riders are left off the competition's leaderboards.

    The added clubs, and the main club once the teams are announced, so that
    the waitlist drops off.
    """
    clubs = club_leaderboards(session, main_team)
    if main_team is not None and announced(session):
        clubs.append(main_team)
    return clubs


class LinkError(ValueError):
    """The club can't be this team's, or have a leaderboard of its own."""


def add_club_leaderboard(session: Session, club, *, main_team: int | None) -> Team:
    """
    Give the club a leaderboard of its own, recording its members from now on.

    :param club: The Strava club, as ``stravalib`` lists the rider's clubs.
    :raise LinkError: for the main club or a competition team's.
    """
    team = session.get(Team, club.id)
    if club.id == main_team:
        raise LinkError(f"{club.name} is the main club")
    if team is not None and team.number is not None:
        raise LinkError(f"{club.name} is Team #{team.number}'s club")
    if team is None:
        team = Team(id=club.id)
        session.add(team)
    team.name = club.name
    team.cover_photo = getattr(club, "cover_photo", None)
    team.profile_photo = getattr(club, "profile", None)
    team.leaderboard_exclude = True
    return team


def link_club(
    session: Session,
    number: int,
    club,
    *,
    main_team: int | None = None,
) -> Team:
    """
    Make the club team ``number``'s, in place of any club linked before.

    :param club: The Strava club, as ``stravalib`` lists the captain's clubs.
    :raise LinkError: for the main club, a club with a leaderboard of its own,
        or a club another team has linked.
    """
    team = session.get(Team, club.id)
    if club.id == main_team or has_club_leaderboard(team, main_team):
        raise LinkError(f"{club.name} is not a competition team's club")
    if team is not None and team.number not in (None, number):
        raise LinkError(f"{club.name} is already Team #{team.number}'s club")
    for old in session.query(Team).filter(Team.number == number).all():
        if old.id != club.id:
            old.number = None
    # The old club gives up the number before the new one takes it.
    session.flush()
    if team is None:
        team = Team(id=club.id)
        session.add(team)
    team.name = club.name
    team.cover_photo = getattr(club, "cover_photo", None)
    team.profile_photo = getattr(club, "profile", None)
    team.leaderboard_exclude = False
    team.number = number
    return team


@dataclass
class TeamPrompt:
    """What an allocated rider not yet on a competition team is asked to do."""

    number: int
    # Whether this rider is to make and link the team's club.
    captain: bool
    # The team's other captains, by name.
    captains: list[str]
    # The team's club, once a captain has linked one.
    club: Team | None


def on_a_team(athlete: Athlete) -> bool:
    """Say whether the athlete is in any competition team's club, as last seen."""
    clubs = [athlete.team, *athlete.clubs]
    return any(club is not None and club.number is not None for club in clubs)


def team_prompt(session: Session, athlete: Athlete | None) -> TeamPrompt | None:
    """
    Say what the allocation asks of the athlete, if anything.

    Nothing for someone already in a competition team's club, whichever it
    is, or for someone the allocation leaves out. A captain whose team has a
    club is asked to join it, like everyone else.
    """
    if athlete is None or athlete.allocation is None or on_a_team(athlete):
        return None
    allocation = athlete.allocation
    club = session.query(Team).filter(Team.number == allocation.team_number).first()
    captains = (
        session.query(Athlete)
        .join(TeamAllocation, TeamAllocation.athlete_id == Athlete.id)
        .filter(TeamAllocation.team_number == allocation.team_number)
        .filter(TeamAllocation.captain)
        .filter(Athlete.id != athlete.id)
        .order_by(Athlete.id)
        .all()
    )
    return TeamPrompt(
        number=allocation.team_number,
        captain=allocation.captain and club is None,
        captains=[short_name(c) for c in captains],
        club=club,
    )


def waiting(session: Session, athlete: Athlete | None) -> str | None:
    """
    Say what a registered competitor the allocation leaves out is waiting for.

    ``"announcement"`` while the allocation names only captains, who make their
    clubs before the teams are announced; ``"waitlist"`` once it names anyone
    else. Nothing for friends, the allocated, or anyone in a competition
    team's club.
    """
    if (
        athlete is None
        or not athlete.registered
        or athlete.friend
        or athlete.allocation is not None
        or on_a_team(athlete)
    ):
        return None
    captains = {c for (c,) in session.query(TeamAllocation.captain).distinct()}
    if False in captains:
        return "waitlist"
    if True in captains:
        return "announcement"
    return None


def short_name(athlete: Athlete) -> str:
    """First name and last initial, from the registration when there is one."""
    registration = athlete.registration
    if registration and registration.first_name.strip():
        last = registration.last_name.strip()
        return f"{registration.first_name.strip()} {last[:1]}".strip()
    return athlete.display_name or athlete.name
