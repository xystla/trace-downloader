import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

GB = 1_000_000_000


@pytest.fixture
def ed(monkeypatch, tmp_path):
    """A worker with one saved game; video facts and the export itself are faked."""
    from trace_grabber import paths
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(paths, "data_dir", lambda: data)
    from gui import worker
    monkeypatch.setattr(worker, "DATA", data)
    root = tmp_path / "library"
    w = worker.Worker.__new__(worker.Worker)
    w._accounts = SimpleNamespace(active=SimpleNamespace(
        id="demo", label="Tiger Sharks", output_dir=lambda base: root, state_path=lambda r: data / "state.json"))
    w._cfg = SimpleNamespace(output_dir=root, combine_halves=False, quality="highest", file_name="")
    w._cancel = threading.Event()
    w._lengths = {}
    w.module, w.root, w.data = worker, root, data
    w.args = ("demo-7", "2026-09-22", "Rivals")
    w.game_root = root / "2026-09-22_vs-rivals"
    monkeypatch.setattr(worker.export, "video_info", lambda path: {
        "duration": 1500.0 if "half" in Path(path).name else 4480.0, "width": 1920, "height": 1080, "bitrate": 5000, "audio": True, "fps": 30.0})
    monkeypatch.setattr(worker.space, "free", lambda folder: 500 * GB)
    w.exports = []
    w.sounds = []
    def export(project, files, dest, quality="best", progress_cb=None, on_proc=None, crests=None, sound=True):
        w.sounds.append(sound)
        w.exports.append((project["home"]["code"], [Path(f).name for f in files], quality, sorted(crests or {})))
        if progress_cb:
            progress_cb(50, 600.0)
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(b"edited")
    monkeypatch.setattr(worker.export, "export", export)
    return w


def _video(ed, *names):
    full = ed.game_root / "Full Game"
    full.mkdir(parents=True, exist_ok=True)
    for name in names:
        (full / name).write_bytes(b"x" * 1000)


MARKS = [{"id": "a", "kind": "start", "t": 10}, {"id": "b", "kind": "end", "t": 1300}]


def _picture(path, colour=(200, 30, 30)):
    from PIL import Image
    Image.new("RGB", (300, 300), colour).save(path)
    return str(path)


def test_saved_looks_are_kept_with_the_apps_own_data(ed):
    assert ed.edit_looks() == []
    assert [look["name"] for look in ed.edit_look_save("Night games", {"font": "anton"})] == ["Night games"]
    assert (ed.data / "edit_looks.json").exists() and ed.edit_looks()[0]["bug"]["font"] == "anton"
    assert ed.edit_look_delete("Night games") == []


def test_a_crest_is_added_shown_and_removed(ed, tmp_path):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    assert ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]["crests"] == {"home": False, "away": False, "league": False}
    ed.edit_crest(*ed.args, "away", _picture(tmp_path / "rivals.jpg"))
    assert (ed.game_root / "Edit" / "crest-away.png").exists()
    assert set(ed.edit_crest_images(*ed.args, {"home": True, "away": True, "league": True})) == {"away"}
    ed.edit_crest(*ed.args, "away", None)
    assert not (ed.game_root / "Edit" / "crest-away.png").exists()
    with pytest.raises(RuntimeError, match="isn't a picture"):
        ed.edit_crest(*ed.args, "home", str(tmp_path / "nothing.png"))


def test_a_crest_ticked_but_gone_from_disk_is_unticked_on_opening(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["crests"] = {"home": True, "away": True, "league": False}
    project["marks"] = MARKS
    ed.edit_save(*ed.args, project)
    assert ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]["crests"] == {"home": False, "away": False, "league": False}


def test_your_own_crest_and_the_league_one_are_there_for_the_next_game(ed, tmp_path):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")
    ed.edit_crest(*ed.args, "home", _picture(tmp_path / "us.png"))
    ed.edit_crest(*ed.args, "league", _picture(tmp_path / "league.png", (0, 200, 180)))
    ed.edit_crest(*ed.args, "away", _picture(tmp_path / "them.png"))
    other = ed.root / "2026-09-29_vs-united" / "Full Game"
    other.mkdir(parents=True)
    (other / "2026-09-29_vs-united.mp4").write_bytes(b"x")
    fresh = ed.edit_open("demo-8", "2026-09-29", "United", "Tiger Sharks", "United")["project"]
    assert fresh["crests"] == {"home": True, "away": False, "league": True}        # not the other team's
    assert (ed.root / "2026-09-29_vs-united" / "Edit" / "crest-home.png").exists()
    # Taking your crest off forgets it for later games too.
    ed.edit_crest("demo-8", "2026-09-29", "United", "home", None)
    third = ed.root / "2026-10-06_vs-athletic" / "Full Game"
    third.mkdir(parents=True)
    (third / "2026-10-06_vs-athletic.mp4").write_bytes(b"x")
    assert ed.edit_open("demo-9", "2026-10-06", "Athletic", "Tiger Sharks", "Athletic")["project"]["crests"] == {"home": False, "away": False, "league": True}


def test_the_export_is_given_the_crests_the_edit_shows(ed, tmp_path):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    ed.edit_crest(*ed.args, "home", _picture(tmp_path / "us.png"))
    ed.edit_crest(*ed.args, "away", _picture(tmp_path / "them.png"))
    project["crests"] = {"home": True, "away": False, "league": False}             # the away crest is there but switched off
    project["marks"] = MARKS
    ed.edit_save(*ed.args, project)
    ed.export_edit(*ed.args, "best")
    assert ed.exports[-1][3] == ["home"]


def test_a_new_edit_starts_from_the_two_teams(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    opened = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")
    assert opened["project"]["home"]["code"] == "TIG" and opened["project"]["away"]["code"] == "RIV"
    assert opened["project"]["marks"] == [] and opened["durations"] == [4480.0] and opened["height"] == 1080
    assert [Path(f).name for f in opened["files"]] == ["2026-09-22_vs-rivals.mp4"]


def test_an_edit_needs_the_full_game(ed):
    with pytest.raises(RuntimeError, match="Download the full game first"):
        ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")


def test_a_saved_edit_comes_back_and_your_team_is_remembered_for_the_next_game(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["home"].update(code="TSH", color="#ff8800")
    project["bug"] = {"size": 1.4, "font": "bebas", "color": "#0a2a5c", "clock": 10, "strip": 20, "round": 23, "timer": "right", "animate": False, "design": "blocks", "color2": "#00aaff", "crest_shadow": True, "timer_full": True, "timer_text": 75}
    project["marks"] = MARKS
    kept = ed.edit_save(*ed.args, project)
    assert kept["home"]["code"] == "TSH" and (ed.game_root / "Edit" / "edit.json").exists()
    assert ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]["marks"] == kept["marks"]
    other = ed.root / "2026-09-29_vs-united" / "Full Game"
    other.mkdir(parents=True)
    (other / "2026-09-29_vs-united.mp4").write_bytes(b"x")
    fresh = ed.edit_open("demo-8", "2026-09-29", "United", "Tiger Sharks", "United")["project"]
    assert fresh["home"] == {"name": "Tiger Sharks", "code": "TSH", "color": "#ff8800"} and fresh["away"]["code"] == "UNI"
    assert fresh["bug"] == {"size": 1.4, "font": "bebas", "color": "#0a2a5c", "clock": 10, "strip": 20, "round": 23, "timer": "right", "animate": False, "design": "blocks", "color2": "#00aaff", "crest_shadow": True, "timer_full": True, "timer_text": 75}                # the bug's look carries over too


def test_two_half_files_are_edited_as_one_game(ed):
    _video(ed, "2026-09-22_vs-rivals_half1.mp4", "2026-09-22_vs-rivals_half2.mp4")
    assert ed.edit_open(*ed.args, "T", "R")["durations"] == [1500.0, 1500.0]


def test_exporting_writes_the_edited_game_beside_the_original(ed):
    _video(ed, "2026-09-22_vs-rivals_half1.mp4", "2026-09-22_vs-rivals_half2.mp4")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["marks"] = MARKS
    ed.edit_save(*ed.args, project)
    seen = []
    path = ed.export_edit(*ed.args, "faster", on_progress=lambda pct, done: seen.append(pct))
    assert Path(path) == ed.game_root / "Edited" / "2026-09-22_vs-rivals (edited).mp4"        # no '_half1' in the name
    assert ed.exports == [("TIG", ["2026-09-22_vs-rivals_half1.mp4", "2026-09-22_vs-rivals_half2.mp4"], "faster", [])]
    assert seen == [50]
    assert ed._game_media(*ed.args)["edited"] == [{"label": "Edited game", "path": path}]
    assert sorted(p.name for p in (ed.game_root / "Full Game").iterdir()) == [
        "2026-09-22_vs-rivals_half1.mp4", "2026-09-22_vs-rivals_half2.mp4"]                # the originals are untouched


def test_there_is_nothing_to_export_before_an_edit_is_saved(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    with pytest.raises(RuntimeError, match="no edit for this game yet"):
        ed.export_edit(*ed.args, "best")
    assert ed.exports == []


def test_an_export_that_will_not_fit_is_refused_first(ed, monkeypatch):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    ed.edit_save(*ed.args, {"marks": MARKS})
    monkeypatch.setattr(ed.module.space, "free", lambda folder: 100)
    with pytest.raises(ed.module.space.NotEnoughSpace):
        ed.export_edit(*ed.args, "best")
    assert ed.exports == []


def test_room_is_checked_for_an_export_bigger_than_the_original(ed, monkeypatch):
    # At the best quality a real game came out nearly twice the size of its source.
    _video(ed, "2026-09-22_vs-rivals.mp4")                        # 1000 bytes
    ed.edit_save(*ed.args, {"marks": MARKS})
    margin = ed.module.space.MARGIN
    monkeypatch.setattr(ed.module.space, "free", lambda folder: 1500 + margin)
    with pytest.raises(ed.module.space.NotEnoughSpace):
        ed.export_edit(*ed.args, "best")
    monkeypatch.setattr(ed.module.space, "free", lambda folder: 2000 + margin)
    ed.export_edit(*ed.args, "best")
    assert len(ed.exports) == 1


def test_an_export_without_sound_is_asked_for_that_way(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["marks"] = MARKS
    ed.edit_save(*ed.args, project)
    ed.export_edit(*ed.args, "best")
    ed.export_edit(*ed.args, "best", sound=False)
    assert ed.sounds == [True, False]


def _tracked(seconds, people, fps=2):
    """A half's tracking file: `people(t)` says who is where at each moment."""
    return {"setup": {"fps": fps}, "frm": [{"t": i * 100 // fps, "a": people(i / fps)} for i in range(seconds * fps)]}


def _half(t):
    """A half of 300 seconds' play: lined up for 20, playing, walking off for 10, then gone."""
    import math
    spot = lambda x, y: {"l": [round(x), round(y)]}
    if t < 20:
        return {str(p): spot(150 + 50 * p, 300 + 30 * (p % 5)) for p in range(14)}
    if t < 320:
        return {str(p): spot(500 + 300 * math.sin(t / 3 + p), 500 + 150 * math.sin(t / 2 + 2 * p)) for p in range(14)}
    if t < 330:
        return {str(p): spot(400 + 10 * p, 120 + 55 * p) for p in range(14)}
    return {"90": spot(500, 20)}


def monkeypatch_whistle(ed, heard):
    ed.module.whistle.heard = heard


@pytest.fixture
def quiet(ed):
    """Whatever a test does to the whistle listening is undone after it."""
    kept = ed.module.whistle.heard
    yield
    ed.module.whistle.heard = kept


def test_marks_are_suggested_from_each_halfs_tracking_timed_by_the_videos(ed, quiet):
    _video(ed, "2026-09-22_vs-rivals_half1.mp4", "2026-09-22_vs-rivals_half2.mp4")       # 1500 seconds each
    asked = []
    def get(url, timeout=None):
        asked.append(url)
        return SimpleNamespace(ok=True, json=lambda: _tracked(400, _half))
    ed._ctx = SimpleNamespace(request=SimpleNamespace(get=get))
    ed._resolve_masters = lambda team, game_id: [f"https://t/api/teams/{team}/games/{game_id}/gamevideo{h}.hls/game_video.m3u8"
                                                 for h in (1, 2)]
    listened = []
    def heard(path, start, seconds):
        listened.append(Path(path).name)
        # the second half's whistle for the end, 318 seconds into that file
        return [(318.0, 319.5)] if "half2" in Path(path).name and start <= 318.0 <= start + seconds else []
    monkeypatch_whistle(ed, heard)
    found = ed._edit_suggest(*ed.args)
    assert asked == [f"https://t/api/teams/demo/games/demo-7/radar{h}_dynamic.json" for h in (1, 2)]
    assert [m["kind"] for m in found] == ["start", "break", "resume", "end"]
    # The second half's marks are timed from the end of the first half's video, not of its tracking.
    assert found[2]["t"] == found[0]["t"] + 1500.0
    # Each stretch is listened to in the file it falls in, and a whistle there is put on the game's clock.
    assert listened == ["2026-09-22_vs-rivals_half1.mp4"] * 2 + ["2026-09-22_vs-rivals_half2.mp4"] * 2
    assert found[3]["t"] == 1500.0 + 319.5 + 1.0


def test_no_marks_are_suggested_without_tracking_or_without_the_video(ed):
    ed._ctx = SimpleNamespace(request=SimpleNamespace(get=lambda url, timeout=None: SimpleNamespace(ok=False)))
    ed._resolve_masters = lambda team, game_id: ["https://t/api/teams/demo/games/demo-7/gamevideo1.hls/game_video.m3u8"]
    with pytest.raises(RuntimeError, match="Download the full game first"):
        ed._edit_suggest(*ed.args)
    _video(ed, "2026-09-22_vs-rivals.mp4")
    assert ed._edit_suggest(*ed.args) == []


def test_saving_an_edit_remembers_its_thumbnail_look_for_the_next_game(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["thumbnail"]["design"] = "panel"
    project["thumbnail"]["match"]["title"] = "WEEK 9"
    ed.edit_save(*ed.args, project)
    (ed.game_root / "Edit" / "edit.json").unlink()
    thumbnail = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]["thumbnail"]
    assert thumbnail["design"] == "panel"
    assert thumbnail["match"]["title"] == "" and thumbnail["match"]["date"] == "Tue 22 Sep"


def test_an_edit_saved_before_this_change_opens_with_the_default_thumbnail(ed):
    from trace_grabber import scenes
    _video(ed, "2026-09-22_vs-rivals.mp4")
    (ed.game_root / "Edit").mkdir(parents=True)
    (ed.game_root / "Edit" / "edit.json").write_text(json.dumps({"home": {"name": "Tiger Sharks"}}), encoding="utf-8")
    assert ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]["thumbnail"] == scenes.THUMBNAIL


def test_a_picked_file_is_kept_once_in_the_data_folder(ed, tmp_path):
    song = tmp_path / "Goal Song.MP3"
    song.write_bytes(b"la la la")
    name = ed.keep_media(str(song), "music")
    assert name.endswith(".mp3") and len(name.split(".")[0]) == 12
    assert ed.keep_media(str(song), "music") == name
    assert [p.name for p in (ed.data / "edit_media").iterdir()] == [name]
    assert ed.media_path(name) == ed.data / "edit_media" / name
    exe = tmp_path / "virus.exe"
    exe.write_bytes(b"x")
    with pytest.raises(RuntimeError, match="TraceDown can't use that file"):
        ed.keep_media(str(exe), "picture")
    with pytest.raises(RuntimeError):
        ed.keep_media(str(song), "video")                         # a song isn't a video
    for bad in ("../x", "a/b.mp3", "a\\b.mp3", ".", "..", ".hidden", "gone.mp3"):
        assert ed.media_path(bad) is None


def test_your_thumbnail_crest_follows_you_to_the_next_game(ed, tmp_path):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    for folder in ("2026-09-29_vs-united", "2026-10-06_vs-athletic"):
        full = ed.root / folder / "Full Game"
        full.mkdir(parents=True)
        (full / f"{folder}.mp4").write_bytes(b"x")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    ed.edit_scene_crest(*ed.args, "home", _picture(tmp_path / "us.png"))
    ed.edit_scene_crest(*ed.args, "away", _picture(tmp_path / "them.png"))
    assert (ed.game_root / "Edit" / "crest-thumb-home.png").exists()
    assert (ed.game_root / "Edit" / "crest-thumb-away.png").exists()
    project["thumbnail"]["crests"] = {"home": True, "away": True}
    ed.edit_save(*ed.args, project)
    fresh = ed.edit_open("demo-8", "2026-09-29", "United", "Tiger Sharks", "United")["project"]["thumbnail"]["crests"]
    assert fresh == {"home": True, "away": False}
    assert (ed.root / "2026-09-29_vs-united" / "Edit" / "crest-thumb-home.png").exists()
    # A thumbnail crest whose picture has gone isn't shown.
    (ed.game_root / "Edit" / "crest-thumb-away.png").unlink()
    assert ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]["thumbnail"]["crests"] == {"home": True, "away": False}
    # Taking it off forgets it for later games too.
    ed.edit_scene_crest("demo-8", "2026-09-29", "United", "home", None)
    assert not (ed.data / "edit_crests" / "demo-thumb-home.png").exists()
    assert ed.edit_open("demo-9", "2026-10-06", "Athletic", "Tiger Sharks", "Athletic")["project"]["thumbnail"]["crests"] == {"home": False, "away": False}


def test_a_frame_from_the_second_half_is_read_from_the_second_file(ed, monkeypatch):
    _video(ed, "2026-09-22_vs-rivals_half1.mp4", "2026-09-22_vs-rivals_half2.mp4")
    commands = []
    def run(cmd, **kwargs):
        commands.append(cmd)
        Path(cmd[-1]).write_bytes(b"jpeg")
        return SimpleNamespace(returncode=0, stderr="")
    monkeypatch.setattr(ed.module.subprocess, "run", run)
    frame = ed.edit_frame(*ed.args, 1600.0)
    assert frame == ed.game_root / "Edit" / "frame.jpg" and frame.read_bytes() == b"jpeg"
    command = commands[0]
    assert command[command.index("-ss") + 1] == "100.000"
    assert any("_half2" in part for part in command)
    assert not list((ed.game_root / "Edit").glob("*.part*"))


def test_the_thumbnail_is_named_after_the_game_in_its_edited_folder(ed, monkeypatch):
    _video(ed, "2026-09-22_vs-rivals_half1.mp4", "2026-09-22_vs-rivals_half2.mp4")
    ed.edit_save(*ed.args, ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"])
    seen = []
    monkeypatch.setattr(ed.module.scene_render, "save_thumbnail",
                        lambda look, facts, assets, dest: seen.append((look["design"], facts["home"]["name"], dest)) or dest)
    path = ed.save_thumbnail(*ed.args)
    assert path == str(ed.game_root / "Edited" / "2026-09-22_vs-rivals thumbnail.jpg")
    assert seen[0][0] == "floodlights" and seen[0][1] == "Tiger Sharks"


def test_the_thumbnail_uses_its_own_crest_over_the_score_bugs(ed, tmp_path):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    ed.edit_crest(*ed.args, "home", _picture(tmp_path / "bug.png"))
    ed.edit_crest(*ed.args, "away", _picture(tmp_path / "bug2.png"))
    ed.edit_scene_crest(*ed.args, "home", _picture(tmp_path / "own.png"))
    project["crests"].update(home=True, away=True)
    project["thumbnail"]["crests"] = {"home": True, "away": False}
    crests = ed.scene_files(*ed.args, project, "thumbnail")["crests"]
    assert crests["home"] == ed.game_root / "Edit" / "crest-thumb-home.png"
    assert crests["away"] == ed.game_root / "Edit" / "crest-away.png"
    project["crests"].update(home=False, away=False)
    project["thumbnail"]["crests"] = {"home": False, "away": False}
    assert ed.scene_files(*ed.args, project, "thumbnail")["crests"] == {"home": None, "away": None}


def test_a_kept_picture_that_has_gone_falls_back_to_the_stadium(ed, tmp_path):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    kept = ed.keep_media(_picture(tmp_path / "pic.png"), "picture")
    project["thumbnail"]["floodlights"]["picture"]["file"] = kept
    assert ed.scene_files(*ed.args, project, "thumbnail")["picture"] == ed.data / "edit_media" / kept
    (ed.data / "edit_media" / kept).unlink()
    assert ed.scene_files(*ed.args, project, "thumbnail")["picture"] is None
    # The game's own frame is the panel's right side when asked for, once it has been grabbed.
    project["thumbnail"]["panel"]["right"] = "frame"
    assert ed.scene_files(*ed.args, project, "thumbnail")["panel"] is None
    (ed.game_root / "Edit").mkdir(parents=True, exist_ok=True)
    (ed.game_root / "Edit" / "frame.jpg").write_bytes(b"jpeg")
    assert ed.scene_files(*ed.args, project, "thumbnail")["panel"] == ed.game_root / "Edit" / "frame.jpg"


def _other_game(ed, folder="2026-09-29_vs-united"):
    full = ed.root / folder / "Full Game"
    full.mkdir(parents=True, exist_ok=True)
    (full / f"{folder}.mp4").write_bytes(b"x")


def test_saving_an_old_game_keeps_the_thumbnail_look_the_next_game_starts_with(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    _other_game(ed)
    _other_game(ed, "2026-10-06_vs-athletic")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["thumbnail"]["design"] = "panel"
    ed.edit_save(*ed.args, project)
    # Game B has an edit from before thumbnails: it holds the default look.
    old = ed.root / "2026-09-29_vs-united" / "Edit"
    old.mkdir(parents=True)
    (old / "edit.json").write_text(json.dumps({"home": {"name": "Tiger Sharks"}}), encoding="utf-8")
    b = ed.edit_open("demo-8", "2026-09-29", "United", "Tiger Sharks", "United")["project"]
    assert b["thumbnail"]["design"] != "panel"
    b["marks"] = MARKS
    ed.edit_save("demo-8", "2026-09-29", "United", b)
    c = ed.edit_open("demo-9", "2026-10-06", "Athletic", "Tiger Sharks", "Athletic")["project"]
    assert c["thumbnail"]["design"] == "panel"


def test_changing_the_thumbnail_of_an_old_game_is_remembered(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    _other_game(ed)
    old = ed.game_root / "Edit"
    old.mkdir(parents=True)
    (old / "edit.json").write_text(json.dumps({"home": {"name": "Tiger Sharks"}}), encoding="utf-8")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["thumbnail"]["design"] = "colours"
    ed.edit_save(*ed.args, project)
    fresh = ed.edit_open("demo-8", "2026-09-29", "United", "Tiger Sharks", "United")["project"]
    assert fresh["thumbnail"]["design"] == "colours"


def test_changing_only_the_intro_and_outro_is_remembered_for_the_next_game(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    _other_game(ed)
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["thumbnail"]["design"] = "panel"
    project["marks"] = MARKS
    ed.edit_save(*ed.args, project)
    project["intro"].update(on=True, scene="teams", match={"title": "FINAL"})
    project["intro"]["teams"]["away"]["color"] = "#00ff00"
    ed.edit_save(*ed.args, project)
    project["outro"].update(on=True, layout="split")       # a save that changes only Add outro and its layout
    project["outro"]["teams"]["away"]["color"] = "#0000ff"
    ed.edit_save(*ed.args, project)
    fresh = ed.edit_open("demo-8", "2026-09-29", "United", "Tiger Sharks", "United")["project"]
    assert fresh["thumbnail"]["design"] == "panel"
    assert fresh["intro"]["on"] and fresh["intro"]["scene"] == "teams"
    assert fresh["outro"]["on"] and fresh["outro"]["layout"] == "split"
    # ...but not this match's parts: the opponent's colours and the intro's own title.
    assert fresh["intro"]["match"] is None and fresh["intro"]["teams"]["away"]["color"] is None
    assert fresh["outro"]["teams"]["away"]["color"] is None


def test_saving_an_old_game_keeps_the_intro_and_outro_the_next_game_starts_with(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    _other_game(ed)
    _other_game(ed, "2026-10-06_vs-athletic")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["intro"].update(on=True, scene="teams")
    project["outro"].update(on=True, layout="bar")
    ed.edit_save(*ed.args, project)
    # Game B has an edit from before intros and outros: it holds the defaults.
    old = ed.root / "2026-09-29_vs-united" / "Edit"
    old.mkdir(parents=True)
    (old / "edit.json").write_text(json.dumps({"home": {"name": "Tiger Sharks"}}), encoding="utf-8")
    b = ed.edit_open("demo-8", "2026-09-29", "United", "Tiger Sharks", "United")["project"]
    assert not b["intro"]["on"] and not b["outro"]["on"]
    b["marks"] = MARKS
    b["thumbnail"]["design"] = "colours"                  # its thumbnail changes, so that one is remembered
    ed.edit_save("demo-8", "2026-09-29", "United", b)
    c = ed.edit_open("demo-9", "2026-10-06", "Athletic", "Tiger Sharks", "Athletic")["project"]
    assert c["intro"]["on"] and c["intro"]["scene"] == "teams"
    assert c["outro"]["on"] and c["outro"]["layout"] == "bar"
    assert c["thumbnail"]["design"] == "colours"


def test_only_a_name_the_app_kept_a_file_under_is_a_kept_file(ed, tmp_path):
    from trace_grabber import scenes
    pic = tmp_path / "pic.png"
    _picture(pic)
    kept = ed.keep_media(str(pic), "picture")
    assert ed.media_path(kept) == ed.data / "edit_media" / kept
    for bad in ("D:x.jpg", "../x.jpg", "ABCDEF012345.jpg", "0123456789a.jpg", "0123456789abc.jpg", "0123456789ab.exe"):
        (ed.data / "edit_media").mkdir(exist_ok=True)
        assert ed.media_path(bad) is None
        assert scenes.clean_thumbnail({"floodlights": {"picture": {"file": bad}}})["floodlights"]["picture"]["file"] is None
    assert scenes.clean_thumbnail({"floodlights": {"picture": {"file": kept}}})["floodlights"]["picture"]["file"] == kept


# ---- an export with an intro or outro --------------------------------------------

@pytest.fixture
def made(ed, monkeypatch):
    """The worker with the intro and outro faked: each clip is a small file, and what the
    clips, the songs and the export were given is kept. The game is one 4480 s file."""
    from trace_grabber import music, scene_render
    _video(ed, "2026-09-22_vs-rivals.mp4")
    ed.clips, ed.joined, ed.songs = [], [], []

    def render_clip(kind, look, facts, assets, size, fps, length, background, dest, progress_cb=None, cancelled=None):
        ed.clips.append(SimpleNamespace(kind=kind, look=look, facts=facts, assets=assets, size=size, fps=fps,
                                        length=length, background=background, dest=Path(dest)))
        frames = round(length * fps)
        for n in range(frames):
            if cancelled is not None and cancelled():
                raise RuntimeError("Stopped.")
            if progress_cb:
                progress_cb(n + 1, frames)
        Path(dest).write_bytes(b"clip")
        return Path(dest)
    monkeypatch.setattr(scene_render, "render_clip", render_clip)

    def export(project, files, dest, quality="best", progress_cb=None, on_proc=None, crests=None, sound=True,
               intro=None, outro=None, cues=(), duck=()):
        ed.joined.append(SimpleNamespace(intro=intro, outro=outro, cues=list(cues), duck=list(duck),
                                         there=[end.clip.is_file() for end in (intro, outro) if end]))
        if progress_cb:
            progress_cb(50, 600.0)
            progress_cb(100, 1200.0)
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(b"edited")
    monkeypatch.setattr(ed.module.export, "export", export)
    monkeypatch.setattr(music, "loudness", lambda path, cache: ed.songs.append(Path(path).name) or -16.0)
    monkeypatch.setattr(music, "song_end", lambda path, threshold=0.03: 90.0)
    monkeypatch.setattr(music, "length", lambda path: 95.0)
    return ed


def _with_scenes(ed, marks=MARKS, **changes):
    """Save the game's edit with these intro and outro settings (nested dicts merge)."""
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    project["marks"] = marks
    for kind, settings in changes.items():
        for key, value in settings.items():
            if isinstance(value, dict):
                project[kind][key].update(value)
            else:
                project[kind][key] = value
    ed.edit_save(*ed.args, project)
    return project


def test_an_export_without_intro_or_outro_renders_nothing_and_reports_progress_as_before(ed, monkeypatch):
    from trace_grabber import scene_render
    _video(ed, "2026-09-22_vs-rivals.mp4")
    monkeypatch.setattr(scene_render, "render_clip", lambda *a, **k: pytest.fail("nothing is rendered"))
    _with_scenes(ed)
    seen, notes = [], []
    ed.export_edit(*ed.args, "best", on_progress=lambda *a: seen.append(a), on_note=notes.append,
                   cancelled=lambda: False)
    assert seen == [(50, 600.0)] and notes == []
    assert len(ed.exports) == 1                    # the export was asked for exactly as before (no intro, outro or music)


def test_the_intro_is_rendered_at_the_games_size_and_rate(made, monkeypatch):
    monkeypatch.setattr(made.module.export, "video_info", lambda path, need_picture=True: {
        "duration": 4480.0, "width": 1280, "height": 720, "bitrate": 5000, "audio": True, "fps": 29.97})
    _with_scenes(made, intro={"on": True})
    made.export_edit(*made.args, "best")
    (clip,) = made.clips
    assert (clip.kind, clip.size, clip.fps, clip.length) == ("intro", (1280, 720), 29.97, 6)
    assert clip.facts["home"]["name"] == "Tiger Sharks" and clip.look["teams"]["home"]["color"]
    (joined,) = made.joined
    assert joined.intro.length == 6 and joined.outro is None and joined.there == [True]
    assert joined.intro.sound is False                            # the stadium lights are heard only when asked
    assert not clip.dest.exists()                                 # the clip is gone once the export has it


def test_a_game_of_an_odd_size_gets_clips_of_an_even_size(made, monkeypatch):
    monkeypatch.setattr(made.module.export, "video_info", lambda path, need_picture=True: {
        "duration": 4480.0, "width": 853, "height": 481, "bitrate": 5000, "audio": True, "fps": 25.0})
    _with_scenes(made, outro={"on": True})
    made.export_edit(*made.args, "best")
    assert [(clip.kind, clip.size, clip.fps) for clip in made.clips] == [("outro", (852, 480), 25.0)]


def test_rendering_fills_the_first_tenth_of_the_progress(made):
    _with_scenes(made, intro={"on": True}, outro={"on": True, "length": 4})
    seen, notes = [], []
    made.export_edit(*made.args, "best", on_progress=lambda pct, *rest: seen.append(pct), on_note=notes.append)
    rendering, exporting = seen[:-2], seen[-2:]
    assert rendering == sorted(rendering) and 0 <= rendering[0] <= 1 and rendering[-1] == 10
    assert exporting == [55, 100]
    assert notes == ["Making the intro…", "Making the outro…", ""]
    assert [clip.kind for clip in made.clips] == ["intro", "outro"]


def test_the_export_is_told_how_much_of_the_game_is_left(made):
    _with_scenes(made, intro={"on": True})
    seen = []
    made.export_edit(*made.args, "best", on_progress=lambda *a: seen.append(a))
    assert seen[-2:] == [(55, 600.0, 600.0), (100, 1200.0, 0.0)]     # (percent, seconds done, seconds left)


def test_a_song_that_has_gone_is_left_out_and_the_export_finishes(made):
    _with_scenes(made, intro={"on": True, "music": {"track": "file", "file": "0123456789ab.m4a"}},
                 outro={"on": True})
    path = made.export_edit(*made.args, "best")
    assert Path(path).is_file()
    (joined,) = made.joined
    assert [cue.path.name for cue in joined.cues] == ["default-outro.m4a"]     # only the outro's music plays


def test_a_song_that_wont_read_is_left_out_and_the_export_finishes(made, monkeypatch):
    from trace_grabber import music
    def unreadable(path, cache):
        raise RuntimeError("That song's loudness couldn't be read.")
    monkeypatch.setattr(music, "loudness", unreadable)
    _with_scenes(made, intro={"on": True})
    made.export_edit(*made.args, "best")
    assert made.joined[0].intro is not None and made.joined[0].cues == [] and made.joined[0].duck == []


def test_a_background_video_that_has_gone_falls_back_to_the_stadium_lights(made):
    from trace_grabber import scenes
    _with_scenes(made, intro={"on": True, "background": {"kind": "video", "file": "0123456789ab.mp4", "sound": "full"}},
                 outro={"on": True, "background": {"kind": "photo", "file": "0123456789ab.jpg"}})
    made.export_edit(*made.args, "best")
    intro, outro = made.clips
    assert intro.look["background"]["kind"] == "stadium"
    assert intro.background.path == scenes.bundled("stadium-lights.mp4")
    assert made.joined[0].intro.sound is False                  # the stadium lights' own sound stays off, as by default
    assert outro.look["background"]["kind"] == "glow" and outro.background.path is None
    assert len(made.joined) == 1


def test_a_background_video_that_wont_read_falls_back_too(made, monkeypatch, tmp_path):
    from trace_grabber import scenes
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"not a video")
    kept = made.keep_media(str(clip), "video")
    real = made.module.export.video_info
    def info(path, need_picture=True):
        if Path(path).name == kept:
            raise RuntimeError("That video couldn't be read.")
        return real(path)
    monkeypatch.setattr(made.module.export, "video_info", info)
    _with_scenes(made, intro={"on": True, "background": {"kind": "video", "file": kept}})
    made.export_edit(*made.args, "best")
    assert made.clips[0].background.path == scenes.bundled("stadium-lights.mp4")


def test_a_background_video_with_its_sound_on_is_heard_in_the_export(made, tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"video")
    kept = made.keep_media(str(clip), "video")
    _with_scenes(made, outro={"on": True, "background": {"kind": "video", "file": kept, "sound": "low"}})
    made.export_edit(*made.args, "best")
    assert made.clips[0].background.path == made.data / "edit_media" / kept and made.clips[0].background.sound == 0.2
    assert made.joined[0].outro.sound is True


def test_without_sound_a_clip_from_the_game_behind_a_scene_is_silent_but_a_video_is_not(made, tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"video")
    kept = made.keep_media(str(clip), "video")
    _with_scenes(made, intro={"on": True, "background": {"kind": "game", "game_t": 100.0, "sound": "full"}},
                 outro={"on": True, "background": {"kind": "video", "file": kept, "sound": "low"}})
    made.export_edit(*made.args, "best", sound=False)
    intro, outro = made.clips
    assert intro.background.path is not None and intro.background.sound == 0
    assert made.joined[0].intro.sound is False
    assert outro.background.sound == 0.2 and made.joined[0].outro.sound is True    # not the game's sound
    made.export_edit(*made.args, "best")
    assert made.clips[2].background.sound == 1.0 and made.joined[1].intro.sound is True


def test_stop_during_the_intro_stops_the_export(made):
    _with_scenes(made, intro={"on": True}, outro={"on": True})
    with pytest.raises(RuntimeError, match="Stopped"):
        made.export_edit(*made.args, "best", cancelled=lambda: True)
    assert made.joined == [] and [clip.kind for clip in made.clips] == ["intro"]
    assert not (made.game_root / "Edited").exists() or not list((made.game_root / "Edited").iterdir())


def test_stop_once_the_clips_are_made_stops_before_the_export(made):
    _with_scenes(made, intro={"on": True}, outro={"on": True})
    stop = lambda: len(made.clips) == 2 and made.clips[1].dest.exists()
    with pytest.raises(RuntimeError, match="Stopped"):
        made.export_edit(*made.args, "best", cancelled=stop)
    assert made.joined == []
    assert not any(clip.dest.exists() for clip in made.clips)          # the clips made are cleared away


def test_the_outro_music_starts_under_the_games_last_seconds(made):
    from trace_grabber import scenes
    marks = [{"id": "a", "kind": "start", "t": 10}, {"id": "b", "kind": "end", "t": 610}]          # 600 s of game
    _with_scenes(made, marks, intro={"on": True}, outro={"on": True, "music": {"overlap": 4}})
    made.export_edit(*made.args, "best")
    (joined,) = made.joined
    intro, outro = joined.cues
    assert (intro.path, intro.at, intro.length) == (scenes.bundled("default-intro.m4a"), 0.0, 6.0)
    assert (outro.path, outro.at, outro.length, outro.fade_in) == (scenes.bundled("default-outro.m4a"), 602.0, 10.0, 4.0)
    assert joined.duck == [(602.0, 606.0)]
    assert made.songs == ["default-intro.m4a", "default-outro.m4a"]


def test_the_game_keeps_its_sound_under_music_set_to_leave_it(made):
    marks = [{"id": "a", "kind": "start", "t": 10}, {"id": "b", "kind": "end", "t": 610}]
    _with_scenes(made, marks, intro={"on": True, "music": {"overlap": 3, "game_sound": "keep"}},
                 outro={"on": True, "music": {"overlap": 4}})
    made.export_edit(*made.args, "best")
    assert made.joined[0].cues[0].length == 9.0 and made.joined[0].duck == [(602.0, 606.0)]


def test_the_outro_music_lines_up_with_the_game_as_cut_not_as_marked(made):
    marks = [{"id": "a", "kind": "start", "t": 10}, {"id": "b", "kind": "end", "t": 4600}]          # past the 4480 s video
    _with_scenes(made, marks, outro={"on": True, "music": {"overlap": 4}})
    made.export_edit(*made.args, "best")
    assert made.joined[0].cues[0].at == 4466.0 and made.joined[0].duck == [(4466.0, 4470.0)]


def test_bad_marks_are_reported_before_anything_is_rendered(made):
    _with_scenes(made, [{"id": "a", "kind": "start", "t": 10}], intro={"on": True})
    with pytest.raises(RuntimeError):
        made.export_edit(*made.args, "best")
    assert made.clips == [] and made.joined == []


def test_an_intros_preview_is_given_its_background_and_music(made, tmp_path):
    from trace_grabber import scenes
    project = _with_scenes(made)
    files = made.scene_files(*made.args, project, "intro")
    assert (files["video"], files["video_start"], files["video_speed"]) == (scenes.bundled("stadium-lights.mp4"), 3.0, 1.0)
    assert files["background"] is None and files["music"] == scenes.bundled("default-intro.m4a")
    photo = made.keep_media(_picture(tmp_path / "pic.png"), "picture")
    project["intro"]["background"].update(kind="photo", file=photo)
    project["intro"]["music"].update(track="none")
    files = made.scene_files(*made.args, project, "intro")
    assert files["background"] == made.data / "edit_media" / photo and files["video"] is None and files["music"] is None
    # The thumbnail's picture is the one its chosen design shows.
    project["thumbnail"]["design"] = "colours"
    project["thumbnail"]["colours"]["picture"]["file"] = photo
    project["outro"]["background"].update(kind="thumb")
    assert made.scene_files(*made.args, project, "outro")["background"] == made.data / "edit_media" / photo
    # A clip from the game plays from the game's own file at half speed.
    project["outro"]["background"].update(kind="game", game_t=100.0)
    files = made.scene_files(*made.args, project, "outro")
    assert files["video"] == made.game_root / "Full Game" / "2026-09-22_vs-rivals.mp4" and files["video_speed"] == 0.5
    assert files["video_start"] == 100.0 and files["music"] == scenes.bundled("default-outro.m4a")
    # The Split outro's halves slide in over the game carrying on, as it was, from its end mark.
    project["outro"]["layout"] = "split"
    files = made.scene_files(*made.args, project, "outro")
    assert files["video"] == made.game_root / "Full Game" / "2026-09-22_vs-rivals.mp4"
    assert (files["video_start"], files["video_speed"]) == (1300.0, 1.0) and files["music"] == scenes.bundled("default-outro.m4a")


def test_the_previews_music_is_the_exports_cue_from_the_start_of_the_preview(made):
    from trace_grabber import scenes
    _with_scenes(made, intro={"music": {"overlap": 5}}, outro={"music": {"overlap": 4}})
    intro = made.scene_music(*made.args, "intro")
    assert (intro.path, intro.at, intro.length, intro.fade_out) == (scenes.bundled("default-intro.m4a"), 0.0, 11.0, 5.0)
    outro = made.scene_music(*made.args, "outro")
    assert (outro.at, outro.length, outro.start) == (0.0, 10.0, pytest.approx(80.3))
    _with_scenes(made, outro={"music": {"track": "none"}})
    assert made.scene_music(*made.args, "outro") is None


# ---- the deferred minors: failures that should say what happened, and tidy up ----

def test_a_frame_that_ffmpeg_cannot_take_says_so_and_leaves_nothing(ed, monkeypatch):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    monkeypatch.setattr(ed.module.subprocess, "run",
                        lambda cmd, **kwargs: SimpleNamespace(returncode=1, stderr="Invalid data found"))
    with pytest.raises(RuntimeError, match="couldn't take a picture from the video"):
        ed.edit_frame(*ed.args, 100.0)
    assert not (ed.game_root / "Edit" / "frame.jpg").exists()
    assert not list((ed.game_root / "Edit").glob("*.part*"))


def test_a_frame_past_the_end_of_the_game_is_refused(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")                 # 4480 s long
    with pytest.raises(RuntimeError, match="That moment isn't in the video."):
        ed.edit_frame(*ed.args, 5000.0)


def test_the_games_length_is_read_once_for_many_frames(ed, monkeypatch):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    read = []
    monkeypatch.setattr(ed.module.export, "video_info", lambda path: read.append(path) or {"duration": 4480.0})

    def run(cmd, **kwargs):
        Path(cmd[-1]).write_bytes(b"jpeg")
        return SimpleNamespace(returncode=0, stderr="")
    monkeypatch.setattr(ed.module.subprocess, "run", run)
    ed.edit_frame(*ed.args, 100.0)
    ed.edit_frame(*ed.args, 200.0)
    assert len(read) == 1


def test_a_copy_cut_short_leaves_no_part_file(ed, tmp_path, monkeypatch):
    song = tmp_path / "song.mp3"
    song.write_bytes(b"ID3" + b"x" * 100)

    def broken(source, dest):
        Path(dest).write_bytes(b"ID3")
        raise OSError("disk full")
    monkeypatch.setattr(ed.module.shutil, "copyfile", broken)
    with pytest.raises(RuntimeError, match="can't read that file"):
        ed.keep_media(str(song), "music")
    assert list((ed.data / "edit_media").iterdir()) == []


def test_a_garbled_remembered_scenes_entry_gives_the_usual_looks(ed):
    _video(ed, "2026-09-22_vs-rivals.mp4")
    (ed.data / "edit_teams.json").write_text(json.dumps({"demo": {"name": "Tiger Sharks"}, "demo.scenes": "rubbish"}),
                                             encoding="utf-8")
    project = ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]
    assert project["thumbnail"]["design"] == "floodlights" and project["intro"]["on"] is False
    (ed.data / "edit_teams.json").write_text(json.dumps({"demo.scenes": {"thumbnail": [1, 2], "intro": None}}),
                                             encoding="utf-8")
    assert ed.edit_open(*ed.args, "Tiger Sharks", "Rivals")["project"]["outro"]["on"] is False


def test_intros_and_outros_switched_off_in_settings_are_left_out_of_the_export(made):
    _with_scenes(made, intro={"on": True}, outro={"on": True})
    made._cfg.intro_outro = False
    made.export_edit(*made.args, "best")
    assert made.clips == []
    (joined,) = made.joined
    assert joined.intro is None and joined.outro is None
