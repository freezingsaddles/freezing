from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from freezing.common.allocation import (
    LinkError,
    add_club_leaderboard,
    club_leaderboards,
    competition_teams,
    has_club_leaderboard,
    link_club,
    off_leaderboard,
    team_prompt,
    waiting,
)
from freezing.model.orm import Athlete, Registration, Team, TeamAllocation

MAIN, OBSERVERS = 1, 99


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    tables = ["teams", "athletes", "athlete_clubs", "registrations", "team_allocations"]
    Team.metadata.create_all(engine, tables=[Team.metadata.tables[t] for t in tables])
    with Session(engine) as session:
        yield session


def club(club_id, name="Club"):
    return SimpleNamespace(
        id=club_id, name=name, cover_photo=f"cover-{club_id}", profile=f"pic-{club_id}"
    )


def rider(session, athlete_id, number, captain=False, first=None):
    athlete = Athlete(id=athlete_id, name=f"Rider {athlete_id}")
    session.add(athlete)
    session.add(
        TeamAllocation(athlete_id=athlete_id, team_number=number, captain=captain)
    )
    if first:
        session.add(
            Registration(
                athlete_id=athlete_id,
                source="s",
                registered_at=datetime(2026, 12, 1),
                first_name=first,
                last_name="Kelley",
                zip_code="20001",
                email="x@example.com",
            )
        )
    session.flush()
    return athlete


def test_linking_numbers_the_club(session):
    team = link_club(session, 3, club(10, "Red"))
    session.flush()
    assert (team.id, team.name, team.number) == (10, "Red", 3)
    assert team.leaderboard_exclude is False
    assert competition_teams(session) == [10]


def test_linking_again_moves_the_number(session):
    link_club(session, 3, club(10))
    link_club(session, 3, club(11))
    session.flush()
    assert session.get(Team, 10).number is None
    assert competition_teams(session) == [11]


def test_a_club_is_one_teams_only(session):
    link_club(session, 3, club(10))
    with pytest.raises(LinkError):
        link_club(session, 4, club(10))


@pytest.mark.parametrize("club_id", [MAIN, OBSERVERS])
def test_main_and_leaderboard_clubs_are_not_teams(session, club_id):
    add_club_leaderboard(session, club(OBSERVERS), main_team=MAIN)
    session.flush()
    with pytest.raises(LinkError):
        link_club(session, 3, club(club_id), main_team=MAIN)


def test_adding_a_club_gives_it_a_leaderboard(session):
    team = add_club_leaderboard(session, club(OBSERVERS, "Ringers"), main_team=MAIN)
    session.flush()
    assert (team.name, team.leaderboard_exclude, team.number) == ("Ringers", True, None)
    assert has_club_leaderboard(team, MAIN)
    assert club_leaderboards(session, MAIN) == [OBSERVERS]
    assert competition_teams(session) == []


def test_a_former_teams_club_can_be_added(session):
    link_club(session, 3, club(10))
    link_club(session, 3, club(11))
    session.flush()
    add_club_leaderboard(session, club(10), main_team=MAIN)
    session.flush()
    assert club_leaderboards(session, MAIN) == [10]


@pytest.mark.parametrize("club_id", [MAIN, 10])
def test_main_and_team_clubs_cannot_be_added(session, club_id):
    link_club(session, 3, club(10))
    session.flush()
    with pytest.raises(LinkError):
        add_club_leaderboard(session, club(club_id), main_team=MAIN)


def test_the_main_club_leaves_the_leaderboards_when_teams_are_announced(session):
    session.add(Team(id=MAIN, name="Main", leaderboard_exclude=True))
    add_club_leaderboard(session, club(OBSERVERS), main_team=MAIN)
    rider(session, 5, 1, captain=True)
    assert off_leaderboard(session, MAIN) == [OBSERVERS]
    rider(session, 6, 1)
    assert sorted(off_leaderboard(session, MAIN)) == [MAIN, OBSERVERS]
    # Off the leaderboards, the main club is still no club leaderboard.
    assert club_leaderboards(session, MAIN) == [OBSERVERS]
    assert not has_club_leaderboard(session.get(Team, MAIN), MAIN)


def test_no_allocation_no_prompt(session):
    session.add(Athlete(id=5, name="Ann"))
    assert team_prompt(session, session.get(Athlete, 5)) is None
    assert team_prompt(session, None) is None


def test_captain_is_asked_to_link_a_club(session):
    captain = rider(session, 5, 1, captain=True)
    rider(session, 6, 1, captain=True, first="Marcy")
    prompt = team_prompt(session, captain)
    assert (prompt.number, prompt.captain, prompt.club) == (1, True, None)
    assert prompt.captains == ["Marcy K"]


def test_member_waits_for_the_club_then_is_asked_to_join(session):
    rider(session, 5, 1, captain=True, first="Marcy")
    member = rider(session, 6, 1)
    prompt = team_prompt(session, member)
    assert (prompt.captain, prompt.club, prompt.captains) == (False, None, ["Marcy K"])
    link_club(session, 1, club(10, "Red"))
    session.flush()
    assert team_prompt(session, member).club.id == 10


def test_captain_whose_club_is_linked_is_asked_to_join_it(session):
    captain = rider(session, 5, 1, captain=True)
    link_club(session, 1, club(10))
    session.flush()
    prompt = team_prompt(session, captain)
    assert (prompt.captain, prompt.club.id) == (False, 10)


def test_anyone_in_a_competition_club_is_left_alone(session):
    member = rider(session, 6, 1)
    link_club(session, 1, club(10))
    other = link_club(session, 2, club(20))
    session.flush()
    # Moved to team 2 after the start: the allocation no longer says so.
    member.clubs = [other]
    assert team_prompt(session, member) is None
    member.clubs = []
    member.team = other
    assert team_prompt(session, member) is None


def test_an_unnumbered_club_is_no_team(session):
    member = rider(session, 6, 1)
    main = Team(id=MAIN, name="Main")
    session.add(main)
    member.team = main
    member.clubs = [main]
    assert team_prompt(session, member).number == 1


def competitor(session, athlete_id, friend=False):
    athlete = Athlete(id=athlete_id, name="Comp", registered=True, friend=friend)
    session.add(athlete)
    session.flush()
    return athlete


def test_nobody_waits_before_any_allocation(session):
    assert waiting(session, competitor(session, 7)) is None


def test_captains_alone_mean_the_announcement_is_coming(session):
    rider(session, 5, 1, captain=True)
    assert waiting(session, competitor(session, 7)) == "announcement"


def test_anyone_else_allocated_means_the_rest_wait_for_a_place(session):
    rider(session, 5, 1, captain=True)
    rider(session, 6, 1)
    assert waiting(session, competitor(session, 7)) == "waitlist"


def test_only_unallocated_registered_competitors_wait(session):
    rider(session, 5, 1, captain=True)
    member = rider(session, 6, 1)
    member.registered = True
    assert waiting(session, member) is None
    assert waiting(session, competitor(session, 7, friend=True)) is None
    unregistered = Athlete(id=8, name="Unreg")
    session.add(unregistered)
    assert waiting(session, unregistered) is None
    assert waiting(session, None) is None


def test_a_rider_already_on_a_team_does_not_wait(session):
    rider(session, 5, 1, captain=True)
    rider(session, 6, 1)
    team = link_club(session, 1, club(10))
    session.flush()
    late = competitor(session, 7)
    late.team = team
    assert waiting(session, late) is None
