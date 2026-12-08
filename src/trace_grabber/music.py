"""Song facts (how loud, where the sound ends) and cue(), which turns a music
setting into what plays when. Pure apart from reading songs through ffmpeg."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from array import array
from dataclasses import dataclass
from pathlib import Path

from .export import video_info
from .tools import ffmpeg_path, subprocess_flags

TARGET_LUFS = -16.0
ENDING_GAP = 0.3     # seconds between the song's last sound and the end of the outro
RATE = 8000          # Hz the song is decoded at to find where it ends


@dataclass(frozen=True)
class Cue:
    """One song laid on the export's timeline: play `length` seconds of `path` from
    `start`, beginning `at` seconds into the export, `gain_db` louder or quieter."""
    path: Path
    start: float
    at: float
    length: float
    gain_db: float
    fade_in: float
    fade_out: float


def length(path) -> float:
    """A song's length in seconds."""
    return video_info(path, need_picture=False)["duration"]


def _read_cache(cache: Path) -> dict:
    try:
        data = json.loads(Path(cache).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def loudness(path: Path, cache: Path) -> float:
    """A song's integrated loudness in LUFS. It's read once; the answer is kept in
    `cache` (a small JSON file) against the file's name, size and time."""
    path, cache = Path(path), Path(cache)
    stat = path.stat()
    key = f"{path.name}|{stat.st_size}|{stat.st_mtime_ns}"
    known = _read_cache(cache)
    if isinstance(known.get(key), (int, float)):
        return float(known[key])
    said = subprocess.run([ffmpeg_path(), "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128",
                           "-f", "null", "-"], capture_output=True, text=True, **subprocess_flags()).stderr
    found = re.findall(r"\bI:\s+(-?\d+(?:\.\d+)?) LUFS", said)
    if not found:
        raise RuntimeError("That song's loudness couldn't be read.")
    value = float(found[-1])
    known[key] = value
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        temp = cache.with_name(cache.name + ".part")
        temp.write_text(json.dumps(known), encoding="utf-8")
        os.replace(temp, cache)
    except OSError:
        pass    # the answer is right; it just won't be remembered
    return value


def song_end(path: Path, threshold: float = 0.03) -> float:
    """Seconds to the last sample louder than `threshold` (0 to 1 of full scale),
    so a song with a quiet tail ends where its sound does, not where the file does.
    Raises RuntimeError when ffmpeg decodes nothing from it."""
    raw = subprocess.run([ffmpeg_path(), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE),
                          "-f", "s16le", "-"], capture_output=True, **subprocess_flags()).stdout
    if len(raw) < 2:
        raise RuntimeError(f"no sound could be read from {Path(path).name}")
    samples = array("h")
    samples.frombytes(raw[:len(raw) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    limit = threshold * 32768
    for i in range(len(samples) - 1, -1, -1):
        if abs(samples[i]) > limit:
            return (i + 1) / RATE
    return 0.0


def cue(setting: dict, path: Path, span: float, at: float, lufs: float, end: float,
        overlap_side: str) -> Cue | None:
    """What plays for one music setting. `span` is the seconds the music covers,
    `at` where it begins on the export's timeline, `lufs` the song's loudness and
    `end` where its sound ends. `overlap_side` is "after" when the music runs on
    into the game (an intro) and "before" when it comes in under it (an outro)."""
    volume = setting["volume"]
    if setting["track"] == "none" or volume <= 0:
        return None
    gain = (TARGET_LUFS - lufs) + 20 * math.log10(volume / 100)
    play = float(span)
    if setting["lineup"] == "end":
        start = end - span + ENDING_GAP
        if start < 0:
            at, play, start = at - start, play + start, 0.0
    else:
        start = setting["start"]
    overlap = setting["overlap"]
    if overlap_side == "before" and overlap > 0:
        fade_in = float(overlap)
    else:
        fade_in = 1.0 if setting["fade_in"] else 0
    if overlap_side == "after" and overlap > 0:
        fade_out = float(overlap)
    else:
        fade_out = 2.0 if setting["fade_out"] and setting["lineup"] == "start" else 0
    return Cue(Path(path), start, at, play, gain, fade_in, fade_out)


def duck_windows(intro_len: float, intro_overlap: float, game_len: float,
                 outro_overlap: float) -> list[tuple[float, float]]:
    """The stretches of the export where the game's own sound dips for music: the
    first seconds of the game under the intro's music and the last under the outro's."""
    windows = []
    if intro_overlap > 0:
        windows.append((intro_len, intro_len + intro_overlap))
    if outro_overlap > 0:
        windows.append((intro_len + game_len - outro_overlap, intro_len + game_len))
    return windows
