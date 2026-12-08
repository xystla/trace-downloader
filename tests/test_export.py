import sys
from pathlib import Path

import pytest

from trace_grabber import scorebug, export
from trace_grabber.export import Piece

INFO = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'game.mp4':
  Duration: 01:14:40.13, start: 0.000000, bitrate: 5183 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(progressive), 1920x1080 [SAR 1:1 DAR 16:9], 5050 kb/s, 30 fps, 30 tbr, 90k tbn (default)
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, mono, fltp, 125 kb/s (default)
At least one output file must be specified
"""


def _ffmpeg_says(monkeypatch, text):
    monkeypatch.setattr(export.subprocess, "run", lambda cmd, **kwargs: type("R", (), {"stderr": text, "returncode": 1})())


def test_a_videos_facts_are_read_from_ffmpeg(monkeypatch):
    _ffmpeg_says(monkeypatch, INFO)
    assert export.video_info("game.mp4") == {"duration": 4480.13, "width": 1920, "height": 1080, "bitrate": 5183,
                                             "audio": True, "fps": 30.0, "video_bitrate": 5050, "audio_bitrate": 125}
    _ffmpeg_says(monkeypatch, INFO.replace("  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, mono, fltp, 125 kb/s (default)\n", "")
                 .replace("1920x1080", "1280x720"))
    silent = export.video_info("game.mp4")
    assert (silent["audio"], silent["width"], silent["height"]) == (False, 1280, 720)
    _ffmpeg_says(monkeypatch, "game.mp4: No such file or directory")
    with pytest.raises(RuntimeError, match="couldn't be read"):
        export.video_info("game.mp4")


def test_each_stretch_of_play_is_a_piece_that_fades_only_at_a_break():
    made = export.pieces([(10, 610), (700, 1300), (1400, 1500)], [("game.mp4", 5000)])
    assert made == [Piece(Path("game.mp4"), 10, 600, False, True),
                    Piece(Path("game.mp4"), 700, 600, True, True),
                    Piece(Path("game.mp4"), 1400, 100, True, False)]


def test_a_stretch_that_crosses_the_join_of_two_half_files_is_split_without_a_fade():
    files = [("h1.mp4", 1500), ("h2.mp4", 1600)]
    made = export.pieces([(100, 1400), (1450, 1700), (1800, 3000)], files)
    assert made == [Piece(Path("h1.mp4"), 100, 1300, False, True),
                    Piece(Path("h1.mp4"), 1450, 50, True, False),              # runs up to the join…
                    Piece(Path("h2.mp4"), 0, 200, False, True),                # …and carries on in the next file
                    Piece(Path("h2.mp4"), 300, 1200, True, False)]


LAY = {"x": 60, "y": 48, "width": 418, "height": 46,
       "clock": {"slots": [19, 35, 46, 57, 73], "y": 23, "size": 27, "color": "#1c1226"}}
PIECES = [Piece(Path("/v/game.mp4"), 10, 600, False, True), Piece(Path("/v/game.mp4"), 700, 600, True, False)]
PLATES = [("plate0.png", 0, 290), ("plate1.png", 290, 1201)]


def test_the_graph_fades_joins_overlays_and_writes_the_clock():
    script = export.filter_script(PIECES, PLATES, LAY, "font.ttf", size=(1920, 1080), fps=30.0)
    lines = script.strip().split(";\n")
    assert lines[0] == "[0:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1,fade=t=out:st=599.500:d=0.5[v0]"
    assert lines[1] == "[0:a]afade=t=out:st=599.500:d=0.5[a0]"
    assert lines[2] == "[1:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1,fade=t=in:st=0:d=0.5[v1]"
    assert lines[3] == "[1:a]afade=t=in:st=0:d=0.5[a1]"
    assert lines[4] == "[v0][a0][v1][a1]concat=n=2:v=1:a=1[cv][ca]"
    assert lines[5] == "[cv][2:v]overlay=60:48:enable='between(t,0.000,290.000)'[o0]"
    assert lines[6] == "[o0][3:v]overlay=60:48:enable='between(t,290.000,1201.000)'[o1]"
    clock = lines[7]
    assert clock.startswith("[o1]drawtext=") and clock.endswith("[out]") and clock.count("drawtext=") == 5
    assert "fontfile=font.ttf" in clock and "fontsize=27" in clock and "fontcolor=0x1c1226" in clock
    assert r"text='%{eif\:floor(t/600)\:d}':x=79-text_w/2:y=71-text_h/2" in clock          # tens of minutes, first slot
    assert r"text='%{eif\:mod(floor(t/60)\,10)\:d}':x=95-text_w/2" in clock
    assert r"text='\:':x=106-text_w/2" in clock
    assert r"text='%{eif\:floor(mod(t\,60)/10)\:d}':x=117-text_w/2" in clock
    assert r"text='%{eif\:mod(floor(t)\,10)\:d}':x=133-text_w/2" in clock


def test_crests_are_drawn_into_the_export_and_make_the_bug_wider(monkeypatch, tmp_path):
    from PIL import Image
    ran = _fake_export(monkeypatch)
    crests = {"home": Image.new("RGBA", (64, 64), (255, 120, 0, 255)), "league": Image.new("RGBA", (64, 64), (0, 200, 180, 255))}
    export.export({**PROJECT, "bug": {"animate": False}}, ["/v/game.mp4"], tmp_path / "out.mp4", crests=crests)
    lay = scorebug.layout(1.0, PROJECT["home"], PROJECT["away"], {"animate": False}, crests)
    assert ran["plate_size"] == (lay["width"], lay["height"]) and lay["width"] > scorebug.layout(1.0, PROJECT["home"], PROJECT["away"])["width"] + 60
    assert f":x={60 + lay['clock']['slots'][0]}-text_w/2" in ran["graph"]             # the clock has moved along with the bug


def test_an_untouched_picture_is_left_alone():
    assert export.grade_filter(None) == "" == export.grade_filter({"exposure": 0, "contrast": 0, "saturation": 0})
    script = export.filter_script(PIECES, PLATES, LAY, "font.ttf", grade={"exposure": 0, "contrast": 0, "saturation": 0})
    assert "lutyuv" not in script and "[cv][2:v]overlay=" in script


def test_the_picture_is_graded_before_the_bug_goes_on():
    lines = export.filter_script(PIECES, PLATES, LAY, "font.ttf", grade={"exposure": 100, "contrast": 0, "saturation": 0}).strip().split(";\n")
    assert lines[5].startswith("[cv]lutyuv=") and lines[5].endswith("[gv]")
    assert lines[6].startswith("[gv][2:v]overlay=60:48")                  # so the bug keeps its own colours


def _lut(grade):
    """What the grade does to a luma value and a chroma value, worked out from the filter's own formulas."""
    text = export.grade_filter(grade)
    parts = dict(p.split("=", 1) for p in text[len("lutyuv="):].replace("'", "").split(":"))
    clip = lambda v, lo, hi: max(lo, min(hi, v))
    run = lambda formula, val: eval(formula, {"val": val, "clip": clip})
    return (lambda y: run(parts["y"], y)), (lambda c: run(parts["u"], c)), parts


def test_exposure_contrast_and_saturation_do_what_they_say():
    luma, chroma, parts = _lut({"exposure": 100, "contrast": 0, "saturation": 0})          # one stop brighter
    assert parts["u"] == parts["v"] and luma(16) == 16 and abs(luma(66) - 116) < 0.01 and luma(200) == 235
    assert abs(chroma(138) - 148) < 0.01 and chroma(128) == 128                           # colours brighten with it
    luma, chroma, _ = _lut({"exposure": -100, "contrast": 0, "saturation": 0})
    assert abs(luma(116) - 66) < 0.01
    luma, chroma, _ = _lut({"exposure": 0, "contrast": 100, "saturation": 0})              # half as much contrast again
    assert abs(luma(125.5) - 125.5) < 0.01 and abs(luma(165.5) - 185.5) < 0.01 and abs(luma(85.5) - 65.5) < 0.01
    luma, chroma, _ = _lut({"exposure": 0, "contrast": -100, "saturation": 0})
    assert abs(luma(16) - 70.75) < 0.01                                                    # blacks lift, as on the page
    luma, chroma, _ = _lut({"exposure": 0, "contrast": 0, "saturation": 100})              # twice the colour
    assert luma(100) == 100 and abs(chroma(148) - 168) < 0.01 and chroma(250) == 240
    luma, chroma, _ = _lut({"exposure": 0, "contrast": 0, "saturation": -100})             # none: black and white
    assert chroma(200) == 128 and chroma(40) == 128


def test_the_bug_slides_in_at_the_start_and_out_at_the_end():
    lay = {**LAY, "slide": [0.6, 0.5]}
    lines = export.filter_script(PIECES, PLATES, lay, "font.ttf", total=1200.0).strip().split(";\n")
    # It comes from off the left edge (60 + 418 away) as the game starts, and leaves that way in the last half second.
    move = "478*(pow(max(0,1-t/0.6),3)+pow(clip((t-1199.500)/0.5,0,1),3))"
    assert lines[5] == f"[cv][2:v]overlay=x='60-{move}':y=48:enable='between(t,0.000,290.000)'[o0]"
    assert lines[6] == f"[o0][3:v]overlay=x='60-{move}':y=48:enable='between(t,290.000,1201.000)'[o1]"
    assert lines[7].count(f"-text_w/2-{move}'") == 5 and f"x='79-text_w/2-{move}':y=71-text_h/2" in lines[7]
    # Not when the edit says no, when the length isn't known, or when there is hardly any game.
    for still in (export.filter_script(PIECES, PLATES, {**LAY, "slide": None}, "font.ttf", total=1200.0),
                  export.filter_script(PIECES, PLATES, lay, "font.ttf"),
                  export.filter_script(PIECES, PLATES, lay, "font.ttf", total=2.0)):
        assert "pow(" not in still and "overlay=60:48:enable=" in still and ":x=79-text_w/2:y=71" in still


def test_a_piece_with_nothing_to_fade_and_a_video_with_no_sound():
    script = export.filter_script([Piece(Path("/v/g.mp4"), 5, 60, False, False)], [("plate0.png", 0, 61)], LAY, "font.ttf",
                                  size=(1280, 720), fps=29.97, audio=False)
    lines = script.strip().split(";\n")
    assert lines[0] == "[0:v]fps=29.97,scale=1280:720,format=yuv420p,setsar=1[v0]" and lines[1] == "[v0]concat=n=1:v=1:a=0[cv]"
    assert "[0:a]" not in script and "[ca]" not in script


def test_the_command_for_the_best_quality():
    cmd = export.build_cmd(PIECES, ["plate0.png", "plate1.png"], Path("/out/game (edited).part.mp4"), "best")
    assert cmd[:3] == ["ffmpeg", "-y", "-hide_banner"]
    assert cmd[3:9] == ["-ss", "10.000", "-t", "600.000", "-i", str(Path("/v/game.mp4"))]
    assert cmd[9:15] == ["-ss", "700.000", "-t", "600.000", "-i", str(Path("/v/game.mp4"))]
    assert cmd[15:19] == ["-i", "plate0.png", "-i", "plate1.png"]
    assert cmd[19:25] == ["-filter_complex_script", "graph.txt", "-map", "[out]", "-map", "[ca]"]
    assert cmd[25:33] == ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p"]
    assert cmd[33:] == ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats",
                        str(Path("/out/game (edited).part.mp4"))]


def test_the_faster_quality_uses_the_macs_video_hardware_and_plain_speed_elsewhere(monkeypatch):
    monkeypatch.setattr(export.sys, "platform", "darwin")
    mac = export.build_cmd(PIECES, ["plate0.png"], Path("/o.mp4"), "faster", bitrate=5183)
    assert mac[mac.index("-c:v"):mac.index("-c:a")] == ["-c:v", "h264_videotoolbox", "-b:v", "6737k", "-pix_fmt", "yuv420p"]
    monkeypatch.setattr(export.sys, "platform", "win32")
    win = export.build_cmd(PIECES, ["plate0.png"], Path("/o.mp4"), "faster", bitrate=5183)
    assert win[win.index("-c:v"):win.index("-c:a")] == ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    silent = export.build_cmd(PIECES, ["plate0.png"], Path("/o.mp4"), "best", audio=False)
    assert "[ca]" not in silent and "-c:a" not in silent


def test_the_same_size_quality_aims_for_the_originals_own_rates():
    cmd = export.build_cmd(PIECES, ["plate0.png"], Path("/o.mp4"), "same", bitrate=5050, audio_bitrate=125)
    assert cmd[cmd.index("-c:v"):cmd.index("-c:a")] == ["-c:v", "libx264", "-preset", "medium", "-b:v", "5050k",
                                                        "-maxrate", "10100k", "-bufsize", "10100k", "-pix_fmt", "yuv420p"]
    assert cmd[cmd.index("-c:a"):cmd.index("-c:a") + 4] == ["-c:a", "aac", "-b:a", "125k"]
    best = export.build_cmd(PIECES, ["plate0.png"], Path("/o.mp4"), "best", audio_bitrate=125)
    assert best[best.index("-b:a") + 1] == "192k"


def test_the_same_size_rates_are_the_originals_over_both_halves():
    first = {"duration": 3000.0, "bitrate": 5200, "video_bitrate": 5000, "audio_bitrate": 125}
    second = {"duration": 1000.0, "bitrate": 3200, "video_bitrate": 3000, "audio_bitrate": 125}
    assert export.same_rates([first, second]) == (4500, 125)
    unstated = {"duration": 100.0, "bitrate": 5183, "video_bitrate": None, "audio_bitrate": None}
    assert export.same_rates([unstated]) == (5183, None)
    assert export.same_rates([{**unstated, "bitrate": None}]) == (None, None)


def test_a_same_size_export_asks_for_the_originals_rates(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    monkeypatch.setattr(export, "video_info", lambda path: {"duration": 5000.0, "width": 1920, "height": 1080, "bitrate": 5183,
                                                           "audio": True, "fps": 30.0, "video_bitrate": 5051, "audio_bitrate": 125})
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4", "same")
    assert ran["cmd"][ran["cmd"].index("-b:v") + 1] == "5051k" and ran["cmd"][ran["cmd"].index("-b:a") + 1] == "125k"


class _Ffmpeg:
    def __init__(self, lines, code):
        self.stdout, self.returncode, self._code = iter(lines), None, code
    def poll(self):
        return self.returncode
    def wait(self):
        self.returncode = self._code
        return self._code


def test_progress_follows_the_exported_time(monkeypatch, tmp_path):
    lines = ["out_time=00:00:30.000000\n", "progress=continue\n", "out_time=00:01:00.000000\n", "progress=end\n"]
    started = []
    def popen(cmd, **kwargs):
        started.append((cmd, kwargs["cwd"]))
        return _Ffmpeg(lines, 0)
    monkeypatch.setattr(export.subprocess, "Popen", popen)
    seen, procs = [], []
    export.run(["ffmpeg", "x"], 120, tmp_path, progress_cb=lambda pct, done: seen.append((pct, done)), on_proc=procs.append)
    assert seen == [(25, 30.0), (50, 60.0)] and len(procs) == 1 and started[0][1] == str(tmp_path)


def test_an_export_that_fails_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(export.subprocess, "Popen", lambda cmd, **kwargs: _Ffmpeg([], 1))
    with pytest.raises(RuntimeError, match="The export didn't finish"):
        export.run(["ffmpeg", "x"], 120, tmp_path)


PROJECT = {"home": {"name": "T", "code": "TIG", "color": "#16a05a"}, "away": {"name": "B", "code": "BLU", "color": "#1e5ac8"},
           "marks": [{"id": "a", "kind": "start", "t": 10}, {"id": "b", "kind": "break", "t": 610},
                     {"id": "c", "kind": "resume", "t": 700}, {"id": "d", "kind": "goal_home", "t": 300},
                     {"id": "e", "kind": "end", "t": 1300}]}


def _fake_export(monkeypatch, outcome="ok", height=1080):
    """video_info and run replaced; `ran` records what run was given and what was in its folder."""
    ran = {}
    monkeypatch.setattr(export, "video_info", lambda path: {"duration": 5000.0, "width": height * 16 // 9, "height": height,
                                                           "bitrate": 5183, "audio": True, "fps": 30.0})
    def run(cmd, total, cwd, progress_cb=None, on_proc=None):
        ran.update(cmd=cmd, total=total, files=sorted(p.name for p in Path(cwd).iterdir()),
                   graph=(Path(cwd) / "graph.txt").read_text(), plate_size=None)
        from PIL import Image
        ran["plate_size"] = Image.open(Path(cwd) / "plate0.png").size
        if outcome == "fail":
            Path(cmd[-1]).write_bytes(b"half a vid")
            raise RuntimeError("The export didn't finish.")
        Path(cmd[-1]).write_bytes(b"the edited game")
    monkeypatch.setattr(export, "run", run)
    return ran


def test_an_export_cuts_the_breaks_and_changes_the_plate_at_each_goal(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    dest = tmp_path / "Edited" / "game (edited).mp4"
    export.export(PROJECT, ["/v/game.mp4"], dest, "best")
    assert dest.read_bytes() == b"the edited game" and [p.name for p in dest.parent.iterdir()] == ["game (edited).mp4"]
    assert ran["total"] == 1200 and ran["files"] == ["font.ttf", "graph.txt", "plate0.png", "plate1.png"]
    assert "between(t,0.000,290.000)" in ran["graph"] and "between(t,290.000,1201.000)" in ran["graph"]
    assert ran["cmd"][-1].endswith("game (edited).part.mp4") and Path(ran["cmd"][-1]).is_absolute()
    assert ran["plate_size"] == scorebug.size(PROJECT["home"], PROJECT["away"])


def test_the_bug_is_scaled_for_a_smaller_picture(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch, height=720)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4")
    assert ran["plate_size"] == scorebug.size(PROJECT["home"], PROJECT["away"], 720 / 1080) and ran["plate_size"][1] == 44
    assert "overlay=x='40-" in ran["graph"] and ":y=32:enable=" in ran["graph"] and "fontsize=28" in ran["graph"]


def test_the_export_uses_the_edit_own_size_and_typeface(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    styled = {**PROJECT, "bug": {"size": 1.5, "font": "anton"}}
    def run(cmd, total, cwd, progress_cb=None, on_proc=None, keep=export.run):
        ran["font"] = (Path(cwd) / "font.ttf").read_bytes()
        keep(cmd, total, cwd, progress_cb, on_proc)
    monkeypatch.setattr(export, "run", run)
    export.export(styled, ["/v/game.mp4"], tmp_path / "out.mp4")
    lay = scorebug.layout(1.0, PROJECT["home"], PROJECT["away"], styled["bug"])
    assert ran["font"] == scorebug.font_path("anton").read_bytes()
    assert ran["plate_size"] == (lay["width"], lay["height"]) and lay["height"] == 86
    assert f"fontsize={lay['clock']['size']}" in ran["graph"] and f"x='{60 + lay['clock']['slots'][0]}-text_w/2-" in ran["graph"]
    assert "(t-1199.500)/0.5" in ran["graph"]                             # the bug leaves as the 1200 seconds of play end
    export.export({**styled, "bug": {**styled["bug"], "animate": False}}, ["/v/game.mp4"], tmp_path / "still.mp4")
    assert "pow(" not in ran["graph"] and "lutyuv" not in ran["graph"]
    export.export({**styled, "grade": {"exposure": 20, "contrast": 10, "saturation": 30}}, ["/v/game.mp4"], tmp_path / "graded.mp4")
    assert "[cv]lutyuv=" in ran["graph"]


def test_a_failed_export_leaves_no_file_and_keeps_the_earlier_one(monkeypatch, tmp_path):
    _fake_export(monkeypatch, outcome="fail")
    dest = tmp_path / "game (edited).mp4"
    dest.write_bytes(b"last week's export")
    with pytest.raises(RuntimeError):
        export.export(PROJECT, ["/v/game.mp4"], dest)
    assert dest.read_bytes() == b"last week's export" and [p.name for p in tmp_path.iterdir()] == ["game (edited).mp4"]


def test_marks_that_do_not_make_sense_are_never_exported(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    broken = {**PROJECT, "marks": [m for m in PROJECT["marks"] if m["kind"] != "end"]}
    with pytest.raises(RuntimeError, match="Mark where the game ends."):
        export.export(broken, ["/v/game.mp4"], tmp_path / "out.mp4")
    assert ran == {} and list(tmp_path.iterdir()) == []


def test_the_faster_quality_never_starves_the_picture(monkeypatch, tmp_path):
    # A source with a very low bitrate (little detail) still gets enough for the
    # score bug's lettering to stay sharp.
    monkeypatch.setattr(export.sys, "platform", "darwin")
    ran = _fake_export(monkeypatch)
    monkeypatch.setattr(export, "video_info", lambda path: {"duration": 5000.0, "width": 1920, "height": 1080,
                                                           "bitrate": 232, "audio": True, "fps": 30.0})
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4", "faster")
    asked = int(ran["cmd"][ran["cmd"].index("-b:v") + 1].rstrip("k"))
    assert 4000 <= asked <= 5000                        # about 0.07 bits a pixel a frame at 1080 lines
    monkeypatch.setattr(export, "video_info", lambda path: {"duration": 5000.0, "width": 1920, "height": 1080,
                                                           "bitrate": 5183, "audio": True, "fps": 30.0})
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out2.mp4", "faster")
    assert ran["cmd"][ran["cmd"].index("-b:v") + 1] == "6737k"      # a normal source: 1.3 times its own


class _Running:
    """An ffmpeg that is still going: it only ends when it is told to."""
    def __init__(self, lines=()):
        self.stdout, self.returncode, self.ended = iter(lines), None, []
    def poll(self):
        return self.returncode
    def terminate(self):
        self.ended.append("terminated")
        self.returncode = -15
    def wait(self, timeout=None):
        return self.returncode if self.returncode is not None else 0


def test_ffmpeg_is_never_left_running_when_following_it_fails(monkeypatch, tmp_path):
    # The window may be gone by the time progress is reported: the export must not carry on unseen.
    proc = _Running(["out_time=00:00:30.000000\n"])
    monkeypatch.setattr(export.subprocess, "Popen", lambda cmd, **kwargs: proc)
    def gone(percent, done):
        raise RuntimeError("the window was closed")
    with pytest.raises(RuntimeError, match="window was closed"):
        export.run(["ffmpeg", "x"], 120, tmp_path, progress_cb=gone)
    assert proc.ended == ["terminated"]


def test_what_ffmpeg_said_is_kept_in_the_log_when_an_export_fails(monkeypatch, tmp_path, caplog):
    def popen(cmd, **kwargs):
        kwargs["stderr"].write("frame=  10\n[concat] Input link parameters do not match\nConversion failed!\n")
        return _Ffmpeg([], 1)
    monkeypatch.setattr(export.subprocess, "Popen", popen)
    with caplog.at_level("INFO"), pytest.raises(RuntimeError, match="The export didn't finish"):
        export.run(["ffmpeg", "x"], 120, tmp_path)
    assert "Input link parameters do not match" in caplog.text and "Conversion failed!" in caplog.text


def test_an_export_that_cannot_replace_an_open_file_says_so(monkeypatch, tmp_path):
    # On Windows a video that is open in a player can't be replaced.
    _fake_export(monkeypatch)
    from contextlib import contextmanager
    @contextmanager
    def in_use(dest):
        yield Path(tmp_path / "x.part.mp4")
        raise PermissionError(13, "Access is denied")
    monkeypatch.setattr(export, "complete_or_nothing", in_use)
    with pytest.raises(RuntimeError, match="open in a player"):
        export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4")


def test_an_export_can_leave_the_sound_out(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "loud.mp4", "best")
    assert "[ca]" in ran["cmd"] and "[ca]" in ran["graph"]
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "quiet.mp4", "best", sound=False)
    assert "[ca]" not in ran["cmd"] and "-c:a" not in ran["cmd"] and "[ca]" not in ran["graph"]


# --- The intro, the game and the outro joined, and music mixed in ---------------------------------

# What filter_script, build_cmd and export made before intros and outros existed (captured from the
# code at 01cab48). Without an intro, an outro or music, the export must stay exactly this.
GOLDEN_CLOCK_30 = (r"drawtext=fontfile=font.ttf:text='%{eif\:floor(t/600)\:d}':x=79-text_w/2:y=71-text_h/2:fontsize=27:fontcolor=0x1c1226,"
                   r"drawtext=fontfile=font.ttf:text='%{eif\:mod(floor(t/60)\,10)\:d}':x=95-text_w/2:y=71-text_h/2:fontsize=27:fontcolor=0x1c1226,"
                   r"drawtext=fontfile=font.ttf:text='\:':x=106-text_w/2:y=71-text_h/2:fontsize=27:fontcolor=0x1c1226,"
                   r"drawtext=fontfile=font.ttf:text='%{eif\:floor(mod(t\,60)/10)\:d}':x=117-text_w/2:y=71-text_h/2:fontsize=27:fontcolor=0x1c1226,"
                   r"drawtext=fontfile=font.ttf:text='%{eif\:mod(floor(t)\,10)\:d}':x=133-text_w/2:y=71-text_h/2:fontsize=27:fontcolor=0x1c1226")
GOLDEN_SOUND = ("[0:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1,fade=t=out:st=599.500:d=0.5[v0];\n"
                "[0:a]afade=t=out:st=599.500:d=0.5[a0];\n"
                "[1:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1,fade=t=in:st=0:d=0.5[v1];\n"
                "[1:a]afade=t=in:st=0:d=0.5[a1];\n"
                "[v0][a0][v1][a1]concat=n=2:v=1:a=1[cv][ca];\n"
                "[cv][2:v]overlay=60:48:enable='between(t,0.000,290.000)'[o0];\n"
                "[o0][3:v]overlay=60:48:enable='between(t,290.000,1201.000)'[o1];\n"
                "[o1]" + GOLDEN_CLOCK_30 + "[out]\n")
GOLDEN_SILENT = ("[0:v]fps=29.97,scale=1280:720,format=yuv420p,setsar=1[v0];\n"
                 "[v0]concat=n=1:v=1:a=0[cv];\n"
                 "[cv][1:v]overlay=60:48:enable='between(t,0.000,61.000)'[o0];\n"
                 "[o0]" + GOLDEN_CLOCK_30 + "[out]\n")
_MOVE = "478*(pow(max(0,1-t/0.6),3)+pow(clip((t-1199.500)/0.5,0,1),3))"
GOLDEN_SLID = ("[0:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1,fade=t=out:st=599.500:d=0.5[v0];\n"
               "[0:a]afade=t=out:st=599.500:d=0.5[a0];\n"
               "[1:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1,fade=t=in:st=0:d=0.5[v1];\n"
               "[1:a]afade=t=in:st=0:d=0.5[a1];\n"
               "[v0][a0][v1][a1]concat=n=2:v=1:a=1[cv][ca];\n"
               "[cv]lutyuv=y='clip((val-16)*1.20613+10.525,16,235)':u='clip((val-128)*1.56797+128,16,240)':v='clip((val-128)*1.56797+128,16,240)'[gv];\n"
               "[gv][2:v]overlay=x='60-478*(pow(max(0,1-t/0.6),3)+pow(clip((t-1199.500)/0.5,0,1),3))':y=48:enable='between(t,0.000,290.000)'[o0];\n"
               "[o0][3:v]overlay=x='60-478*(pow(max(0,1-t/0.6),3)+pow(clip((t-1199.500)/0.5,0,1),3))':y=48:enable='between(t,290.000,1201.000)'[o1];\n"
               r"[o1]drawtext=fontfile=font.ttf:text='%{eif\:floor(t/600)\:d}':x='79-text_w/2-" + _MOVE + "':y=71-text_h/2:fontsize=27:fontcolor=0x1c1226,"
               r"drawtext=fontfile=font.ttf:text='%{eif\:mod(floor(t/60)\,10)\:d}':x='95-text_w/2-" + _MOVE + "':y=71-text_h/2:fontsize=27:fontcolor=0x1c1226,"
               r"drawtext=fontfile=font.ttf:text='\:':x='106-text_w/2-" + _MOVE + "':y=71-text_h/2:fontsize=27:fontcolor=0x1c1226,"
               r"drawtext=fontfile=font.ttf:text='%{eif\:floor(mod(t\,60)/10)\:d}':x='117-text_w/2-" + _MOVE + "':y=71-text_h/2:fontsize=27:fontcolor=0x1c1226,"
               r"drawtext=fontfile=font.ttf:text='%{eif\:mod(floor(t)\,10)\:d}':x='133-text_w/2-" + _MOVE + "':y=71-text_h/2:fontsize=27:fontcolor=0x1c1226[out]" "\n")
_GAME = str(Path("/v/game.mp4"))
GOLDEN_CMD_BEST = ["ffmpeg", "-y", "-hide_banner", "-ss", "10.000", "-t", "600.000", "-i", _GAME, "-ss", "700.000", "-t", "600.000",
                   "-i", _GAME, "-i", "plate0.png", "-i", "plate1.png", "-filter_complex_script", "graph.txt", "-map", "[out]",
                   "-map", "[ca]", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac",
                   "-b:a", "192k", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(Path("/out/game (edited).part.mp4"))]
GOLDEN_CMD_SILENT = ["ffmpeg", "-y", "-hide_banner", "-ss", "10.000", "-t", "600.000", "-i", _GAME, "-ss", "700.000", "-t", "600.000",
                     "-i", _GAME, "-i", "plate0.png", "-filter_complex_script", "graph.txt", "-map", "[out]", "-c:v", "libx264",
                     "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-progress", "pipe:1",
                     "-nostats", str(Path("/o.mp4"))]
GOLDEN_CMD_SAME = ["ffmpeg", "-y", "-hide_banner", "-ss", "10.000", "-t", "600.000", "-i", _GAME, "-ss", "700.000", "-t", "600.000",
                   "-i", _GAME, "-i", "plate0.png", "-filter_complex_script", "graph.txt", "-map", "[out]", "-map", "[ca]",
                   "-c:v", "libx264", "-preset", "medium", "-b:v", "5050k", "-maxrate", "10100k", "-bufsize", "10100k",
                   "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "125k", "-movflags", "+faststart", "-progress", "pipe:1",
                   "-nostats", str(Path("/o.mp4"))]
_MOVE_BUG = "631*(pow(max(0,1-t/0.6),3)+pow(clip((t-1199.500)/0.5,0,1),3))"
GOLDEN_EXPORT_GRAPH = ("[0:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1,fade=t=out:st=599.500:d=0.5[v0];\n"
                       "[0:a]afade=t=out:st=599.500:d=0.5[a0];\n"
                       "[1:v]fps=30,scale=1920:1080,format=yuv420p,setsar=1,fade=t=in:st=0:d=0.5[v1];\n"
                       "[1:a]afade=t=in:st=0:d=0.5[a1];\n"
                       "[v0][a0][v1][a1]concat=n=2:v=1:a=1[cv][ca];\n"
                       "[cv][2:v]overlay=x='60-" + _MOVE_BUG + "':y=48:enable='between(t,0.000,290.000)'[o0];\n"
                       "[o0][3:v]overlay=x='60-" + _MOVE_BUG + "':y=48:enable='between(t,290.000,1201.000)'[o1];\n"
                       r"[o1]drawtext=fontfile=font.ttf:text='%{eif\:floor(t/600)\:d}':x='540-text_w/2-" + _MOVE_BUG + "':y=81-text_h/2:fontsize=42:fontcolor=0x1c1226,"
                       r"drawtext=fontfile=font.ttf:text='%{eif\:mod(floor(t/60)\,10)\:d}':x='558-text_w/2-" + _MOVE_BUG + "':y=81-text_h/2:fontsize=42:fontcolor=0x1c1226,"
                       r"drawtext=fontfile=font.ttf:text='\:':x='572-text_w/2-" + _MOVE_BUG + "':y=81-text_h/2:fontsize=42:fontcolor=0x1c1226,"
                       r"drawtext=fontfile=font.ttf:text='%{eif\:floor(mod(t\,60)/10)\:d}':x='585-text_w/2-" + _MOVE_BUG + "':y=81-text_h/2:fontsize=42:fontcolor=0x1c1226,"
                       r"drawtext=fontfile=font.ttf:text='%{eif\:mod(floor(t)\,10)\:d}':x='604-text_w/2-" + _MOVE_BUG + "':y=81-text_h/2:fontsize=42:fontcolor=0x1c1226[out]" "\n")
GOLDEN_EXPORT_CMD = ["-y", "-hide_banner", "-ss", "10.000", "-t", "600.000", "-i", _GAME, "-ss", "700.000", "-t", "600.000",
                     "-i", _GAME, "-i", "plate0.png", "-i", "plate1.png", "-filter_complex_script", "graph.txt", "-map", "[out]",
                     "-map", "[ca]", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac",
                     "-b:a", "192k", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats"]
NONE_ADDED = {"intro": None, "outro": None, "cues": (), "duck": ()}
SILENT_PIECE = [Piece(Path("/v/g.mp4"), 5, 60, False, False)]


def test_without_an_intro_or_outro_the_export_is_exactly_as_before(monkeypatch, tmp_path):
    slid = ({**LAY, "slide": [0.6, 0.5]},)
    graded = {"total": 1200.0, "grade": {"exposure": 20, "contrast": 10, "saturation": 30}}
    for added in ({}, NONE_ADDED, {**NONE_ADDED, "game_len": 1200.0}):
        assert export.filter_script(PIECES, PLATES, LAY, "font.ttf", size=(1920, 1080), fps=30.0, **added) == GOLDEN_SOUND
        assert export.filter_script(SILENT_PIECE, [("plate0.png", 0, 61)], LAY, "font.ttf", size=(1280, 720), fps=29.97,
                                    audio=False, **added) == GOLDEN_SILENT
        assert export.filter_script(PIECES, PLATES, *slid, "font.ttf", **graded, **added) == GOLDEN_SLID
    for added in ({}, {"extra_inputs": ()}, {"extra_inputs": []}):
        assert export.build_cmd(PIECES, ["plate0.png", "plate1.png"], Path("/out/game (edited).part.mp4"), "best",
                                **added) == GOLDEN_CMD_BEST
        assert export.build_cmd(PIECES, ["plate0.png"], Path("/o.mp4"), "best", audio=False, **added) == GOLDEN_CMD_SILENT
        assert export.build_cmd(PIECES, ["plate0.png"], Path("/o.mp4"), "same", bitrate=5050, audio_bitrate=125,
                                **added) == GOLDEN_CMD_SAME
    ran = _fake_export(monkeypatch)
    for n, added in enumerate(({}, NONE_ADDED)):
        export.export(PROJECT, ["/v/game.mp4"], tmp_path / f"out{n}.mp4", "best", **added)
        assert ran["graph"] == GOLDEN_EXPORT_GRAPH and ran["cmd"][1:-1] == GOLDEN_EXPORT_CMD and ran["total"] == 1200


def _intro():
    return export.Bookend(Path("/c/intro.mp4"), 6.0)


def _outro():
    return export.Bookend(Path("/c/outro.mp4"), 8.0)


def _song_cue(at=0.0, length=10.0, start=12.0):
    from trace_grabber.music import Cue
    return Cue(Path("/m/song.m4a"), start=start, at=at, length=length, gain_db=-4.5, fade_in=1.0, fade_out=4.0)


def test_the_intro_and_outro_are_joined_around_the_game_with_the_bug_only_on_the_game():
    script = export.filter_script(PIECES, PLATES, LAY, "font.ttf", size=(1280, 720), fps=29.97, intro=_intro(), outro=_outro())
    lines = script.strip().split(";\n")
    clock = next(i for i, line in enumerate(lines) if "drawtext=" in line)
    assert lines[clock].startswith("[o1]drawtext=") and lines[clock].endswith("[game]")       # the bug and clock are on the game alone
    same = "fps=29.97,scale=1280:720,format=yuv420p,setsar=1"
    normal = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    assert f"[4:v]{same}[intro]" in lines and f"[5:v]{same}[outro]" in lines            # pieces 0-1, plates 2-3, then the clips
    assert f"[4:a]{normal}[introa]" in lines and f"[5:a]{normal}[outroa]" in lines
    assert f"[ca]{normal}[gamea]" in lines
    join = next(line for line in lines if "concat=n=3" in line)
    assert join == "[intro][introa][game][gamea][outro][outroa]concat=n=3:v=1:a=1[out][base]"
    assert lines.index(join) > clock and lines[-1] == "[base]anull[mix]" and "[out]" not in lines[clock]
    only_intro = export.filter_script(PIECES, PLATES, LAY, "font.ttf", intro=_intro()).strip().split(";\n")
    assert "[intro][introa][game][gamea]concat=n=2:v=1:a=1[out][base]" in only_intro


def test_clips_and_music_are_read_after_the_plates_and_counted_in_the_progress(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4", intro=_intro(), outro=_outro(), cues=(_song_cue(),))
    cmd = ran["cmd"]
    plates_end = cmd.index("plate1.png") + 1
    assert cmd[plates_end:plates_end + 10] == ["-t", "6.000", "-i", str(Path("/c/intro.mp4")), "-t", "8.000", "-i",
                                               str(Path("/c/outro.mp4")), "-i", str(Path("/m/song.m4a"))]
    assert cmd[plates_end + 10:plates_end + 16] == ["-filter_complex_script", "graph.txt", "-map", "[out]", "-map", "[mix]"]
    assert "-c:a" in cmd and "[ca]" not in cmd
    assert ran["total"] == 6 + 1200 + 8                                       # the progress covers all three
    assert "[6:a]aresample=48000" in ran["graph"] and "atrim=0:1200.000" not in ran["graph"]


def test_music_is_trimmed_levelled_faded_and_placed_on_the_timeline():
    script = export.filter_script(PIECES, PLATES, LAY, "font.ttf", intro=_intro(), cues=(_song_cue(at=2.5),))
    lines = script.strip().split(";\n")
    assert ("[5:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=start=12.000:duration=10.000,"
            "asetpts=PTS-STARTPTS,volume=-4.50dB,afade=t=in:st=0:d=1.000,afade=t=out:st=6.000:d=4.000,"
            "adelay=2500:all=1[m0]") in lines
    assert lines[-1] == "[base][m0]amix=inputs=2:normalize=0:duration=first[mix]"
    from trace_grabber.music import Cue
    flat = Cue(Path("/m/s.m4a"), 0.0, 0.0, 5.0, 0.0, 0.0, 0.0)
    flat_line = next(l for l in export.filter_script(PIECES, PLATES, LAY, "font.ttf", cues=(flat,)).split(";\n") if "[m0]" in l)
    assert "afade" not in flat_line and "adelay=0:all=1" in flat_line


def test_music_still_plays_when_the_games_sound_is_left_out(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4", sound=False, intro=_intro(), cues=(_song_cue(),))
    assert ran["cmd"][ran["cmd"].index("[out]") + 1:ran["cmd"].index("[out]") + 3] == ["-map", "[mix]"] and "-c:a" in ran["cmd"]
    assert "anullsrc" in ran["graph"] and "[ca]" not in ran["graph"] and "[0:a]" not in ran["graph"]
    assert "anullsrc,atrim=0:1200.000,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[gamea]" in ran["graph"]
    # A game recorded without sound is the same, and so is music with no intro or outro at all.
    monkeypatch.setattr(export, "video_info", lambda path: {"duration": 5000.0, "width": 1920, "height": 1080,
                                                           "bitrate": 5183, "audio": False, "fps": 30.0})
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out2.mp4", cues=(_song_cue(),))
    assert "[mix]" in ran["cmd"] and "anullsrc" in ran["graph"] and "[game][gamea]concat=n=1:v=1:a=1[out][base]" in ran["graph"]


def test_no_music_and_no_game_sound_means_no_sound_track(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    monkeypatch.setattr(export, "video_info", lambda path: {"duration": 5000.0, "width": 1920, "height": 1080,
                                                           "bitrate": 5183, "audio": False, "fps": 30.0})
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4", intro=_intro(), outro=_outro())
    assert "[intro][game][outro]concat=n=3:v=1:a=0[out]" in ran["graph"]
    assert ":a]" not in ran["graph"] and "anullsrc" not in ran["graph"] and "amix" not in ran["graph"]
    assert ran["cmd"].count("-map") == 1 and "-c:a" not in ran["cmd"]
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out2.mp4", intro=_intro(), outro=_outro(), sound=True)
    assert "-c:a" not in ran["cmd"]


def _duck_at(expr, t):
    """What the duck's volume expression comes to at time t, worked out the way ffmpeg would."""
    return eval(expr.replace("if(", "iff("), {"iff": lambda c, a, b: a if c else b, "between": lambda x, lo, hi: lo <= x <= hi,
                                             "clip": lambda v, lo, hi: max(lo, min(hi, v)), "min": min, "t": t})


def test_the_game_dips_under_the_music_where_they_overlap():
    expr = export.duck_expr([(6, 10)], 0)
    assert "between(t,6" in expr and "0.25" in expr
    assert _duck_at(expr, 8) == 0.25 and _duck_at(expr, 6) == 0.25 and _duck_at(expr, 10) == 0.25
    assert abs(_duck_at(expr, 5.75) - 0.625) < 1e-9 and abs(_duck_at(expr, 10.25) - 0.625) < 1e-9    # half a second's ramp
    assert _duck_at(expr, 5.4) == 1 and _duck_at(expr, 10.6) == 1 and _duck_at(expr, 0) == 1
    # Windows are on the export's timeline; the game's sound counts from the end of the intro.
    both = export.duck_expr([(6, 10), (1200, 1206)], 6)
    assert _duck_at(both, 0) == 0.25 and _duck_at(both, 4) == 0.25 and abs(_duck_at(both, 4.25) - 0.625) < 1e-9 and _duck_at(both, 4.5) == 1
    assert _duck_at(both, 600) == 1 and _duck_at(both, 1195) == 0.25 and abs(_duck_at(both, 1193.75) - 0.625) < 1e-9
    script = export.filter_script(PIECES, PLATES, LAY, "font.ttf", intro=_intro(), cues=(_song_cue(),), duck=[(6, 10)])
    assert f"[ca]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume='{export.duck_expr([(6, 10)], 6)}'" \
           f":eval=frame[gamea]" in script
    # Silence needs no dip, and without windows the game's sound is left as it is.
    assert "volume='" not in export.filter_script(PIECES, PLATES, LAY, "font.ttf", audio=False, intro=_intro(),
                                                  cues=(_song_cue(),), duck=[(6, 10)])
    assert "volume='" not in export.filter_script(PIECES, PLATES, LAY, "font.ttf", intro=_intro(), cues=(_song_cue(),))


# Real ffmpeg: a short game, intro and outro clips shaped as render_clip makes them, and a song.

@pytest.fixture
def exporting_ffmpeg(real_ffmpeg):
    """The real ffmpeg (as found, and as shipped), when it can export a game: the
    clock is drawn with drawtext, which some builds leave out."""
    import subprocess
    filters = subprocess.run([real_ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    if " drawtext " not in filters:
        pytest.skip("this ffmpeg has no drawtext, so it can't export a game at all")
    return real_ffmpeg


def _make(ffmpeg, path, seconds, picture=None, sound=None):
    """A short file from ffmpeg's own test sources, in H.264 and AAC as the app's files are."""
    import subprocess
    cmd = [ffmpeg, "-v", "error", "-y"]
    if picture:
        cmd += ["-f", "lavfi", "-i", picture]
    if sound:
        cmd += ["-f", "lavfi", "-i", sound]
    cmd += ["-t", f"{seconds}"]
    if picture:
        cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if sound:
        cmd += ["-c:a", "aac", "-ar", "48000"]
    subprocess.run(cmd + [str(path)], check=True)
    return path


def _clip(ffmpeg, path, seconds, size="640x360", rate="30", colour="navy"):
    """A clip shaped as render_clip makes one: H.264 yuv420p with an AAC 48 kHz stereo sound track."""
    return _make(ffmpeg, path, seconds, f"color=c={colour}:s={size}:r={rate}", "anullsrc=r=48000:cl=stereo")


def _real_game(ffmpeg, folder, rate="30", sound=True):
    return _make(ffmpeg, folder / "game.mp4", 3, f"testsrc=s=640x360:r={rate}",
                 "sine=frequency=440:sample_rate=44100" if sound else None)


REAL_GAME = {"home": {"name": "T", "code": "TIG", "color": "#16a05a"}, "away": {"name": "B", "code": "BLU", "color": "#1e5ac8"},
             "marks": [{"id": "a", "kind": "start", "t": 0}, {"id": "e", "kind": "end", "t": 3}]}


def _facts(ffmpeg, path) -> dict:
    """The exported file's length, picture, frame count and how loud its sound gets (None with no sound)."""
    import re, subprocess
    def said(*args):
        return subprocess.run([ffmpeg, "-hide_banner", "-i", str(path), *args, "-f", "null", "-"],
                              capture_output=True, text=True).stderr
    info = export.video_info(path)
    loud = re.search(r"max_volume: (-?[\d.]+) dB", said("-map", "0:a", "-af", "volumedetect")) if info["audio"] else None
    return {**info, "frames": int(re.findall(r"frame=\s*(\d+)", said("-map", "0:v"))[-1]),
            "loudest": float(loud.group(1)) if loud else None}


def _song(ffmpeg, folder):
    return _make(ffmpeg, folder / "song.m4a", 2, None, "sine=frequency=880:sample_rate=44100")


def test_an_end_to_end_export_with_an_intro_and_outro_is_as_long_as_all_three(exporting_ffmpeg, tmp_path):
    from trace_grabber.music import Cue
    game = _real_game(exporting_ffmpeg, tmp_path)
    intro, outro = _clip(exporting_ffmpeg, tmp_path / "intro.mp4", 1), _clip(exporting_ffmpeg, tmp_path / "outro.mp4", 1, colour="maroon")
    song = Cue(_song(exporting_ffmpeg, tmp_path), 0.0, 0.0, 2.0, -3.0, 0.5, 1.0)
    dest = tmp_path / "out" / "game (edited).mp4"
    seen = []
    export.export(REAL_GAME, [game], dest, intro=export.Bookend(intro, 1.0), outro=export.Bookend(outro, 1.0),
                  cues=(song,), duck=[(1.0, 2.0)], progress_cb=lambda pct, done: seen.append(done))
    facts = _facts(exporting_ffmpeg, dest)
    assert abs(facts["duration"] - 5.0) <= 0.1 and facts["audio"] and (facts["width"], facts["height"]) == (640, 360)
    assert abs(facts["frames"] - 150) <= 3 and facts["loudest"] > -30
    # Progress counts the whole export, intro and outro too: it only goes up, and never past its length.
    assert seen and seen == sorted(seen) and seen[-1] <= 5.1


def test_clips_at_another_rate_and_size_still_join_the_game(exporting_ffmpeg, tmp_path):
    # A phone's game may run at 29.92 and the clips be made at some other size: all of it is brought to the game's.
    game = _real_game(exporting_ffmpeg, tmp_path, rate="29.92")
    intro = _clip(exporting_ffmpeg, tmp_path / "intro.mp4", 1, size="656x368", rate="30")
    outro = _clip(exporting_ffmpeg, tmp_path / "outro.mp4", 1, size="1280x720", rate="25")
    dest = tmp_path / "game (edited).mp4"
    export.export(REAL_GAME, [game], dest, intro=export.Bookend(intro, 1.0), outro=export.Bookend(outro, 1.0))
    facts = _facts(exporting_ffmpeg, dest)
    assert abs(facts["duration"] - 5.0) <= 0.1 and (facts["width"], facts["height"]) == (640, 360) and facts["audio"]
    assert abs(facts["frames"] - 5 * 29.92) <= 3


def test_a_game_at_5994_joins_an_intro_rendered_at_5994(exporting_ffmpeg, tmp_path):
    from trace_grabber.music import Cue
    game = _real_game(exporting_ffmpeg, tmp_path, rate="60000/1001")
    intro = _clip(exporting_ffmpeg, tmp_path / "intro.mp4", 1, rate="60000/1001")
    outro = _clip(exporting_ffmpeg, tmp_path / "outro.mp4", 1, rate="60000/1001")
    dest = tmp_path / "game (edited).mp4"
    export.export(REAL_GAME, [game], dest, intro=export.Bookend(intro, 1.0), outro=export.Bookend(outro, 1.0),
                  cues=(Cue(_song(exporting_ffmpeg, tmp_path), 0.0, 3.5, 1.5, 0.0, 0.0, 1.0),))
    facts = _facts(exporting_ffmpeg, dest)
    assert abs(facts["duration"] - 5.0) <= 0.1 and facts["audio"] and abs(facts["fps"] - 59.94) < 0.01
    assert abs(facts["frames"] - 5 * 59.94) <= 4


@pytest.mark.parametrize("game_sound", [True, False], ids=["sound-left-out", "game-without-sound"])
def test_music_is_in_a_real_export_whatever_happens_to_the_games_sound(exporting_ffmpeg, tmp_path, game_sound):
    from trace_grabber.music import Cue
    game = _real_game(exporting_ffmpeg, tmp_path, sound=game_sound)
    intro = _clip(exporting_ffmpeg, tmp_path / "intro.mp4", 1)
    dest = tmp_path / "game (edited).mp4"
    export.export(REAL_GAME, [game], dest, sound=False, intro=export.Bookend(intro, 1.0),
                  cues=(Cue(_song(exporting_ffmpeg, tmp_path), 0.0, 0.0, 2.0, 0.0, 0.0, 0.5),))
    facts = _facts(exporting_ffmpeg, dest)
    assert abs(facts["duration"] - 4.0) <= 0.1 and facts["audio"] and facts["loudest"] > -30


def test_a_real_export_with_no_music_and_no_game_sound_has_no_sound_track(exporting_ffmpeg, tmp_path):
    game = _real_game(exporting_ffmpeg, tmp_path, sound=False)
    intro, outro = _clip(exporting_ffmpeg, tmp_path / "intro.mp4", 1), _clip(exporting_ffmpeg, tmp_path / "outro.mp4", 1)
    dest = tmp_path / "game (edited).mp4"
    export.export(REAL_GAME, [game], dest, intro=export.Bookend(intro, 1.0), outro=export.Bookend(outro, 1.0))
    facts = _facts(exporting_ffmpeg, dest)
    assert abs(facts["duration"] - 5.0) <= 0.1 and not facts["audio"] and facts["loudest"] is None


def _silent_game(monkeypatch, duration=5000.0, audio=False):
    monkeypatch.setattr(export, "video_info", lambda path: {"duration": duration, "width": 1920, "height": 1080,
                                                           "bitrate": 5183, "audio": audio, "fps": 30.0})


def test_a_clips_own_background_sound_is_kept_with_nothing_else_to_hear(monkeypatch, tmp_path):
    ran = _fake_export(monkeypatch)
    _silent_game(monkeypatch)
    heard = export.Bookend(Path("/c/intro.mp4"), 6.0, sound=True)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4", intro=heard)
    assert ran["cmd"][ran["cmd"].index("[out]") + 1:ran["cmd"].index("[out]") + 3] == ["-map", "[mix]"] and "-c:a" in ran["cmd"]
    assert "[intro][introa][game][gamea]concat=n=2:v=1:a=1[out][base]" in ran["graph"]
    assert "anullsrc,atrim=0:1200.000" in ran["graph"] and ran["graph"].strip().endswith("[base]anull[mix]")
    # The same with the game's sound left out, and an outro with sound behind an intro without.
    _silent_game(monkeypatch, audio=True)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out2.mp4", sound=False, intro=_intro(),
                  outro=export.Bookend(Path("/c/outro.mp4"), 8.0, sound=True))
    assert "[mix]" in ran["cmd"] and "[intro][introa][game][gamea][outro][outroa]concat=n=3:v=1:a=1" in ran["graph"]
    # A clip without background sound still adds no sound track.
    _silent_game(monkeypatch)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out3.mp4", intro=export.Bookend(Path("/c/intro.mp4"), 6.0, sound=False))
    assert "-c:a" not in ran["cmd"] and "[intro][game]concat=n=2:v=1:a=0[out]" in ran["graph"]
    assert export.Bookend(Path("/c/intro.mp4"), 6.0).sound is False


def test_the_outro_follows_the_game_as_cut_when_the_marks_run_past_the_video(monkeypatch, tmp_path):
    # The marks end at 1300 s but the video stops at 1000: the game is 600 + 300 s, not the marks' 1200.
    ran = _fake_export(monkeypatch)
    _silent_game(monkeypatch, duration=1000.0)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4", intro=_intro(), outro=_outro(), cues=(_song_cue(),))
    assert "anullsrc,atrim=0:900.000," in ran["graph"] and "1200.000," not in ran["graph"].split("[game]")[1]
    assert ran["total"] == 6 + 900 + 8


def test_a_real_export_keeps_a_clips_own_sound(exporting_ffmpeg, tmp_path):
    game = _real_game(exporting_ffmpeg, tmp_path, sound=False)
    intro = _make(exporting_ffmpeg, tmp_path / "intro.mp4", 1, "color=c=navy:s=640x360:r=30", "sine=frequency=660:sample_rate=48000")
    dest = tmp_path / "game (edited).mp4"
    export.export(REAL_GAME, [game], dest, intro=export.Bookend(intro, 1.0, sound=True))
    facts = _facts(exporting_ffmpeg, dest)
    assert abs(facts["duration"] - 4.0) <= 0.1 and facts["audio"] and facts["loudest"] > -30


def test_the_bug_leaves_as_the_exported_game_ends_when_the_marks_run_past_the_video(monkeypatch, tmp_path):
    _fake_export(monkeypatch)
    asked = []
    real = export.filter_script
    monkeypatch.setattr(export, "filter_script", lambda *a, **k: asked.append(k["total"]) or real(*a, **k))
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out.mp4")
    assert asked[-1] == 1200.0                          # the video holds every mark: the marks' length
    _silent_game(monkeypatch, duration=1000.0, audio=True)
    export.export(PROJECT, ["/v/game.mp4"], tmp_path / "out2.mp4")
    assert asked[-1] == 900.0                           # it ends at 1000 s: 600 + 300 of game, not 1200
