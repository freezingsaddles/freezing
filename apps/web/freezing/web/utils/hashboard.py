import os

import yaml
from marshmallow import fields

from freezing.model.msg import BaseMessage, BaseSchema
from freezing.web.config import config
from freezing.web.exc import ObjectNotFound


class HashtagBoardTag(BaseMessage):
    tag: str | None = None
    alt: str | None = None
    name = None
    description = None
    sponsors: list[int] | None = None
    banned: list[int] | None = None  # banned for prior win
    discord: int | None = None
    freezebot: bool | None = None  # post tagged photos to the discord channel
    photo_tags: bool | None = None  # a tag in a photo's caption counts as on the ride
    rank_by = None
    default_view = None
    extra_tab = None
    extra_body = None
    friendless = None
    min_miles = None


class HashtagBoardTagSchema(BaseSchema):
    _model_class = HashtagBoardTag

    tag = fields.Str(required=True)
    alt = fields.Str()
    name = fields.Str(required=True)
    description = fields.Str(required=True)
    sponsors = fields.List(fields.Int())
    banned = fields.List(fields.Int())
    discord = fields.Int()
    freezebot = fields.Bool()
    photo_tags = fields.Bool()
    rank_by = fields.Str()
    default_view = fields.Str()
    extra_tab = fields.Str()
    extra_body = fields.Str()
    friendless = fields.Bool()
    min_miles = fields.Int()


class HashtagBoard(BaseMessage):
    tags: list[HashtagBoardTag] = []


class HashtagBoardSchema(BaseSchema):
    _model_class = HashtagBoard

    tags = fields.Nested(HashtagBoardTagSchema, many=True, required=True)


def load_hashboard() -> HashtagBoard:
    path = os.path.join(config.LEADERBOARDS_DIR, "hashtag.yml")
    if not os.path.exists(path):
        raise ObjectNotFound(f"Could not find yaml board definition {path}")

    with open(path, encoding="utf-8") as fp:
        doc = yaml.safe_load(fp)

    schema = HashtagBoardSchema()

    return schema.load(doc)


def load_hashtag(hashtag) -> HashtagBoardTag | None:
    board = load_hashboard()

    matches = [
        tag
        for tag in board.tags
        if tag.tag is not None
        and tag.tag.lower() == hashtag.lower()
        or tag.alt
        and tag.alt.lower() == hashtag.lower()
    ]

    return matches[0] if matches else None
