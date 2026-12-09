"""Drawing a scene (the thumbnail, the intro and the outro) in headless Chromium
and saving what it shows. Each Renderer starts its own browser on the thread that
calls it; the app's logged-in browser is never touched.

An intro or outro is drawn frame by frame and piped to ffmpeg, which lays it over
what goes behind it: a video (the stadium lights, the person's own, a clip from the
game), or a still the page draws once and ffmpeg pushes in as the page would."""
import base64
import io
import logging
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from . import export, paths, scenes, tools

PAGE = paths.resource_dir() / "gui/web/scenes/scene.html"
THUMBNAIL_SIZE = (1280, 720)
THUMBNAIL_LIMIT = 2_000_000          # bytes: YouTube takes thumbnails up to 2 MB
QUALITIES = (92, 85, 75, 60)
SOFT = 8.64                          # the page's soft focus: blur(8.64px) on the 1920x1080 stage
SOUND = {"off": 0.0, "low": 0.2, "full": 1.0}
GAME_SPEED = 0.5                     # a clip from the game plays at half speed
ENDING_SEEN = 1.0                    # seconds of the game's end the Split outro's halves slide in over
LOG = logging.getLogger(__name__)
# Two Chromiums starting at once (a thumbnail saved while an export draws its intro) start one after the other.
_LAUNCH = threading.Lock()


class Renderer:
    """A headless Chromium window of one size that a scene is drawn in."""

    def __init__(self, width: int, height: int):
        self.size = {"width": width, "height": height}
        self._play = self._browser = self.page = self._cdp = None
        self.transparent = False

    def __enter__(self):
        try:
            with _LAUNCH:
                self._play = sync_playwright().start()
                self._browser = self._play.chromium.launch()
            self.page = self._browser.new_page(viewport=self.size)
            self._cdp = self.page.context.new_cdp_session(self.page)
        except Exception:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        for closing in (self._browser and self._browser.close, self._play and self._play.stop):
            try:
                if closing:
                    closing()
            except Exception:
                pass
        self._play = self._browser = self.page = self._cdp = None

    def show(self, kind, look, facts, assets, transparent=False, backdrop=False) -> None:
        """Draw a scene and wait until its fonts and pictures are ready. A transparent
        scene draws nothing behind itself; with `backdrop` only what is behind it is drawn."""
        self.page.goto(PAGE.as_uri())
        self.page.evaluate(
            "([kind, look, facts, assets, opts]) => window.stage.show(kind, look, facts, assets, opts)",
            [kind, look, facts, assets, {"transparent": transparent, "backdrop": backdrop}])
        self.page.wait_for_function("document.fonts.status === 'loaded'")
        self.transparent = transparent
        self._see_through(transparent)

    def _see_through(self, on: bool) -> None:
        """Where the page draws nothing, its pictures are see-through (on) or white."""
        self._cdp.send("Emulation.setDefaultBackgroundColorOverride",
                       {"color": {"r": 0, "g": 0, "b": 0, "a": 0}} if on else {})

    def at(self, t: float) -> None:
        """Move the scene to `t` seconds into it."""
        self.page.evaluate("t => window.stage.at(t)", t)

    def png(self, transparent=None, scale: int = 1) -> bytes:
        """The window as a PNG, see-through where nothing is drawn when the scene was
        shown transparent (or `transparent` says so), at `scale` times its size.
        Compressed for speed rather than size: it is read once, straight away."""
        other = transparent is not None and transparent != self.transparent
        if other:
            self._see_through(transparent)
        try:
            clip = {"x": 0, "y": 0, **self.size, "scale": scale}
            shot = self._cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True, "clip": clip})
        finally:
            if other:
                self._see_through(self.transparent)
        return base64.b64decode(shot["data"])

    def backdrop(self, kind, look, facts, assets):
        """Draw only the still behind an intro or outro (a picture, drawn floodlights, the
        team colours) and give its picture, with where the page drew it and how it pushes
        in (see stage.backdrop in scenes.js), or None when the page draws nothing behind.
        A still that moves is pictured at twice the size, so pushing in keeps it sharp."""
        self.show(kind, look, facts, assets, backdrop=True)
        where = self.page.evaluate("window.stage.backdrop()")
        if where is None:
            return None
        where["density"] = 2 if where["push"][0] != where["push"][1] else 1
        return self.png(scale=where["density"]), where | {"scale": self.page.evaluate("window.stage.scale")}

    def jpeg(self, quality: int) -> bytes:
        return self.page.screenshot(type="jpeg", quality=quality)


def as_urls(files: dict, to_url) -> dict:
    """The assets of a scene with each file turned into an address (None and numbers stay as they are)."""
    def convert(value):
        if isinstance(value, dict):
            return {key: convert(item) for key, item in value.items()}
        return to_url(Path(value)) if isinstance(value, (str, Path)) else value
    return convert(files)


def save_thumbnail(look, facts, assets, dest) -> Path:
    """Draw the thumbnail 1280 by 720 and save it as a JPEG under 2 MB, trying
    lower qualities until it fits. An earlier file is replaced only by a whole one."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Renderer(*THUMBNAIL_SIZE) as renderer:
        renderer.show("thumbnail", look, facts, as_urls(assets, Path.as_uri))
        for quality in QUALITIES:
            data = renderer.jpeg(quality)
            if len(data) < THUMBNAIL_LIMIT:
                break
        else:
            LOG.info("thumbnail is %d bytes even at quality %d; saved as it is", len(data), QUALITIES[-1])
    with tools.complete_or_nothing(dest) as part:
        part.write_bytes(data)
    return dest


# ---- intro and outro clips ----------------------------------------------------

@dataclass(frozen=True)
class Background:
    """The video ffmpeg lays an intro or outro over: played from `start` seconds at
    `speed`, blurred by `blur` px on a 1080-line picture (the page's CSS blur radius),
    `darken` percent darker, with its own sound at `sound` (a gain, 0 for none).
    With no `path` the page draws whatever is behind the scene itself."""
    path: Path | None
    start: float = 0.0
    speed: float = 1.0
    blur: float = 0.0
    darken: float = 0.0
    sound: float = 0.0


def rate(fps: float) -> str:
    """A frame rate as ffmpeg is told it: the rates cameras record at as the exact
    fractions they are (29.97 is 30000/1001), anything else as it is."""
    for whole in (24, 30, 60):
        if abs(fps - whole * 1000 / 1001) <= 0.01:
            return f"{whole * 1000}/1001"
    return f"{fps:g}"


def background_for(look: dict, kind: str, files, durations, media_path) -> Background:
    """What an intro or outro (`kind`) is laid over, from its look: the stadium lights,
    the person's own video (`media_path(name)` finds it, None if it has gone), or a
    clip from the game (`files` and their `durations` are the game's halves) at half
    speed. Background(None) when the page draws what is behind the scene (a still, or
    the Teams scene, which has nothing behind it), or the video can't be found."""
    bg = look["background"]
    if kind == "intro" and look.get("scene") == "teams":
        return Background(None)
    start, speed = float(bg.get("start") or 0.0), 1.0
    if bg["kind"] == "stadium":
        path = scenes.bundled("stadium-lights.mp4")
    elif bg["kind"] == "video":
        path = media_path(bg["file"]) if bg.get("file") else None
    elif bg["kind"] == "game" and bg.get("game_t") is not None:
        # The end of the game behind the Split outro plays as it was, and is only seen while the
        # halves slide in: a second of it, played again under them if the recording stops sooner.
        speed = 1.0 if bg.get("ending") else GAME_SPEED
        need = ENDING_SEEN if bg.get("ending") else look["length"] * speed
        path, start = _from_the_game(bg["game_t"], need, files, durations)
    else:
        path = None
    if path is None:
        return Background(None)
    darken = float(bg.get("darken") or 0)
    if kind == "intro":
        # The Match-up dims what is behind it to .85 (soft) or .8 before darkening it (scenes.js).
        darken = 100 - (85 if bg.get("soft") else 80) * (1 - darken / 100)
    return Background(Path(path), start, speed, SOFT if bg.get("soft") else 0.0, round(darken, 4),
                      SOUND.get(bg.get("sound"), 0.0))


def _from_the_game(t: float, need: float, files, durations):
    """The game file a clip of `need` seconds of the game from recording time `t` plays
    from, and from where. One that would run past the end of its half starts early enough
    to fit. (None, 0) when `t` is past the game's end."""
    runs = export.pieces([(t, t + need)], list(zip(files, durations)))
    if not runs:
        return None, 0.0
    first = runs[0]
    return first.path, round(max(0.0, first.start - (need - first.length)), 3)


TO_VIDEO = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"


def render_clip(kind, look, facts, assets, size: tuple[int, int], fps: float, length: float,
                background: Background, dest, progress_cb=None, cancelled=None) -> Path:
    """Make an intro or outro (`kind`): an MP4 (H.264, AAC 48 kHz stereo, always with a
    sound track) of exactly round(length * fps) frames at `size`. The scene is drawn
    frame by frame and piped to ffmpeg over what is behind it: the video `background`
    names, a still the page draws once (and ffmpeg pushes in as the page would), or for
    the Teams scene nothing, the page drawing every frame whole. `assets` holds paths:
    the crests and a still `background` (anything else is the preview's).
    progress_cb(frames done, frames in all) follows it. When `cancelled()` turns true it
    stops, leaves nothing behind and raises RuntimeError("Stopped.")."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    every = rate(fps)
    frames = round(length * fps)
    seconds = frames / float(Fraction(every))
    page_assets = as_urls({"crests": dict(assets.get("crests") or {}), "background": assets.get("background")},
                          Path.as_uri)
    with tempfile.TemporaryDirectory() as work, Renderer(*size) as renderer:
        work, behind, info = Path(work), None, None
        # Chromium leaves out a frame's alpha when nothing in it is see-through. Kept from
        # rebuilding its filters for that (which loses a frame), ffmpeg converts such a
        # frame to the first frame's kind, so the first one always has alpha when it can need it.
        inputs = ["-reinit_filter", "0", "-f", "image2pipe", "-framerate", every, "-c:v", "png", "-i", "-"]
        _stop_if(cancelled)
        if background.path is not None:
            info = export.video_info(background.path)
            start = background.start % info["duration"] if info["duration"] else 0.0
            if info["duration"] - start < length * background.speed + 0.1:
                inputs += ["-stream_loop", "-1"]                  # too short: it plays again from its start
            inputs += ["-ss", f"{start:.3f}", "-i", str(background.path)]
        else:
            drawn = renderer.backdrop(kind, look, facts, page_assets)
            if drawn:
                picture, behind = drawn
                (work / "behind.png").write_bytes(picture)
                inputs += ["-loop", "1", "-framerate", every, "-i", str(work / "behind.png")]
        _stop_if(cancelled)
        renderer.show(kind, look, facts, page_assets, transparent=background.path is not None or behind is not None)
        graph = ";".join([_picture_graph(background, behind, size, every), _sound_graph(background, info, seconds)])
        cmd = [tools.ffmpeg_path(), "-y", "-hide_banner", "-loglevel", "error", *inputs,
               "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-frames:v", str(frames),
               "-c:v", "libx264", "-preset", "fast", "-crf", "12", "-pix_fmt", "yuv420p",
               "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
               "-c:a", "aac", "-ar", "48000", "-ac", "2", "-f", "mp4"]
        with tools.complete_or_nothing(dest) as part:
            _pipe(renderer, cmd + [str(part)], frames, float(Fraction(every)), work / "ffmpeg.log",
                  progress_cb, cancelled, kind)
    return dest


def _picture_graph(background: Background, behind, size, every: str) -> str:
    """The filters that lay the piped frames (input 0) over what is behind them (input 1) as [v]."""
    width, height = size
    if background.path is not None:
        steps = [f"scale={width}:{height}:force_original_aspect_ratio=increase", f"crop={width}:{height}", "setsar=1",
                 f"setpts=(PTS-STARTPTS)/{background.speed:g}", f"fps={every}",
                 "tpad=stop=-1:stop_mode=clone"]                  # a picture that ends early holds its last frame
        if background.blur:
            steps.append(f"gblur=sigma={background.blur * height / 1080:.3f}")
        if background.darken:
            k = 1 - background.darken / 100
            steps.append(f"colorchannelmixer=rr={k:.4f}:gg={k:.4f}:bb={k:.4f}")
        under = f"[1:v]{','.join(steps)}[bg]"
    elif behind is not None:
        under = f"[1:v]{_push(behind, size, every)}setsar=1[bg]"
    else:
        return f"[0:v]{TO_VIDEO}[v]"
    # What is behind never ends by itself (a looped still or video), so the scene's own
    # frames decide when the clip does; older ffmpeg (6.0, which the app ships) waits forever otherwise.
    return f"{under};[bg][0:v]overlay=0:0:format=gbrp:shortest=1,{TO_VIDEO}[v]"


def _push(where: dict, size, every: str) -> str:
    """The filters that move the still behind a scene as the page moves it: each frame
    shows the stage's window into it pushed in about its origin (see stage.backdrop),
    read off the picture with sub-pixel accuracy. Nothing for a still that stays put,
    whose picture already is that window."""
    a, b = where["push"]
    if a == b:
        return ""
    width, height = size
    k = where["scale"] * where["density"]                 # picture px per stage px
    span = (width / where["scale"], height / where["scale"])
    grow = f"({a:.6f}+{b - a:.6f}*min(1,(in-1)/({every})/{where['secs']:g}))"

    def at(axis, u):
        # A point u of the stage's window shows the still's point o + (u - o) / grow,
        # which the backdrop drew at offset + shrink * that.
        o = where["origin"][axis]
        base = k * (where["offset"][axis] + where["shrink"] * o)
        return f"'{base:.4f}+({k * where['shrink'] * (u - o):.4f})/{grow}'"

    corners = [(0, 0), (span[0], 0), (0, span[1]), (span[0], span[1])]
    points = ":".join(f"x{i}={at(0, x)}:y{i}={at(1, y)}" for i, (x, y) in enumerate(corners))
    return f"format=gbrp,perspective={points}:eval=frame,scale={width}:{height},"


def _sound_graph(background: Background, info, seconds: float) -> str:
    """[a]: the background video's own sound at its level, or silence; `seconds` long either way."""
    if background.path is not None and background.sound > 0 and info and info["audio"]:
        steps = ["asetpts=PTS-STARTPTS"] + ([f"atempo={background.speed:g}"] if background.speed != 1 else [])
        steps += [f"volume={background.sound:g}", "aresample=48000",
                  "aformat=sample_fmts=fltp:channel_layouts=stereo", "apad"]
        return f"[1:a]{','.join(steps)},atrim=duration={seconds:.6f}[a]"
    return f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds:.6f}[a]"


def with_alpha(png: bytes) -> bytes:
    """A PNG with an alpha channel: as it is if it has one, else written again with one."""
    if png[25:26] == b"\x06":                    # the header's colour type: 6 is RGBA
        return png
    out = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGBA").save(out, "PNG", compress_level=1)
    return out.getvalue()


def finishing_time(frames: int) -> float:
    """How long ffmpeg may take, once every frame is in, before it is given up on."""
    return 60.0 + frames * 0.5


def _stop_if(cancelled) -> None:
    if cancelled is not None and cancelled():
        raise RuntimeError("Stopped.")


def _feed(proc, picture) -> bool:
    """Hand ffmpeg one frame (or with None, the end of them); False once it has stopped
    taking them (BrokenPipeError; EINVAL on Windows). Only the pipe's errors are caught
    here, so a frame that fails to draw reports its own error."""
    try:
        if picture is None:
            proc.stdin.close()
        else:
            proc.stdin.write(picture)
        return True
    except OSError:
        return False


def _pipe(renderer, cmd, frames: int, every: float, log: Path, progress_cb, cancelled, kind) -> None:
    """Draw each frame and hand it to ffmpeg, then wait for it to finish the clip; stop
    it (and raise) on a cancel, a failure, or when it takes far too long to finish."""
    with open(log, "w", encoding="utf-8", errors="replace") as said:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=said,
                                **tools.subprocess_flags())
        try:
            for n in range(frames):
                _stop_if(cancelled)
                renderer.at(n / every)
                picture = renderer.png()
                if n == 0 and renderer.transparent:
                    picture = with_alpha(picture)
                if not _feed(proc, picture):
                    break
                if progress_cb is not None:
                    progress_cb(n + 1, frames)
            _feed(proc, None)
            deadline = time.monotonic() + finishing_time(frames)
            while True:
                try:
                    code = proc.wait(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    _stop_if(cancelled)
                    if time.monotonic() > deadline:
                        LOG.info("%s: ffmpeg still running %.0f s after the last frame", kind, finishing_time(frames))
                        raise RuntimeError(f"The {kind} took too long to finish.") from None
        finally:
            if proc.poll() is None:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
                proc.kill()
                proc.wait()
    if code != 0:
        LOG.info("%s failed (ffmpeg exit %s): %s", kind, code,
                 " | ".join(log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-6:]))
        raise RuntimeError(f"The {kind} couldn't be made.")
