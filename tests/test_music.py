import subprocess
from pathlib import Path

import pytest

from trace_grabber import export, music, scenes
from trace_grabber.tools import ffmpeg_path, subprocess_flags

OUT = scenes.MUSIC_OUTRO
P = Path("song.m4a")


@pytest.fixture(scope="module")
def song_5s_then_3s_quiet(tmp_path_factory):
    """A 5 second note followed by 3 seconds of silence, as a stereo m4a."""
    path = tmp_path_factory.mktemp("songs") / "note.m4a"
    subprocess.run([ffmpeg_path(), "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=5",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=3",
                    "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1,aformat=channel_layouts=stereo[a]",
                    "-map", "[a]", "-y", str(path)], check=True, **subprocess_flags())
    return path


def test_a_song_ends_where_its_sound_stops_not_where_the_file_does(song_5s_then_3s_quiet):
    assert music.song_end(song_5s_then_3s_quiet) == pytest.approx(5.0, abs=0.05)
    assert music.length(song_5s_then_3s_quiet) == pytest.approx(8.0, abs=0.1)


def test_a_file_with_only_sound_is_read(song_5s_then_3s_quiet):
    info = export.video_info(song_5s_then_3s_quiet, need_picture=False)
    assert info["duration"] > 0 and (info["width"], info["height"]) == (0, 0) and info["audio"] is True


def test_ending_on_the_songs_ending_lands_its_last_note_just_before_the_end():
    c = music.cue({**OUT, "lineup": "end"}, P, span=6, at=100.0, lufs=-16, end=131.6, overlap_side="before")
    assert (c.start, c.at, c.length) == pytest.approx((125.9, 100.0, 6.0))


def test_a_song_shorter_than_the_outro_waits_then_plays():
    c = music.cue({**OUT, "lineup": "end"}, P, span=8, at=100.0, lufs=-16, end=5.0, overlap_side="before")
    assert (c.start, c.at, c.length) == pytest.approx((0.0, 102.7, 5.3))


def test_lining_up_at_the_start_plays_from_the_chosen_second():
    c = music.cue({**OUT, "lineup": "start", "start": 12.5}, P, span=6, at=0.0, lufs=-16, end=90, overlap_side="after")
    assert (c.start, c.at, c.length) == pytest.approx((12.5, 0.0, 6.0))


def test_a_loud_song_is_turned_down_to_minus_16_lufs():
    c = music.cue({**OUT, "volume": 100}, P, span=6, at=0, lufs=-8.8, end=90, overlap_side="before")
    assert c.gain_db == pytest.approx(-7.2)


def test_volume_80_is_about_two_decibels_down():
    c = music.cue({**OUT, "volume": 80}, P, span=6, at=0, lufs=-16, end=90, overlap_side="before")
    assert c.gain_db == pytest.approx(-1.94, abs=0.01)


def test_no_music_or_no_volume_means_no_cue():
    assert music.cue({**OUT, "track": "none"}, P, span=6, at=0, lufs=-16, end=90, overlap_side="before") is None
    assert music.cue({**OUT, "volume": 0}, P, span=6, at=0, lufs=-16, end=90, overlap_side="before") is None


def test_music_carrying_into_the_game_fades_out_over_those_seconds():
    c = music.cue({**OUT, "lineup": "start", "overlap": 5, "fade_in": False, "fade_out": False}, P, span=11, at=0, lufs=-16,
                  end=90, overlap_side="after")
    assert (c.fade_in, c.fade_out) == (0, 5)


def test_music_coming_in_under_the_game_fades_in_over_those_seconds():
    c = music.cue({**OUT, "overlap": 4, "fade_in": False}, P, span=10, at=0, lufs=-16, end=90, overlap_side="before")
    assert (c.fade_in, c.fade_out) == (4, 0)


def test_ticked_fades_are_one_second_in_and_two_out_but_only_two_out_when_lined_up_at_the_start():
    ticked = {"overlap": 0, "fade_in": True, "fade_out": True}
    start = music.cue({**OUT, **ticked, "lineup": "start"}, P, span=6, at=0, lufs=-16, end=90, overlap_side="after")
    assert (start.fade_in, start.fade_out) == (1.0, 2.0)
    end = music.cue({**OUT, **ticked, "lineup": "end"}, P, span=6, at=0, lufs=-16, end=90, overlap_side="before")
    assert (end.fade_in, end.fade_out) == (1.0, 0)


def test_the_game_dips_only_where_music_overlaps_it():
    assert music.duck_windows(6, 0, 600, 4) == [(602.0, 606.0)]
    assert music.duck_windows(6, 3, 600, 0) == [(6, 9)]
    assert music.duck_windows(6, 0, 600, 0) == []


def test_loudness_is_read_once_and_then_remembered(song_5s_then_3s_quiet, tmp_path, monkeypatch):
    cache = tmp_path / "loudness.json"
    first = music.loudness(song_5s_then_3s_quiet, cache)
    assert -40 < first < 0 and cache.is_file()

    def fail(*a, **k):
        raise AssertionError("ffmpeg ran again")
    monkeypatch.setattr(music.subprocess, "run", fail)
    assert music.loudness(song_5s_then_3s_quiet, cache) == first


def test_a_half_written_cache_is_treated_as_empty(song_5s_then_3s_quiet, tmp_path):
    cache = tmp_path / "loudness.json"
    cache.write_text('{"note.m4a|12')
    assert -40 < music.loudness(song_5s_then_3s_quiet, cache) < 0
    assert cache.read_text().startswith("{") and cache.read_text().endswith("}")


def test_a_game_file_with_no_picture_still_says_it_cant_be_read(song_5s_then_3s_quiet):
    with pytest.raises(RuntimeError, match="couldn't be read"):
        export.video_info(song_5s_then_3s_quiet)
    assert music.length(song_5s_then_3s_quiet) == pytest.approx(8.0, abs=0.1)


def test_a_song_ffmpeg_cannot_decode_has_no_end_to_line_up_on(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(music.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=b"", returncode=1))
    with pytest.raises(RuntimeError, match="no sound could be read"):
        music.song_end(tmp_path / "broken.mp3")
