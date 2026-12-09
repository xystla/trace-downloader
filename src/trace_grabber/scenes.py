"""The look of a game's thumbnail (and, later, its intro and outro): the settings
the Editor keeps, the rules that tidy them, and the colours and facts the
templates are handed. Pure Python, nothing here reads or writes a file."""
import copy
import datetime
import math
import re

from pathlib import Path

from . import paths, scorebug

FONTS = tuple(scorebug.FONTS)
BUNDLED = ("stadium.jpg", "stadium-lights.mp4", "default-intro.m4a", "default-outro.m4a")
PATTERNS = ("lines", "plain", "hoops", "dots", "zigzag", "checks")
THUMB_DESIGNS = ("floodlights", "colours", "panel")
SHAPES = ("pill", "soft", "square", "outline")
WORDS_LINES = 2                 # words are at most this many lines...
WORDS_LENGTH = 60               # ...and this many characters
MATCH_LENGTH = 40               # a match detail (title, date, kickoff, ground) is no longer than this
LENGTHS = (4, 6, 8)             # an intro or outro runs this many seconds
SCENES = ("teams", "vs")
LAYOUTS = ("classic", "bar", "split")
VS_STYLES = ("circle", "diamond", "shield", "badge", "stripe", "slash", "lines", "text")
VS_SIZES = (0.8, 1.0, 1.25)
INTRO_BACKGROUNDS = ("stadium", "thumb", "drawn", "photo", "video", "game")
OUTRO_BACKGROUNDS = ("glow", "blend", "slant", "halves", "thumb", "drawn", "plain", "photo", "video", "game")
SHADE = -0.4                    # a team's second colour, when not chosen: this much darker than the first


def line(font: str, color: str, words: str = "", on: bool = True) -> dict:
    return {"on": on, "words": words, "font": font, "color": color}


def picture(zoom: float, x: int, y: int) -> dict:
    return {"file": None, "zoom": zoom, "x": float(x), "y": float(y)}     # floats, as cleaning keeps them


def music(track: str, lineup: str) -> dict:
    """A scene's music setting; the person turns it down, trims it or picks a file."""
    return {"track": track, "file": None, "start": 0.0, "lineup": lineup, "volume": 100,
            "fade_in": True, "fade_out": True, "overlap": 0, "game_sound": "duck"}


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

def _bubbles() -> dict:
    return copy.deepcopy(THUMBNAIL["bubbles"])


MUSIC_INTRO = music("intro", "start")
MUSIC_OUTRO = music("outro", "end")
INTRO = {
    "on": False, "scene": "vs", "length": 6,
    "match": None,                                  # None: the thumbnail's details; a dict once edited here
    "teams": _teams() | {"gradient": True, "pattern": "lines", "motion": "moving"},
    "texts": {"teams.home_name": line("barlow", "#ffffff"), "teams.home_line": line("barlow", "#ffffff", "", False),
              "teams.away_name": line("barlow", "#ffffff"), "teams.away_line": line("barlow", "#ffffff", "", False),
              "vs.title": line("bebas", "#ffffff"), "vs.vs": line("bebas", "#ffffff", "VS"),
              "vs.bubbles": line("poppins", "#111111")},
    "vs": {"style": "text", "size": 1.0, "fill": "#1a1a1a", "ring": "#ffffff", "ring_on": True,
           "title_glow": True, "glow_color": "#8cbeff"},
    "bubbles": _bubbles(),
    "background": {"kind": "stadium", "file": None, "start": 3.0, "soft": True, "darken": 0, "game_t": None,
                   "sound": "off"},
    "music": MUSIC_INTRO,
}
OUTRO = {
    "on": False, "layout": "classic", "length": 6,
    "teams": _teams(),
    "gradient": True, "arrive": "pop", "ending": "fade",
    "texts": {"top": line("poppins", "#ffd84a", "FULL TIME"), "score": line("bebas", "#ffffff"),
              "names": line("bebas", "#ffffff"), "goals": line("poppins", "#ffffff"),
              "bottom": line("poppins", "#ffffff", "THANKS FOR WATCHING", False)},
    "background": {"kind": "glow", "file": None, "start": 0.0, "color": "#111111", "soft": True, "darken": 0,
                   "pattern": "plain", "motion": "moving", "game_t": None, "sound": "off"},
    "music": MUSIC_OUTRO,
}

# The values a setting may take, by its name, where it is not free.
CHOICES = {"design": THUMB_DESIGNS, "pattern": PATTERNS, "shape": SHAPES, "font": FONTS,
           "background": ("picture", "drawn"), "centre": ("black", "picture"), "right": ("picture", "frame"),
           "scene": SCENES, "layout": LAYOUTS, "style": VS_STYLES, "motion": ("moving", "still"),
           "arrive": ("pop", "slide", "count"), "ending": ("fade", "cut"),
           "kind": INTRO_BACKGROUNDS + OUTRO_BACKGROUNDS, "sound": ("off", "low", "full"),
           "track": ("none", "intro", "outro", "file"), "lineup": ("start", "end"), "game_sound": ("duck", "keep")}
# What a kept file is called: twelve hex digits and one of the endings keep_media allows.
KEPT_NAME = re.compile(r"[0-9a-f]{12}\.(png|jpe?g|webp|mp4|mov|m4v|mp3|m4a|aac|wav)")
RANGES = {"zoom": (1.0, 2.0), "x": (0, 100), "y": (0, 100),       # a picture's settings
          "overlap": (0, 15), "volume": (0, 100), "darken": (0, 100), "start": (0.0, math.inf)}
WHOLE = ("overlap", "volume", "darken")        # these are kept as whole numbers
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
    if key == "match" and template is None:         # the intro's own match details, once edited
        return _clean(raw, THUMBNAIL["match"]) if isinstance(raw, dict) else None
    if isinstance(template, dict):
        raw = raw if isinstance(raw, dict) else {}
        return {name: _clean(raw.get(name), default, name) for name, default in template.items()}
    if key in CHOICES:
        return raw if isinstance(raw, str) and raw in CHOICES[key] else template
    if isinstance(template, bool):
        return raw if isinstance(raw, bool) else template
    if key == "length":
        return next((n for n in LENGTHS if not isinstance(raw, bool) and raw == n), template)
    if key == "size":
        return raw if not isinstance(raw, bool) and raw in VS_SIZES else template
    if key in RANGES:
        low, high = RANGES[key]
        number = _number(raw)
        if number is None:
            return template
        number = min(high, max(low, number))
        return int(round(number)) if key in WHOLE else number
    if key == "file":
        return raw if isinstance(raw, str) and KEPT_NAME.fullmatch(raw) else template
    if key in ("frame_t", "game_t"):
        number = _number(raw)
        return template if number is None or number < 0 else number
    if template is None or key in ("color", "color2", "ink", "glow_color", "fill", "ring"):
        return _color(raw) or template
    if isinstance(template, str):
        return " ".join(raw.split())[:MATCH_LENGTH] if isinstance(raw, str) else template
    return template


def clean_thumbnail(raw) -> dict:
    """Thumbnail settings as the app keeps them, whatever was handed in."""
    return _clean(raw, THUMBNAIL)


def _scene(raw, template: dict, kinds: tuple) -> dict:
    cleaned = _clean(raw, template)
    if cleaned["background"]["kind"] not in kinds:
        cleaned["background"]["kind"] = template["background"]["kind"]
    return cleaned


def clean_intro(raw) -> dict:
    """Intro settings as the app keeps them, whatever was handed in."""
    return _scene(raw, INTRO, INTRO_BACKGROUNDS)


def clean_outro(raw) -> dict:
    """Outro settings as the app keeps them, whatever was handed in."""
    return _scene(raw, OUTRO, OUTRO_BACKGROUNDS)


def bundled(name: str) -> Path:
    """A picture or song the app ships with, in gui/web/media. Only the names in BUNDLED."""
    if name not in BUNDLED:
        raise ValueError(f"No bundled file called {name!r}.")
    return paths.resource_dir() / "gui" / "web" / "media" / name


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
    if "match" in settings:
        settings["match"] = settings["match"] or copy.deepcopy(project["thumbnail"]["match"])
    for side in ("home", "away"):
        team = settings["teams"][side]
        team["color"] = team["color"] or project[side]["color"]
        team["color2"] = team["color2"] or shade(team["color"], SHADE)
    if kind in ("intro", "outro"):
        # "The thumbnail's picture" behind it is framed as the thumbnail's design frames it.
        thumb = project["thumbnail"]
        settings["background"]["thumb_picture"] = copy.deepcopy(thumb[thumb["design"]]["picture"])
    if kind == "outro" and settings["layout"] == "split":
        # The halves slide in over the game carrying on, as it was, from where the export ends
        # it, and then cover everything: nothing else is ever behind them.
        ends = [m["t"] for m in project.get("marks", []) if m["kind"] == "end"]
        if len(ends) == 1:
            settings["background"].update(kind="game", game_t=ends[0], ending=True, soft=False, darken=0, sound="off")
        else:
            settings["background"]["kind"] = "plain"
    return settings


def goal_minutes(marks, segments) -> dict:
    """The minute of each goal, in order, as the clock of the exported game shows it:
    time inside a break doesn't count. A goal in a break has no minute and is left out."""
    from .edit import out_time                      # edit imports this module
    minutes = {"home": [], "away": []}
    for m in sorted(marks, key=lambda m: m["t"]):
        side = {"goal_home": "home", "goal_away": "away"}.get(m["kind"])
        at = out_time(segments, m["t"]) if side else None
        if at is not None:
            minutes[side].append(f"{int(at // 60) + 1}'")
    return minutes


def facts(project: dict, segments) -> dict:
    """What the templates show that comes from the game: the teams, the match,
    the score and the minute of each goal."""
    goals = goal_minutes(project.get("marks", []), segments)
    return {side: {key: project[side][key] for key in ("name", "code", "color")} for side in ("home", "away")} | {
        "match": dict(project["thumbnail"]["match"]),
        "score": {side: len(goals[side]) for side in ("home", "away")}, "goals": goals}


def carry_over(project: dict) -> dict:
    """What a new edit keeps from this one: the thumbnail's, intro's and outro's look.
    This match's details, the away team's colours and crest, and a chosen frame or
    clip stay behind."""
    kept = copy.deepcopy(project["thumbnail"])
    kept["match"] = copy.deepcopy(THUMBNAIL["match"])
    kept["teams"]["away"] = copy.deepcopy(THUMBNAIL["teams"]["away"])
    kept["crests"]["away"] = THUMBNAIL["crests"]["away"]
    kept["panel"]["right"] = THUMBNAIL["panel"]["right"]
    kept["panel"]["frame_t"] = THUMBNAIL["panel"]["frame_t"]
    intro, outro = copy.deepcopy(project["intro"]), copy.deepcopy(project["outro"])
    intro["match"] = None
    intro["teams"]["away"] = copy.deepcopy(INTRO["teams"]["away"])
    intro["texts"]["teams.away_line"] = copy.deepcopy(INTRO["texts"]["teams.away_line"])
    outro["teams"]["away"] = copy.deepcopy(OUTRO["teams"]["away"])
    for scene, template in ((intro, INTRO), (outro, OUTRO)):
        bg, usual = scene["background"], template["background"]
        bg["game_t"] = None
        if bg["kind"] == "game":
            # The usual background takes its place with its own look, not the clip's.
            bg.update({key: usual[key] for key in ("kind", "start", "soft", "darken", "sound")})
    return {"thumbnail": clean_thumbnail(kept), "intro": clean_intro(intro), "outro": clean_outro(outro)}


def starting(remembered: dict | None, game_date: str) -> dict:
    """The scene settings for a new edit: what was carried over (cleaned), with this game's date."""
    remembered = remembered if isinstance(remembered, dict) else {}
    start = {"thumbnail": clean_thumbnail(remembered.get("thumbnail")),
             "intro": clean_intro(remembered.get("intro")), "outro": clean_outro(remembered.get("outro"))}
    start["thumbnail"]["match"]["date"] = match_date(game_date)
    return start
