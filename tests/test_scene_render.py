"""Saving a thumbnail, and rendering intro and outro clips, through real Chromium and ffmpeg."""
import io
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from trace_grabber import edit, export, scene_render, scenes, tools
from trace_grabber.tools import ffmpeg_path

NO_ASSETS = {"crests": {"home": None, "away": None}, "picture": None, "centre": None, "panel": None}


def _scene():
    p = edit.clean({"home": {"name": "Aliso", "color": "#2d0a3c"}, "away": {"name": "Rivals FC", "color": "#b3121f"}})
    p["thumbnail"]["match"].update({"title": "WEEK 9", "date": "Sat 6 Dec"})
    return scenes.look(p, "thumbnail"), scenes.facts(p, [])


def test_a_thumbnail_is_a_1280_by_720_jpeg_under_two_megabytes(tmp_path):
    look, facts = _scene()
    try:
        saved = scene_render.save_thumbnail(look, facts, NO_ASSETS, tmp_path / "Edited" / "g thumbnail.jpg")
    except Exception as e:
        if "xecutable" in str(e):
            pytest.skip("Chromium isn't installed")
        raise
    with Image.open(saved) as picture:
        assert picture.size == (1280, 720) and picture.format == "JPEG"
    assert saved.stat().st_size < 2_000_000


def test_the_design_is_drawn_scaled_to_a_1280_wide_window():
    look, facts = _scene()
    try:
        with scene_render.Renderer(1280, 720) as r:
            r.show("thumbnail", look, facts, NO_ASSETS)
            scale = r.page.evaluate("window.stage.scale")
            box = r.page.evaluate("(() => { const b = document.querySelector('.td-stage').getBoundingClientRect(); return [b.width, b.height]; })()")
            small = Image.open(io.BytesIO(r.jpeg(85))).convert("RGB")
        with scene_render.Renderer(1920, 1080) as big:
            big.show("thumbnail", look, facts, NO_ASSETS)
            full = Image.open(io.BytesIO(big.jpeg(85))).convert("RGB").resize((1280, 720))
    except Exception as e:
        if "xecutable" in str(e):
            pytest.skip("Chromium isn't installed")
        raise
    assert abs(scale - 2 / 3) < 0.001 and [round(v) for v in box] == [1280, 720]
    a, b = small.resize((32, 18)), full.resize((32, 18))
    worst = max(abs(x - y) for p, q in zip(a.get_flattened_data(), b.get_flattened_data()) for x, y in zip(p, q))
    assert worst < 40


def _fake_renderer(monkeypatch, sizes, written):
    class Fake:
        def __init__(self, w, h): pass
        def __enter__(self): return self
        def __exit__(self, *e): pass
        def show(self, *a, **k): pass
        def jpeg(self, quality):
            written.append(quality)
            return b"x" * sizes(quality)
    monkeypatch.setattr(scene_render, "Renderer", Fake)


def test_a_busy_thumbnail_drops_its_quality_until_it_fits(tmp_path, monkeypatch):
    qualities = []
    _fake_renderer(monkeypatch, lambda q: 3_000_000 if q >= 75 else 1_500_000, qualities)
    dest = scene_render.save_thumbnail({}, {}, NO_ASSETS, tmp_path / "t.jpg")
    assert qualities == [92, 85, 75, 60] and dest.stat().st_size == 1_500_000


def test_an_earlier_thumbnail_is_replaced_only_once_the_new_one_is_whole(tmp_path, monkeypatch):
    dest = tmp_path / "t.jpg"
    dest.write_bytes(b"old")

    class Broken:
        def __init__(self, w, h): pass
        def __enter__(self): return self
        def __exit__(self, *e): pass
        def show(self, *a, **k): pass
        def jpeg(self, quality): raise RuntimeError("Chromium closed")
    monkeypatch.setattr(scene_render, "Renderer", Broken)
    with pytest.raises(RuntimeError):
        scene_render.save_thumbnail({}, {}, NO_ASSETS, dest)
    assert dest.read_bytes() == b"old"
    assert not list(tmp_path.glob("*.part*"))


def test_assets_become_addresses_and_none_stays_none():
    files = {"crests": {"home": Path("/a/b.png"), "away": None}, "picture": None, "panel": Path("/c.jpg")}
    out = scene_render.as_urls(files, lambda p: "u:" + p.name)
    assert out == {"crests": {"home": "u:b.png", "away": None}, "picture": None, "panel": "u:c.jpg"}


def test_assets_keep_numbers_as_they_are():
    files = {"video": Path("/m/stadium-lights.mp4"), "video_start": 3.0, "video_speed": 0.5, "music": None}
    assert scene_render.as_urls(files, lambda p: "u:" + p.name) == {
        "video": "u:stadium-lights.mp4", "video_start": 3.0, "video_speed": 0.5, "music": None}


def test_two_chromiums_never_start_at_the_same_moment(monkeypatch):
    """A thumbnail being saved while an export draws its intro: each starts its own
    Chromium on its own thread, one after the other."""
    import threading
    import time
    from types import SimpleNamespace
    starting, most, lock = [0], [0], threading.Lock()

    def slow(result):
        with lock:
            starting[0] += 1
            most[0] = max(most[0], starting[0])
        time.sleep(0.05)
        with lock:
            starting[0] -= 1
        return result
    page = SimpleNamespace(context=SimpleNamespace(new_cdp_session=lambda page: object()))
    browser = SimpleNamespace(new_page=lambda viewport: page, close=lambda: None)
    play = SimpleNamespace(chromium=SimpleNamespace(launch=lambda: slow(browser)), stop=lambda: None)
    monkeypatch.setattr(scene_render, "sync_playwright", lambda: SimpleNamespace(start=lambda: slow(play)))

    def open_one():
        with scene_render.Renderer(64, 36):
            pass
    threads = [threading.Thread(target=open_one) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most[0] == 1


def test_the_real_thumbnail_can_be_kept_for_a_look(tmp_path):
    """Writes the default thumbnail where a person can look at it, when asked to."""
    import os
    target = os.environ.get("KEEP_THUMBNAIL")
    if not target:
        pytest.skip("only when KEEP_THUMBNAIL names a file")
    look, facts = _scene()
    saved = scene_render.save_thumbnail(look, facts, NO_ASSETS, Path(target))
    assert saved.is_file() and 0 < saved.stat().st_size < scene_render.THUMBNAIL_LIMIT


# ---- intro and outro clips ----------------------------------------------------

GOALS = [{"t": 700.0, "kind": "goal_home"}, {"t": 1500.0, "kind": "goal_away"}]
STADIUM = scenes.bundled("stadium.jpg")


def _clip_settings(scene, which, length=6, **background):
    """An intro scene or outro layout's look and facts, as the app hands them over."""
    p = edit.clean({"home": {"name": "Aliso", "color": "#2d0a3c"}, "away": {"name": "Rivals FC", "color": "#b3121f"}})
    p["thumbnail"]["match"].update({"title": "WEEK 9", "date": "Sat 6 Dec"})
    p["marks"] = list(GOALS)
    p[scene]["scene" if scene == "intro" else "layout"] = which
    p[scene]["length"] = length
    p[scene]["background"].update(background)
    return scenes.look(p, scene), scenes.facts(p, [(0.0, 6000.0)])


def _render(kind, look, facts, dest, size=(320, 180), fps=10.0, length=2.0, background=None, assets=None, **kw):
    assets = assets or {"crests": {"home": None, "away": None}, "background": None}
    try:
        return scene_render.render_clip(kind, look, facts, assets, size, fps, length,
                                        background or scene_render.Background(None), dest, **kw)
    except Exception as e:
        if "xecutable" in str(e):
            pytest.skip("Chromium isn't installed")
        raise


def _frames_in(clip) -> int:
    said = subprocess.run([ffmpeg_path(), "-hide_banner", "-i", str(clip), "-map", "0:v", "-f", "null", "-"],
                          capture_output=True, text=True).stderr
    return int(re.findall(r"frame=\s*(\d+)", said)[-1])


def _pictures(clip, size):
    """Every frame of a clip as an RGB picture. Rounded exactly: ffmpeg 6.0's quick
    conversion to RGB comes out some 2 levels darker than the clip holds."""
    raw = subprocess.run([ffmpeg_path(), "-v", "error", "-i", str(clip), "-sws_flags", "accurate_rnd+full_chroma_int",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    step = size[0] * size[1] * 3
    return [Image.frombytes("RGB", size, raw[i:i + step]) for i in range(0, len(raw), step)]


def _red_video(path, seconds=3, sound=False):
    cmd = [ffmpeg_path(), "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s=320x180:r=25:d={seconds}"]
    if sound:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    subprocess.run(cmd + ["-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _differ(a, b) -> float:
    """How far apart two pictures are, on average over every channel of every pixel (0-255)."""
    pairs = zip(a.get_flattened_data(), b.get_flattened_data())
    return sum(abs(x - y) for p, q in pairs for x, y in zip(p, q)) / (a.width * a.height * 3)


@pytest.mark.usefixtures("real_ffmpeg")
def test_a_clip_has_exactly_the_frames_its_length_asks_for(tmp_path):
    look, facts = _clip_settings("outro", "classic")
    clip = _render("outro", look, facts, tmp_path / "outro.mp4")
    assert clip == tmp_path / "outro.mp4"
    assert _frames_in(clip) == 20


@pytest.mark.usefixtures("real_ffmpeg")
def test_a_clip_at_2997_frames_a_second_is_made_at_that_rate(tmp_path):
    look, facts = _clip_settings("intro", "teams")
    clip = _render("intro", look, facts, tmp_path / "intro.mp4", fps=29.97, length=1.0)
    assert _frames_in(clip) == 30
    info = export.video_info(clip)
    assert info["fps"] == 29.97 and (info["width"], info["height"]) == (320, 180)


@pytest.mark.usefixtures("real_ffmpeg")
@pytest.mark.parametrize("darken, low, high", [(0, 215, 255), (50, 100, 150)])
def test_a_video_background_shows_through_the_scene(tmp_path, darken, low, high):
    look, facts = _clip_settings("intro", "vs", kind="video", soft=False)
    back = scene_render.Background(_red_video(tmp_path / "red.mp4"), darken=darken)
    clip = _render("intro", look, facts, tmp_path / "intro.mp4", background=back)
    corner = _pictures(clip, (320, 180))[10].getpixel((2, 2))
    assert low <= corner[0] <= high and corner[1] < 40 and corner[2] < 40, corner


@pytest.mark.usefixtures("real_ffmpeg")
def test_a_clip_always_has_a_sound_track(tmp_path):
    look, facts = _clip_settings("intro", "teams")
    assert export.video_info(_render("intro", look, facts, tmp_path / "a.mp4"))["audio"]
    look, facts = _clip_settings("intro", "vs", kind="video")
    silent = scene_render.Background(_red_video(tmp_path / "red.mp4"), sound=1.0)        # a video with no sound
    assert export.video_info(_render("intro", look, facts, tmp_path / "b.mp4", background=silent))["audio"]
    loud = scene_render.Background(_red_video(tmp_path / "loud.mp4", sound=True), sound=0.2)
    assert export.video_info(_render("intro", look, facts, tmp_path / "c.mp4", background=loud))["audio"]


@pytest.mark.usefixtures("real_ffmpeg")
def test_stopping_while_rendering_leaves_nothing_behind(tmp_path):
    look, facts = _clip_settings("outro", "bar")
    done = []
    with pytest.raises(RuntimeError, match="Stopped."):
        _render("outro", look, facts, tmp_path / "outro.mp4", cancelled=lambda: len(done) == 3,
                progress_cb=lambda n, total: done.append((n, total)))
    assert done == [(1, 20), (2, 20), (3, 20)]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.usefixtures("real_ffmpeg")
def test_progress_counts_every_frame(tmp_path):
    look, facts = _clip_settings("outro", "split")
    done = []
    _render("outro", look, facts, tmp_path / "outro.mp4", length=1.0, progress_cb=lambda n, total: done.append((n, total)))
    assert done == [(n, 10) for n in range(1, 11)]


@pytest.mark.usefixtures("real_ffmpeg")
@pytest.mark.parametrize("kind, which, background", [
    ("intro", "vs", {"kind": "thumb", "soft": False}),                 # a sharp picture pushing in
    ("intro", "vs", {"kind": "photo", "soft": True, "darken": 30}),     # soft and darker
    ("intro", "vs", {"kind": "drawn", "soft": True}),
    ("outro", "split", {"kind": "photo", "soft": True, "darken": 35}),
    ("outro", "classic", {"kind": "glow", "soft": True}),
])
def test_a_still_background_comes_out_as_the_page_draws_it(tmp_path, kind, which, background):
    """The still behind a scene is drawn once and moved by ffmpeg; each frame must
    still look like the page's own drawing of that moment."""
    look, facts = _clip_settings(kind, which, length=4, **background)
    # The thumbnail's picture framed at a corner, so the push reaches past the stage's edge.
    look["background"]["thumb_picture"] = {"zoom": 1.5, "x": 0, "y": 100}
    size, fps = (480, 270), 5.0
    assets = {"crests": {"home": None, "away": None}, "background": STADIUM}
    clip = _render(kind, look, facts, tmp_path / "clip.mp4", size=size, fps=fps, length=4.0, assets=assets)
    frames = _pictures(clip, size)
    assert len(frames) == 20
    with scene_render.Renderer(*size) as page:
        page.show(kind, look, facts, scene_render.as_urls(assets, Path.as_uri))
        for n in (0, 9, 19):
            page.at(n / fps)
            drawn = Image.open(io.BytesIO(page.png())).convert("RGB")
            assert _differ(frames[n], drawn) < 2.5, n


@pytest.mark.usefixtures("real_ffmpeg")
def test_a_short_video_background_plays_again_until_the_clip_ends(tmp_path):
    look, facts = _clip_settings("outro", "classic", kind="video")
    short = scene_render.Background(_red_video(tmp_path / "red.mp4", seconds=1))       # and no sound
    clip = _render("outro", look, facts, tmp_path / "outro.mp4", background=short)
    frames = _pictures(clip, (320, 180))
    assert len(frames) == 20
    assert frames[15].getpixel((2, 2))[0] > 200


def _stuck_ffmpeg(tmp_path, monkeypatch):
    """An ffmpeg that takes every frame and then never finishes."""
    if os.name == "nt":
        pytest.skip("the stand-in ffmpeg is a shell script")
    stuck = tmp_path / "bin" / "ffmpeg"
    stuck.parent.mkdir()
    stuck.write_text("#!/bin/sh\ncat > /dev/null\nexec sleep 600\n")
    stuck.chmod(stuck.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(tools, "ffmpeg_path", lambda: str(stuck))
    return tmp_path / "clips"


def test_stop_works_while_a_clip_is_finishing(tmp_path, monkeypatch):
    folder = _stuck_ffmpeg(tmp_path, monkeypatch)
    look, facts = _clip_settings("intro", "teams")
    done = []
    with pytest.raises(RuntimeError, match="Stopped."):
        _render("intro", look, facts, folder / "intro.mp4", length=0.5, progress_cb=lambda n, total: done.append(n),
                cancelled=lambda: len(done) == 5)
    assert done == [1, 2, 3, 4, 5]
    assert list(folder.iterdir()) == []


def test_a_clip_that_never_finishes_is_given_up_on(tmp_path, monkeypatch):
    folder = _stuck_ffmpeg(tmp_path, monkeypatch)
    monkeypatch.setattr(scene_render, "finishing_time", lambda frames: 1.0)
    look, facts = _clip_settings("intro", "teams")
    with pytest.raises(RuntimeError, match="The intro took too long to finish."):
        _render("intro", look, facts, folder / "intro.mp4", length=0.5)
    assert list(folder.iterdir()) == []


def test_the_background_for_a_game_clip_comes_from_the_right_half_at_half_speed(tmp_path):
    halves, lengths = [tmp_path / "1.mp4", tmp_path / "2.mp4"], [100.0, 100.0]
    look, _ = _clip_settings("outro", "classic", kind="game", game_t=150.0, sound="low", soft=True, darken=35)
    back = scene_render.background_for(look, "outro", halves, lengths, lambda name: None)
    # Half speed: the 6 s outro shows 3 s of the game, so it fits in the second half from 50 s.
    assert back == scene_render.Background(halves[1], start=50.0, speed=0.5, blur=8.64, darken=35, sound=0.2)
    # Too near the end of the half to play 3 s there: it starts early enough to fit.
    look["background"]["game_t"] = 99.0
    back = scene_render.background_for(look, "outro", halves, lengths, lambda name: None)
    assert (back.path, back.start, back.speed) == (halves[0], 97.0, 0.5)
    look["background"]["game_t"] = None                     # no moment picked yet: nothing from the game
    assert scene_render.background_for(look, "outro", halves, lengths, lambda name: None).path is None


def test_the_split_outros_background_is_the_game_carrying_on_from_its_end(tmp_path):
    halves, lengths = [tmp_path / "1.mp4", tmp_path / "2.mp4"], [100.0, 100.0]
    look, _ = _clip_settings("outro", "split")
    look["background"].update(kind="game", game_t=150.0, ending=True, soft=False, darken=0, sound="off")
    back = scene_render.background_for(look, "outro", halves, lengths, lambda name: None)
    assert back == scene_render.Background(halves[1], start=50.0, speed=1.0, blur=0.0, darken=0, sound=0.0)
    look["background"]["game_t"] = 199.8              # the recording stops just after the whistle
    back = scene_render.background_for(look, "outro", halves, lengths, lambda name: None)
    assert (back.path, back.start, back.speed) == (halves[1], 99.0, 1.0)


def test_the_background_for_each_kind_of_video(tmp_path):
    kept = tmp_path / "abcdef012345.mp4"
    found = lambda name: kept if name == kept.name else None
    look, _ = _clip_settings("intro", "vs", kind="stadium", start=3.0, soft=True, darken=0, sound="full")
    stadium = scene_render.background_for(look, "intro", [], [], found)
    assert stadium.path == scenes.bundled("stadium-lights.mp4")
    assert (stadium.start, stadium.speed, stadium.blur, stadium.sound) == (3.0, 1.0, 8.64, 1.0)
    look, _ = _clip_settings("outro", "bar", kind="video", file=kept.name, start=2.0, soft=False, darken=35)
    video = scene_render.background_for(look, "outro", [], [], found)
    assert video == scene_render.Background(kept, start=2.0, darken=35)
    look["background"]["file"] = "000000000000.mp4"              # a kept video that has gone
    assert scene_render.background_for(look, "outro", [], [], found).path is None
    for still in ("thumb", "drawn", "photo"):
        look, _ = _clip_settings("intro", "vs", kind=still)
        assert scene_render.background_for(look, "intro", [], [], found) == scene_render.Background(None)
    look, _ = _clip_settings("intro", "teams", kind="stadium")          # the Teams scene has nothing behind it
    assert scene_render.background_for(look, "intro", [], [], found) == scene_render.Background(None)


@pytest.mark.parametrize("soft, darken, expected", [(True, 0, 15.0), (False, 0, 20.0), (True, 40, 49.0), (False, 50, 60.0)])
def test_the_match_ups_own_dimming_darkens_a_video_behind_it(soft, darken, expected):
    """The page dims a still behind the Match-up to .85 (soft) or .8 of its brightness, then
    darkens it; a video behind it is dimmed the same way, by ffmpeg."""
    look, _ = _clip_settings("intro", "vs", kind="stadium", soft=soft, darken=darken)
    assert scene_render.background_for(look, "intro", [], [], lambda name: None).darken == pytest.approx(expected)


def test_rates_people_record_at_are_written_exactly():
    assert scene_render.rate(29.97) == "30000/1001"
    assert scene_render.rate(59.94) == "60000/1001"
    assert scene_render.rate(23.976) == "24000/1001"
    assert scene_render.rate(29.971) == "30000/1001"
    assert scene_render.rate(30.0) == "30"
    assert scene_render.rate(25.0) == "25"
    assert scene_render.rate(60) == "60"


def test_a_scene_shown_see_through_stays_see_through_in_its_pictures():
    look, facts = _clip_settings("outro", "classic", kind="video")
    try:
        with scene_render.Renderer(320, 180) as page:
            page.show("outro", look, facts, {"crests": {}}, transparent=True)
            page.at(3.0)
            see_through = Image.open(io.BytesIO(page.png())).convert("RGBA")
            page.show("outro", look, facts, {"crests": {}})
            page.at(3.0)
            solid = Image.open(io.BytesIO(page.png())).convert("RGBA")
    except Exception as e:
        if "xecutable" in str(e):
            pytest.skip("Chromium isn't installed")
        raise
    assert see_through.getpixel((0, 0))[3] == 0
    assert solid.getpixel((0, 0))[3] == 255


def test_the_first_frame_piped_always_has_alpha():
    def png(mode):
        out = io.BytesIO()
        Image.new(mode, (8, 8), "red").save(out, "PNG")
        return out.getvalue()
    rgba = png("RGBA")
    assert scene_render.with_alpha(rgba) is rgba
    assert Image.open(io.BytesIO(scene_render.with_alpha(png("RGB")))).mode == "RGBA"


def test_a_frame_that_cannot_be_drawn_says_why_not_that_it_took_too_long(tmp_path, monkeypatch):
    from PIL import UnidentifiedImageError
    folder = _stuck_ffmpeg(tmp_path, monkeypatch)
    folder.mkdir()

    class Broken:
        transparent = True
        def at(self, t):
            pass
        def png(self):
            return b"not a png at all"
    with pytest.raises(UnidentifiedImageError):
        scene_render._pipe(Broken(), [tools.ffmpeg_path()], 3, 30.0, folder / "said.log", None, None, "intro")
