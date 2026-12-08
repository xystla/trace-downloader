"""Export an edited game: the stretches of play joined, a fade at each break, and
the score bug with its running clock burned in.

One ffmpeg command does it. Each stretch is read with a seek, faded where it
meets a break, and joined; the bug's plate for the current score is laid over
the result, and the clock's digits are written on top from the output's own
time, which is exactly the play time because the breaks are gone."""
import logging
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import edit, scorebug
from .progress import parse_out_time, percent
from .tools import complete_or_nothing, ffmpeg_path, subprocess_flags

FADE = 0.5      # seconds of fade out before a break and fade in after it
DUCK = 0.25     # how loud the game's sound stays under music
DUCK_RAMP = 0.5     # seconds it takes to dip and to come back
SOUND = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"     # every sound brought to one shape before joining
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Piece:
    """A run of one video file that goes into the export."""
    path: Path
    start: float        # seconds into that file
    length: float
    fade_in: bool       # it begins after a break
    fade_out: bool      # it ends at a break


@dataclass(frozen=True)
class Bookend:
    """An intro or outro clip, already made at the game's size, and how long it
    plays. `sound` is True when its own background sound is meant to be heard."""
    clip: Path
    length: float
    sound: bool = False


def _hears(audio: bool, intro, outro, cues) -> bool:
    """Whether a joined export has anything to hear: the game's sound, music,
    or a clip's own background sound."""
    return audio or bool(cues) or any(end.sound for end in (intro, outro) if end)


def video_info(path, need_picture: bool = True) -> dict:
    """What the export needs to know about a video: its length, size, frame rate,
    overall bitrate and those of its picture and sound (kbit/s, None where not
    stated) and whether it has sound. A file with no readable picture raises
    unless `need_picture` is False (a song), which reads with width and height 0
    and the usual 30 fps."""
    said = subprocess.run([ffmpeg_path(), "-hide_banner", "-i", str(path)],
                          capture_output=True, text=True, **subprocess_flags()).stderr
    length = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", said)
    size = re.search(r"Video:.*?, (\d{2,5})x(\d{2,5})[ ,\[]", said)
    if not length or (need_picture and not size):
        raise RuntimeError("That video couldn't be read.")
    rate = re.search(r"bitrate: (\d+) kb/s", said)
    picture = re.search(r"Video:[^\n]*?, (\d+) kb/s", said)
    sound = re.search(r"Audio:[^\n]*?, (\d+) kb/s", said)
    frames = re.search(r"Video:.*?, (\d+(?:\.\d+)?) fps", said)
    hours, minutes, seconds = length.groups()
    return {"duration": round(int(hours) * 3600 + int(minutes) * 60 + float(seconds), 3),
            "width": int(size.group(1)) if size else 0, "height": int(size.group(2)) if size else 0,
            "bitrate": int(rate.group(1)) if rate else None, "audio": "Audio:" in said,
            "video_bitrate": int(picture.group(1)) if picture else None,
            "audio_bitrate": int(sound.group(1)) if sound else None,
            "fps": float(frames.group(1)) if frames else 30.0}


def pieces(segments, files) -> list[Piece]:
    """The stretches of play (on the game clock) as runs of the video files.
    `files` is [(path, length)] in game order: one file, or the two halves. A
    stretch that crosses from one file into the next becomes two pieces with no
    fade between them; fades belong only where a break was cut out."""
    made = []
    for n, (a, b) in enumerate(segments):
        runs, offset = [], 0.0
        for path, length in files:
            lo, hi = max(a, offset), min(b, offset + length)
            if hi - lo > 0.01:
                runs.append((Path(path), lo - offset, hi - lo))
            offset += length
        for i, (path, start, length) in enumerate(runs):
            made.append(Piece(path, start, length,
                              fade_in=n > 0 and i == 0,
                              fade_out=n < len(segments) - 1 and i == len(runs) - 1))
    return made


def grade_filter(grade) -> str:
    """The filter that brightens, adds contrast to and colours the picture as
    the edit asks ('' when it asks for nothing). Worked the way the page's
    preview works, so the two agree: exposure is a gain of up to a stop either
    way, contrast pivots on mid grey, saturation goes from none to double."""
    grade = grade if isinstance(grade, dict) else {}
    exposure, contrast, saturation = (grade.get(key) or 0 for key in edit.GRADE)
    if not (exposure or contrast or saturation):
        return ""
    gain, steep, colour = 2 ** (exposure / 100), 1 + contrast / 200, 1 + saturation / 100
    # Video keeps black at 16 and white at 235 (colour around 128), so those are the fixed points.
    luma = f"clip((val-16)*{gain * steep:.5f}+{125.5 - 109.5 * steep:.3f},16,235)"
    chroma = f"clip((val-128)*{gain * steep * colour:.5f}+128,16,240)"
    return f"lutyuv=y='{luma}':u='{chroma}':v='{chroma}'"


def _slide(lay: dict, total) -> str:
    """How far left of its place the bug is at time t, as an ffmpeg expression
    ('' when it doesn't move): it starts off the picture's left edge and eases
    in as the game starts, and leaves the same way as it ends."""
    if not lay.get("slide") or not total or total < 3:
        return ""
    come, go = lay["slide"]
    return (f"{lay['x'] + lay['width']}*(pow(max(0,1-t/{come:g}),3)"
            f"+pow(clip((t-{total - go:.3f})/{go:g},0,1),3))")


def _clock(lay: dict, font: str, slide: str = "") -> list[str]:
    """Five drawtext filters, one for each glyph of MM:SS in its own slot."""
    clock = lay["clock"]
    x = (lambda slot: f"'{lay['x'] + slot}-text_w/2-{slide}'") if slide else (lambda slot: f"{lay['x'] + slot}-text_w/2")
    glyphs = [r"%{eif\:floor(t/600)\:d}", r"%{eif\:mod(floor(t/60)\,10)\:d}", r"\:",
              r"%{eif\:floor(mod(t\,60)/10)\:d}", r"%{eif\:mod(floor(t)\,10)\:d}"]
    return [f"drawtext=fontfile={font}:text='{glyph}':x={x(slot)}:y={lay['y'] + clock['y']}-text_h/2"
            f":fontsize={clock['size']}:fontcolor=0x{clock['color'][1:]}"
            for glyph, slot in zip(glyphs, clock["slots"])]


def filter_script(pieces, plates, lay: dict, font: str, size=(1920, 1080), fps: float = 30.0,
                  audio: bool = True, total=None, grade=None, intro=None, outro=None, cues=(), duck=(),
                  game_len=None) -> str:
    """The filter graph. Inputs 0..n-1 are the pieces; after them come the
    plates, `plates` being [(file name, from, to)] in output time. Every piece
    is first brought to one frame rate, size and pixel format: two half files
    that differ in any of them would otherwise not join (a differing frame rate
    makes ffmpeg write frames without end). With `total` (the length of what
    is exported) the bug slides in and out, if the layout says it does. The
    picture is graded before the bug goes on, so the bug keeps its own colours.

    An `intro` and `outro` (Bookends) are the next inputs, then one per music
    cue. With any of them the game is joined between the clips and the music
    mixed in (see _join_graph and _sound_graph); `audio` is then whether the
    game's own sound is kept, and `game_len` how long the game runs as cut
    (the pieces' lengths added up, when not given)."""
    lines = []
    same = [f"fps={fps:g}", f"scale={size[0]}:{size[1]}", "format=yuv420p", "setsar=1"]
    for i, piece in enumerate(pieces):
        video, sound = list(same), []
        if piece.fade_in:
            video.append(f"fade=t=in:st=0:d={FADE}")
            sound.append(f"afade=t=in:st=0:d={FADE}")
        if piece.fade_out:
            at = max(0.0, piece.length - FADE)
            video.append(f"fade=t=out:st={at:.3f}:d={FADE}")
            sound.append(f"afade=t=out:st={at:.3f}:d={FADE}")
        lines.append(f"[{i}:v]{','.join(video)}[v{i}]")
        if audio:
            lines.append(f"[{i}:a]{','.join(sound) or 'anull'}[a{i}]")
    n = len(pieces)
    if audio:
        lines.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[cv][ca]")
    else:
        lines.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[cv]")
    last, slide = "cv", _slide(lay, total)
    if grade_filter(grade):
        lines.append(f"[cv]{grade_filter(grade)}[gv]")
        last = "gv"
    place = f"x='{lay['x']}-{slide}':y={lay['y']}" if slide else f"{lay['x']}:{lay['y']}"
    for k, (_, since, until) in enumerate(plates):
        lines.append(f"[{last}][{n + k}:v]overlay={place}"
                     f":enable='between(t,{since:.3f},{until:.3f})'[o{k}]")
        last = f"o{k}"
    joined = bool(intro or outro or cues)
    lines.append(f"[{last}]" + ",".join(_clock(lay, font, slide)) + ("[game]" if joined else "[out]"))
    if joined:
        first = n + len(plates)
        hear = _hears(audio, intro, outro, cues)
        game_len = game_len if game_len is not None else sum(piece.length for piece in pieces)
        game_sound, mix = (_sound_graph(first + bool(intro) + bool(outro), audio, cues, duck,
                                        intro.length if intro else 0.0, game_len) if hear else ([], []))
        lines += game_sound + _join_graph(first, intro, outro, same, hear) + mix
    return ";\n".join(lines) + "\n"


def _join_graph(first: int, intro, outro, same: list, hear: bool) -> list[str]:
    """The intro and outro clips (inputs from `first`) brought to the game's frame
    rate, size and pixel format, as the pieces were, so the join never meets a
    clip at another rate or size, and joined either side of the game into [out].
    With `hear` their sound is joined to the game's ([gamea]) as [base]."""
    lines, k = [], first
    for name, clip in (("intro", intro), ("outro", outro)):
        if clip:
            lines.append(f"[{k}:v]{','.join(same)}[{name}]")
            if hear:
                lines.append(f"[{k}:a]{SOUND}[{name}a]")
            k += 1
    order = [name for name, there in (("intro", intro), ("game", True), ("outro", outro)) if there]
    pads = "".join(f"[{name}][{name}a]" if hear else f"[{name}]" for name in order)
    lines.append(f"{pads}concat=n={len(order)}:v=1:a={int(hear)}[out]" + ("[base]" if hear else ""))
    return lines


def duck_expr(windows, game_offset: float) -> str:
    """How loud the game's sound is at time t (its own time, which starts
    `game_offset` seconds into the export) as an ffmpeg expression: DUCK inside
    each window of the export's timeline, a straight ramp of DUCK_RAMP seconds
    down before and back up after, and full elsewhere."""
    expr = ""
    for a, b in windows:
        a, b = max(0.0, a - game_offset), max(0.0, b - game_offset)
        one = (f"if(between(t,{a:.3f},{b:.3f}),{DUCK},"
               f"1-{1 - DUCK}*clip((min(t-{a:.3f},{b:.3f}-t)+{DUCK_RAMP})/{DUCK_RAMP},0,1))")
        expr = f"min({expr},{one})" if expr else one
    return expr or "1"


MIX = "[mix]"       # a joined export's sound: _sound_graph makes it and build_cmd maps it


def _sound_graph(first_cue: int, audio: bool, cues, duck, game_offset: float, game_len: float) -> tuple:
    """The sound of a joined export, as (the game's sound, the music mixed in).
    The game's sound is [ca], or silence as long as the game when it is left out
    or there is none, so the music still plays; it dips under the music in the
    `duck` windows. Each cue (inputs from `first_cue`) is trimmed to what plays,
    levelled, faded and placed at its time, and mixed over [base] into [mix]."""
    if audio:
        dip = f",volume='{duck_expr(duck, game_offset)}':eval=frame" if duck else ""
        game = [f"[ca]{SOUND}{dip}[gamea]"]
    else:
        game = [f"anullsrc,atrim=0:{game_len:.3f},{SOUND}[gamea]"]
    mix = []
    for i, cue in enumerate(cues):
        chain = [SOUND, f"atrim=start={cue.start:.3f}:duration={cue.length:.3f}", "asetpts=PTS-STARTPTS",
                 f"volume={cue.gain_db:.2f}dB"]
        if cue.fade_in:
            chain.append(f"afade=t=in:st=0:d={cue.fade_in:.3f}")
        if cue.fade_out:
            chain.append(f"afade=t=out:st={max(0.0, cue.length - cue.fade_out):.3f}:d={cue.fade_out:.3f}")
        chain.append(f"adelay={round(max(0.0, cue.at) * 1000)}:all=1")
        mix.append(f"[{first_cue + i}:a]{','.join(chain)}[m{i}]")
    if cues:
        mix.append("[base]" + "".join(f"[m{i}]" for i in range(len(cues)))
                   + f"amix=inputs={len(cues) + 1}:normalize=0:duration=first{MIX}")
    else:
        mix.append(f"[base]anull{MIX}")
    return game, mix


def build_cmd(pieces, plate_names, dest, quality: str, bitrate=None, audio: bool = True,
              audio_bitrate=None, extra_inputs=()) -> list[str]:
    """The ffmpeg command, to be run in the folder holding graph.txt, the
    plates and the typeface (so none of their names needs escaping).
    `bitrate` (kbit/s) is what the picture aims for at the faster quality on a
    Mac, and at the "same" quality, where the sound gets `audio_bitrate` too,
    so the export takes as much room a minute as the original.
    `extra_inputs` are the intro, outro and music inputs after the plates;
    with them the sound is the mix ([mix]) and `audio` whether there is any."""
    cmd = ["ffmpeg", "-y", "-hide_banner"]
    for piece in pieces:
        cmd += ["-ss", f"{piece.start:.3f}", "-t", f"{piece.length:.3f}", "-i", str(piece.path)]
    for name in plate_names:
        cmd += ["-i", name]
    for args in extra_inputs:
        cmd += list(args)
    cmd += ["-filter_complex_script", "graph.txt", "-map", "[out]"]
    if audio:
        cmd += ["-map", MIX if extra_inputs else "[ca]"]
    if quality == "faster" and sys.platform == "darwin":
        cmd += ["-c:v", "h264_videotoolbox", "-b:v", f"{int((bitrate or 6000) * 1.3)}k"]      # the Mac's video hardware
    elif quality == "same":
        # x264 at the original's own rate: it holds the average, and lets a busy
        # stretch borrow up to twice that from the quiet ones around it.
        rate = int(bitrate or 6000)
        cmd += ["-c:v", "libx264", "-preset", "medium", "-b:v", f"{rate}k",
                "-maxrate", f"{2 * rate}k", "-bufsize", f"{2 * rate}k"]
    elif quality == "faster":
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "17"]                          # visually lossless
    cmd += ["-pix_fmt", "yuv420p"]
    if audio:
        sound_rate = int(audio_bitrate or 128) if quality == "same" else 192
        cmd += ["-c:a", "aac", "-b:a", f"{sound_rate}k"]
    return cmd + ["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(dest)]


def run(cmd, total: float, cwd, progress_cb=None, on_proc=None) -> None:
    """Run the export (raises RuntimeError if it doesn't finish). progress_cb
    (percent, seconds exported) follows it; on_proc(process) hands over the
    running ffmpeg so the caller can stop it. What ffmpeg said is kept in
    'ffmpeg.log' in `cwd` for the caller to read on failure."""
    said = Path(cwd) / "ffmpeg.log"
    with open(said, "w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log, text=True, cwd=str(cwd),
                                **subprocess_flags())
        try:
            if on_proc is not None:
                on_proc(proc)
            for line in proc.stdout:
                done = parse_out_time(line)
                if done is not None and progress_cb is not None:
                    progress_cb(percent(done, total), done)
            code = proc.wait()
        finally:
            # Whatever went wrong here (the window gone, the app closing), an
            # export nobody is following must not carry on by itself.
            if proc.poll() is None:
                proc.terminate()
    if code != 0:
        try:
            LOG.info("export failed (ffmpeg exit %s): %s", code,
                     " | ".join(said.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-6:]))
        except OSError:
            pass
        raise RuntimeError("The export didn't finish.")


def export(project: dict, files, dest, quality: str = "best", progress_cb=None, on_proc=None, crests=None,
           sound: bool = True, intro: Bookend | None = None, outro: Bookend | None = None, cues: tuple = (),
           duck: tuple = ()) -> None:
    """Export the edit of a game whose video is `files` (one file, or the halves
    in order) to dest. The file appears only once it is whole; an earlier
    export there is replaced only then. Without `sound` the game's own sound is
    left out. An `intro` and `outro` are joined either side of the game and the
    music `cues` (as music.Cue) mixed in, the game's sound dipping under them in
    the `duck` windows; with music the export has sound even when the game's is
    left out. Raises RuntimeError with a message for
    the person: the first problem with the marks, or that it didn't finish."""
    segments, problems = edit.outline(project["marks"])
    if problems:
        raise RuntimeError(problems[0])
    dest = Path(dest)
    infos = [video_info(f) for f in files]
    parts = pieces(segments, [(f, info["duration"]) for f, info in zip(files, infos)])
    audio = sound and all(info["audio"] for info in infos)
    scale = infos[0]["height"] / 1080
    total = edit.play_length(segments)
    cut = sum(part.length for part in parts)     # the game as cut: less than `total` when the marks run past the video
    # The bug leaves as the exported game ends, which is sooner than the marks say when they run past the video.
    leaves = cut if cut < total - 0.001 else total
    changes = edit.score_changes(project["marks"], segments)
    with tempfile.TemporaryDirectory(prefix="tracedown-export-") as folder:
        work = Path(folder)
        bug = project.get("bug")
        shutil.copyfile(scorebug.font_path(scorebug.style(bug)["font"]), work / "font.ttf")
        plates = []
        for k, (since, home, away) in enumerate(changes):
            until = changes[k + 1][0] if k + 1 < len(changes) else total + 1
            name = f"plate{k}.png"
            scorebug.render(project["home"], project["away"], home, away, scale, bug, crests).save(work / name)
            plates.append((name, since, until))
        (work / "graph.txt").write_text(
            filter_script(parts, plates, scorebug.layout(scale, project["home"], project["away"], bug, crests), "font.ttf",
                          size=(infos[0]["width"], infos[0]["height"]), fps=infos[0]["fps"], audio=audio, total=leaves, grade=project.get("grade"),
                          intro=intro, outro=outro, cues=cues, duck=duck, game_len=cut),
            encoding="utf-8")
        dest.parent.mkdir(parents=True, exist_ok=True)
        clips = [["-t", f"{end.length:.3f}", "-i", str(end.clip)] for end in (intro, outro) if end]
        extra = clips + [["-i", str(cue.path)] for cue in cues]
        whole = (intro.length if intro else 0) + cut + (outro.length if outro else 0)
        _write_out(dest, parts, plates, work, quality, infos, _hears(audio, intro, outro, cues), whole, progress_cb,
                   on_proc, extra)


def same_rates(infos) -> tuple:
    """(picture, sound) kbit/s of the original, over all its files weighted by
    their length, for an export that takes the same room a minute. Either is
    None if ffmpeg didn't say; the picture's then is the whole rate less the sound's."""
    def average(rates):
        known = [(r, info["duration"]) for r, info in zip(rates, infos) if r]
        if not known:
            return None
        return round(sum(r * d for r, d in known) / (sum(d for _, d in known) or 1))
    sound = average([info.get("audio_bitrate") for info in infos])
    picture = average([info.get("video_bitrate") or
                       (info["bitrate"] - (info.get("audio_bitrate") or 0) if info.get("bitrate") else None)
                       for info in infos])
    return picture, sound


def _write_out(dest, parts, plates, work, quality, infos, audio, total, progress_cb, on_proc, extra_inputs=()) -> None:
    try:
        with complete_or_nothing(dest) as part:
                # The hardware encoder is given a bitrate to aim for: 1.3 times the
                # source's, but never so little that the bug's lettering goes soft
                # (about 0.07 bits a pixel a frame, some 4.4 Mbit/s at 1080 lines).
                enough = infos[0]["width"] * infos[0]["height"] * 30 * 0.07 / 1000 / 1.3
                if quality == "same":
                    picture, sound = same_rates(infos)
                    cmd = build_cmd(parts, [name for name, _, _ in plates], part.resolve(), quality,
                                    picture or enough * 1.3, audio, sound, extra_inputs)
                else:
                    cmd = build_cmd(parts, [name for name, _, _ in plates], part.resolve(), quality,
                                    max(infos[0]["bitrate"] or 0, enough), audio, extra_inputs=extra_inputs)
                cmd[0] = ffmpeg_path()
                run(cmd, total, work, progress_cb, on_proc)
    except PermissionError as error:
        # Windows won't replace a video that is open: the earlier export is playing somewhere.
        raise RuntimeError("The earlier export is open in a player, so it couldn't be replaced. "
                           "Close it and export again.") from error
