"""The look of a game's thumbnail (and, later, its intro and outro): the settings
the Editor keeps, the rules that tidy them, and the colours and facts the
templates are handed. Pure Python, nothing here reads or writes a file."""
import copy
import datetime
import math
import re

from . import scorebug

FONTS = tuple(scorebug.FONTS)
PATTERNS = ("lines", "plain", "hoops", "dots", "zigzag", "checks")
THUMB_DESIGNS = ("floodlights", "colours", "panel")
SHAPES = ("pill", "soft", "square", "outline")
WORDS_LINES = 2                 # words are at most this many lines...
WORDS_LENGTH = 60               # ...and this many characters
MATCH_LENGTH = 40               # a match detail (title, date, kickoff, ground) is no longer than this
SHADE = -0.4                    # a team's second colour, when not chosen: this much darker than the first


def line(font: str, color: str, words: str = "", on: bool = True) -> dict:
    return {"on": on, "words": words, "font": font, "color": color}


def picture(zoom: float, x: int, y: int) -> dict:
    return {"file": None, "zoom": zoom, "x": x, "y": y}


def _teams() -> dict:
    return {"home": {"color": None, "color2": None}, "away": {"color": None, "color2": None}}


THUMBNAIL = {
    "design": "floodlights",
    "match": {"title": "", "date": "", "kickoff": "", "ground": ""},
    "teams": _teams(),
    "gradient": False, "pattern": "lines",
    "crests": {"home": False, "away": False},       # True: the thumbnail has its own picture for that team
    "texts": {"floodlights.title": line("bebas", "#ffffff"), "floodlights.vs": line("bebas", "#ffffff", "VS"),
              "colours.title": line("bebas", "#ffd84a"), "colours.names": line("bebas", "#ffffff"),
              "colours.vs": line("bebas", "#ffd84a", "VS"), "colours.info": line("poppins", "#ffffff"),
              "panel.title": line("poppins", "#b3121f"), "panel.headline": line("bebas", "#2d0a3c", "FULL\nMATCH"),
              "panel.info": line("poppins", "#2d0a3c")},
    "bubbles": {"color": "#ffffff", "ink": "#111111", "font": "poppins", "dots": True, "shape": "pill",
                "show": {"date": True, "kickoff": True, "ground": True}},
    "floodlights": {"background": "picture", "picture": picture(1.25, 50, 20), "glow": True, "glow_color": "#8cbeff"},
    "colours": {"centre": "black", "picture": picture(1.0, 50, 50)},
    "panel": {"color": "#f4f4f6", "color2": "#c9c9d6", "gradient": False, "pattern": "dots",
              "right": "picture", "picture": picture(1.0, 50, 50), "frame_t": None},
}

# The values a setting may take, by its name, where it is not free.
CHOICES = {"design": THUMB_DESIGNS, "pattern": PATTERNS, "shape": SHAPES, "font": FONTS,
           "background": ("picture", "drawn"), "centre": ("black", "picture"), "right": ("picture", "frame")}
# What a kept file is called: twelve hex digits and one of the endings keep_media allows.
KEPT_NAME = re.compile(r"[0-9a-f]{12}\.(png|jpe?g|webp|mp4|mov|m4v|mp3|m4a|aac|wav)")
RANGES = {"zoom": (1.0, 2.0), "x": (0, 100), "y": (0, 100)}     # a picture's settings
COLOR = re.compile(r"#[0-9a-fA-F]{6}")


def _color(value):
    return value.lower() if isinstance(value, str) and COLOR.fullmatch(value) else None


def _number(value):
    ok = not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
    return round(float(value), 3) if ok else None


def _words(value, default: str) -> str:
    """Words as lines of single-spaced text: at most two lines, sixty characters."""
    if not isinstance(value, str):
        return default
    lines = [" ".join(each.split()) for each in value.split("\n")]
    return "\n".join([each for each in lines if each][:WORDS_LINES])[:WORDS_LENGTH].strip()


def text_line(raw, default: dict) -> dict:
    """A line of text as the app keeps it, whatever was handed in."""
    raw = raw if isinstance(raw, dict) else {}
    return {"on": raw["on"] if isinstance(raw.get("on"), bool) else default["on"],
            "words": _words(raw.get("words"), default["words"]),
            "font": raw["font"] if raw.get("font") in FONTS else default["font"],
            "color": _color(raw.get("color")) or default["color"]}


def _clean(raw, template, key: str = ""):
    """Settings tidied against the template: what the template lacks is dropped,
    and a value of the wrong kind, or off its list, takes the template's."""
    if key == "texts":
        raw = raw if isinstance(raw, dict) else {}
        return {name: text_line(raw.get(name), default) for name, default in template.items()}
    if isinstance(template, dict):
        raw = raw if isinstance(raw, dict) else {}
        return {name: _clean(raw.get(name), default, name) for name, default in template.items()}
    if key in CHOICES:
        return raw if isinstance(raw, str) and raw in CHOICES[key] else template
    if isinstance(template, bool):
        return raw if isinstance(raw, bool) else template
    if key in RANGES:
        low, high = RANGES[key]
        number = _number(raw)
        return template if number is None else min(high, max(low, number))
    if key == "file":
        return raw if isinstance(raw, str) and KEPT_NAME.fullmatch(raw) else template
    if key == "frame_t":
        number = _number(raw)
        return template if number is None or number < 0 else number
    if template is None or key in ("color", "color2", "ink", "glow_color"):
        return _color(raw) or template
    if isinstance(template, str):
        return " ".join(raw.split())[:MATCH_LENGTH] if isinstance(raw, str) else template
    return template


def clean_thumbnail(raw) -> dict:
    """Thumbnail settings as the app keeps them, whatever was handed in."""
    return _clean(raw, THUMBNAIL)


def shade(color: str, amount: float) -> str:
    """A colour mixed toward black (a negative amount, -1 to 0) or white (a positive one, 0 to 1)."""
    channels = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    mixed = [round(c * (1 + amount)) if amount < 0 else round(c + (255 - c) * amount) for c in channels]
    return "#" + "".join(f"{min(255, max(0, c)):02x}" for c in mixed)


DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def match_date(iso: str) -> str:
    """A game's date as people say it: '2026-12-06' -> 'Sun 6 Dec'; '' if it isn't a date."""
    try:
        day = datetime.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    return f"{DAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]}"


def look(project: dict, kind: str) -> dict:
    """The settings for a scene with each team's colours filled in: the score
    bug's colour where none was chosen, and a darker shade for a missing second."""
    settings = copy.deepcopy(project[kind])
    for side in ("home", "away"):
        team = settings["teams"][side]
        team["color"] = team["color"] or project[side]["color"]
        team["color2"] = team["color2"] or shade(team["color"], SHADE)
    return settings


def facts(project: dict, segments) -> dict:
    """What the templates show that comes from the game: the teams and the match."""
    return {side: {key: project[side][key] for key in ("name", "code", "color")} for side in ("home", "away")} | {
        "match": dict(project["thumbnail"]["match"])}


def carry_over(project: dict) -> dict:
    """What a new edit keeps from this one: the thumbnail's look. This match's
    details, the away team's colours and crest, and a chosen frame stay behind."""
    kept = copy.deepcopy(project["thumbnail"])
    kept["match"] = copy.deepcopy(THUMBNAIL["match"])
    kept["teams"]["away"] = copy.deepcopy(THUMBNAIL["teams"]["away"])
    kept["crests"]["away"] = THUMBNAIL["crests"]["away"]
    kept["panel"]["right"] = THUMBNAIL["panel"]["right"]
    kept["panel"]["frame_t"] = THUMBNAIL["panel"]["frame_t"]
    return {"thumbnail": clean_thumbnail(kept)}


def starting(remembered: dict | None, game_date: str) -> dict:
    """The scene settings for a new edit: what was carried over (cleaned), with this game's date."""
    remembered = remembered if isinstance(remembered, dict) else {}
    start = {"thumbnail": clean_thumbnail(remembered.get("thumbnail"))}
    start["thumbnail"]["match"]["date"] = match_date(game_date)
    return start
