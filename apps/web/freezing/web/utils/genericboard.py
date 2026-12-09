import decimal
import logging
import os
from datetime import datetime
from html import escape
from typing import Any

import yaml
from marshmallow import ValidationError, fields
from sqlalchemy import text

from freezing.model import meta
from freezing.model.msg import BaseMessage, BaseSchema
from freezing.web.config import config
from freezing.web.exc import ObjectNotFound

log = logging.getLogger(__name__)


class GenericBoardField(BaseMessage):
    name = None
    label = None
    type = None  # Do we need this ...?  Yes, for formatting, for alignment.
    format = None
    formatx = None
    visible: bool = True
    rank_by: bool = False

    def format_value(self, v, row):
        if isinstance(v, str):
            if self.format:
                return self.format.format(**_escaped(row))
            return escape(v)

        if isinstance(v, (float, decimal.Decimal)):
            # The format is a str.format spec such as a fixed number of digits
            # or a thousands separator.
            if self.formatx:
                return self.formatx.format(**_escaped(row))
            if self.format:
                return self.format.format(v)
            return f"{v:,.2f}"

        if isinstance(v, int):
            # The format is a str.format spec such as a thousands separator.
            if self.format:
                return self.format.format(v)
            return f"{v:,}"

        if isinstance(v, datetime):
            if self.format:
                return v.strftime(self.format)
            return v.isoformat()

        return v


def _escaped(row) -> dict[str, Any]:
    """Return the row's values with their text made safe to put in HTML."""
    return {k: escape(v) if isinstance(v, str) else v for k, v in row._mapping.items()}


class GenericBoardFieldSchema(BaseSchema):
    _model_class = GenericBoardField

    name = fields.Str()
    label = fields.Str()
    type = fields.Str()
    format = fields.Str()
    formatx = fields.Str()
    sponsor = fields.Str()
    visible = fields.Bool()
    rank_by = fields.Bool()


class GenericBoard(BaseMessage):
    title = None
    name = None  # used in the menu
    description = None
    url = None
    discord: int | None = None
    sponsors: list[int] | None = None
    banned: list[int] | None = None  # banned for prior win
    # SQL put ahead of the query, and of the yours query, which share it.
    common: str | None = None
    query: str | None = None
    fields: list[GenericBoardField] | None = None
    # The logged-in rider's own rows, which the query selects by :athlete_id.
    yours: "GenericBoard | None" = None


class GenericBoardSchema(BaseSchema):
    _model_class = GenericBoard

    title = fields.Str()
    name = fields.Str()
    description = fields.Str()
    url = fields.Str()
    discord = fields.Int()
    sponsors = fields.List(fields.Int())
    banned = fields.List(fields.Int())
    # Absent for a board whose rows are put together in Python, such as
    # arlington, which has only its title and fields here.
    common = fields.Str(load_default=None)
    query = fields.Str(load_default=None)
    yours = fields.Nested(lambda: GenericBoardSchema(), load_default=None)
    fields = fields.Nested(GenericBoardFieldSchema, many=True, required=False)


def load_board_and_data(leaderboard) -> tuple[GenericBoard, list[dict[str, Any]]]:
    board = load_board(leaderboard)
    if board.query is None:
        raise ObjectNotFound(f"Board {leaderboard} has no query")

    with meta.transaction_context(read_only=True) as session:
        rs = session.execute(text(_sql(board, board.query)))

        if not board.fields:
            board.fields = [GenericBoardField(name=k, label=k) for k in rs.keys()]

        rows = rs.fetchall()

        return board, format_rows(rows, board)


def load_your_data(board: GenericBoard, athlete_id: int) -> list[dict[str, Any]]:
    """Return the rider's own rows of a board that has a yours query."""
    yours = board.yours
    if yours is None or yours.query is None:
        raise ObjectNotFound(f"Board {board.title} has no yours query")
    with meta.transaction_context(read_only=True) as session:
        rows = session.execute(
            text(_sql(board, yours.query)), {"athlete_id": athlete_id}
        ).fetchall()
        return format_rows(rows, yours)


def _sql(board: GenericBoard, query: str) -> str:
    return f"{board.common}\n{query}" if board.common else query


def load_board(leaderboard) -> GenericBoard:
    path = os.path.join(config.LEADERBOARDS_DIR, f"{os.path.basename(leaderboard)}.yml")
    if not os.path.exists(path):
        raise ObjectNotFound(f"Could not find yaml board definition {path}")

    with open(path, encoding="utf-8") as fp:
        doc = yaml.safe_load(fp)

    # The directory also holds the hashtag, segment, tribe and prize lists.
    try:
        board: GenericBoard = GenericBoardSchema().load(doc)
    except ValidationError as e:
        log.warning("%s is not a board definition: %s", path, e.messages)
        raise ObjectNotFound(f"{path} is not a board definition") from e

    return board


def format_rows(rows, board) -> list[dict[str, Any]]:
    banned = []
    if board.sponsors:
        banned.extend(board.sponsors)
    if board.banned:
        banned.extend(board.banned)

    def format_athlete(row):
        athlete_id = row._mapping["athlete_id"]
        template = (
            '<a href="/people/{id}" class="hover-underline text-muted">{name} <em>(ineligible)</em></a>'
            if athlete_id in banned
            else '<a href="/people/{id}" class="hover-underline">{name}</a>'
        )
        return template.format(
            id=athlete_id, name=escape(str(row._mapping["athlete_name"]))
        )

    def format_team(row):
        template = '<a href="/teams/{id}" class="hover-underline">{name}</a>'
        return template.format(
            id=row._mapping["team_id"], name=escape(str(row._mapping["team_name"]))
        )

    def format_field(f: GenericBoardField, row) -> str:
        if f.type == "athlete":
            return format_athlete(row)
        if f.type == "team":
            return format_team(row)
        return f.format_value(row._mapping[f.name], row)

    try:
        formatted = [
            {f.name: format_field(f, row) for f in board.fields} for row in rows
        ]
        rank_by = next(iter([f.name for f in board.fields if f.rank_by]), None)
        if rank_by is None:
            return formatted
        places = ranks(
            [(row._mapping["athlete_id"], row._mapping[rank_by]) for row in rows],
            banned,
        )
        return [{**row, "rank": place} for row, place in zip(formatted, places)]
    except KeyError as ke:
        raise RuntimeError(f"Field not found in result row: {ke}") from ke


def ranks(rows: list[tuple[int, Any]], ineligible: list[int]) -> list[int | None]:
    """Rank (athlete id, score) pairs, already in order, skipping the ineligible.

    Tied scores share a rank, and an ineligible rider has none.
    """
    places: list[int | None] = []
    place, score, count = None, None, 0
    for athlete_id, value in rows:
        if athlete_id in ineligible:
            places.append(None)
            continue
        count += 1
        if count == 1 or value != score:
            place, score = count, value
        places.append(place)
    return places
