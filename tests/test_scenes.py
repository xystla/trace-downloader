import pytest

from trace_grabber import scenes, edit, export, music, paths


def test_nothing_handed_in_gives_the_default_thumbnail():
    assert scenes.clean_thumbnail(None) == scenes.THUMBNAIL


def test_bad_values_fall_back_one_by_one():
    t = scenes.clean_thumbnail({"design": "poster", "pattern": "stars", "gradient": "yes",
                                "teams": {"home": {"color": "red"}}, "texts": {"panel.headline": {"font": "comic", "words": "BIG\nGAME", "color": "#ABCDEF"}},
                                "floodlights": {"picture": {"zoom": 9, "x": -5}}})
    assert t["design"] == "floodlights" and t["pattern"] == "lines" and t["gradient"] is False
    assert t["teams"]["home"]["color"] is None
    assert t["texts"]["panel.headline"] == {"on": True, "words": "BIG\nGAME", "font": "bebas", "color": "#abcdef"}
    assert t["floodlights"]["picture"]["zoom"] == 2.0 and t["floodlights"]["picture"]["x"] == 0


def test_words_are_trimmed_to_sixty_characters_and_two_lines():
    t = scenes.clean_thumbnail({"texts": {"panel.headline": {"words": "A\nB\nC" + "x" * 80}}})
    assert t["texts"]["panel.headline"]["words"].count("\n") == 1 and len(t["texts"]["panel.headline"]["words"]) <= 60
    t = scenes.clean_thumbnail({"texts": {"panel.headline": {"words": "  spaced \t out  \n" + "y" * 80}}})
    assert t["texts"]["panel.headline"]["words"].startswith("spaced out\n") and len(t["texts"]["panel.headline"]["words"]) == 60


def test_match_details_are_short_text_and_unknown_keys_go():
    t = scenes.clean_thumbnail({"match": {"title": " Cup   final " + "z" * 80, "date": 5, "extra": "x"}, "junk": 1})
    assert t["match"]["title"].startswith("Cup final z") and len(t["match"]["title"]) == 40
    assert t["match"]["date"] == "" and "extra" not in t["match"] and "junk" not in t


def test_a_good_thumbnail_is_kept_as_it_is():
    t = scenes.clean_thumbnail({"design": "panel", "pattern": "zigzag", "gradient": True,
                                "crests": {"home": True}, "bubbles": {"shape": "outline", "show": {"date": False}},
                                "panel": {"right": "frame", "frame_t": 12.5, "picture": {"file": "0123456789ab.jpg", "zoom": 1.5, "x": 10, "y": 90}}})
    assert t["design"] == "panel" and t["pattern"] == "zigzag" and t["gradient"] is True
    assert t["crests"] == {"home": True, "away": False}
    assert t["bubbles"]["shape"] == "outline" and t["bubbles"]["show"] == {"date": False, "kickoff": True, "ground": True}
    assert t["panel"]["right"] == "frame" and t["panel"]["frame_t"] == 12.5
    assert t["panel"]["picture"] == {"file": "0123456789ab.jpg", "zoom": 1.5, "x": 10, "y": 90}


def test_a_game_date_reads_the_way_people_say_it():
    assert scenes.match_date("2026-12-06") == "Sun 6 Dec" and scenes.match_date("") == ""
    assert scenes.match_date("not a date") == ""


def test_a_darker_shade():
    assert scenes.shade("#b3121f", -0.4) == "#6b0b13"


def test_a_lighter_shade():
    assert scenes.shade("#000000", 0.5) == "#808080" and scenes.shade("#102030", 1) == "#ffffff"


def test_the_look_fills_team_colours_from_the_score_bug():
    p = edit.clean({"home": {"name": "Aliso", "color": "#2d0a3c"}, "away": {"name": "Rivals", "color": "#b3121f"}})
    look = scenes.look(p, "thumbnail")
    assert look["teams"]["home"] == {"color": "#2d0a3c", "color2": scenes.shade("#2d0a3c", -0.4)}
    p["thumbnail"]["teams"]["away"]["color"] = "#ffffff"
    assert scenes.look(p, "thumbnail")["teams"]["away"]["color"] == "#ffffff"
    assert p["thumbnail"]["teams"]["home"]["color"] is None             # the project itself is left alone


def test_the_split_outro_slides_in_over_the_end_of_the_game():
    p = edit.clean({"home": {"name": "Aliso", "color": "#2d0a3c"}})
    p["marks"] = [{"t": 10.0, "kind": "start"}, {"t": 1300.0, "kind": "end"}]
    p["outro"]["background"].update(kind="video", soft=True, darken=40)
    assert scenes.look(p, "outro")["background"]["kind"] == "video"
    p["outro"]["layout"] = "split"
    bg = scenes.look(p, "outro")["background"]
    assert (bg["kind"], bg["game_t"], bg["ending"], bg["soft"], bg["darken"], bg["sound"]) == ("game", 1300.0, True, False, 0, "off")
    assert p["outro"]["background"]["kind"] == "video"                  # kept for the other layouts
    p["marks"] = [{"t": 10.0, "kind": "start"}]                          # no end yet: nothing from the game
    assert scenes.look(p, "outro")["background"]["kind"] == "plain"


def test_the_facts_are_the_teams_and_the_match():
    p = edit.clean({"home": {"name": "Aliso", "color": "#2d0a3c"}, "thumbnail": {"match": {"title": "Final"}}})
    f = scenes.facts(p, [])
    assert f["home"] == {"name": "Aliso", "code": "ALI", "color": "#2d0a3c"} and f["away"]["code"] == "AWY"
    assert f["match"]["title"] == "Final"


def test_an_edit_keeps_its_thumbnail_and_drops_unknown_keys():
    kept = edit.clean({"thumbnail": {"design": "panel", "junk": 1}})
    assert kept["thumbnail"]["design"] == "panel" and "junk" not in kept["thumbnail"]


def test_the_floodlights_background_is_a_picture_or_the_drawn_glow():
    assert scenes.clean_thumbnail({"floodlights": {"background": "drawn"}})["floodlights"]["background"] == "drawn"
    assert scenes.clean_thumbnail({"floodlights": {"background": "video"}})["floodlights"]["background"] == "picture"


def test_the_look_carries_over_but_this_matchs_details_do_not():
    p = edit.clean({"thumbnail": {"design": "panel", "match": {"title": "WEEK 9", "ground": "Aliso Park"},
                    "teams": {"home": {"color": "#000001"}, "away": {"color": "#000002"}},
                    "crests": {"home": True, "away": True}, "panel": {"right": "frame", "frame_t": 812.0}}})
    kept = scenes.carry_over(p)["thumbnail"]
    assert kept["design"] == "panel" and kept["teams"]["home"]["color"] == "#000001"
    assert kept["match"] == scenes.THUMBNAIL["match"] and kept["teams"]["away"]["color"] is None
    assert kept["crests"] == {"home": True, "away": False}
    assert kept["panel"]["right"] == "picture" and kept["panel"]["frame_t"] is None


def test_a_new_edit_starts_from_what_was_carried_over_with_this_games_date():
    start = scenes.starting({"thumbnail": {"design": "colours"}}, "2026-12-06")
    assert start["thumbnail"]["design"] == "colours" and start["thumbnail"]["match"]["date"] == "Sun 6 Dec"
    assert scenes.starting(None, "")["thumbnail"] == scenes.THUMBNAIL


def test_a_goal_at_twelve_thirty_four_is_the_thirteenth_minute():
    marks = [{"kind": "start", "t": 100.0}, {"kind": "goal_home", "t": 854.0},
             {"kind": "goal_away", "t": 100.0 + 720.0}, {"kind": "end", "t": 3000.0}]
    assert scenes.goal_minutes(marks, [(100.0, 3000.0)]) == {"home": ["13'"], "away": ["13'"]}


def test_a_goal_in_the_first_second_is_the_first_minute():
    marks = [{"kind": "goal_home", "t": 100.5}]
    assert scenes.goal_minutes(marks, [(100.0, 3000.0)]) == {"home": ["1'"], "away": []}


def test_minutes_follow_the_clock_with_the_breaks_cut_out():
    segments = [(0.0, 1200.0), (1800.0, 3000.0)]           # a ten-minute break after twenty minutes
    marks = [{"kind": "goal_home", "t": 600.0}, {"kind": "goal_home", "t": 1830.0}, {"kind": "goal_away", "t": 2100.0}]
    assert scenes.goal_minutes(marks, segments) == {"home": ["11'", "21'"], "away": ["26'"]}


def test_a_goal_inside_a_break_has_no_minute():
    marks = [{"kind": "goal_home", "t": 1500.0}]
    assert scenes.goal_minutes(marks, [(0.0, 1200.0), (1800.0, 3000.0)]) == {"home": [], "away": []}


def test_the_facts_carry_the_score_and_the_goal_minutes():
    p = edit.clean({"marks": [{"kind": "goal_home", "t": 10.0}, {"kind": "goal_home", "t": 700.0},
                              {"kind": "goal_away", "t": 5000.0}]})
    f = scenes.facts(p, [(0.0, 3000.0)])
    assert f["score"] == {"home": 2, "away": 0} and f["goals"] == {"home": ["1'", "12'"], "away": []}


def test_intro_and_outro_start_off_at_six_seconds():
    i, o = scenes.clean_intro(None), scenes.clean_outro(None)
    assert (i["on"], i["length"], i["scene"], i["background"]["start"]) == (False, 6, "vs", 3.0)
    assert (o["on"], o["length"], o["layout"], o["music"]["lineup"]) == (False, 6, "classic", "end")
    assert i["music"]["overlap"] == 0 and o["music"]["track"] == "outro"


def test_a_length_that_isnt_offered_falls_back_to_six():
    assert scenes.clean_intro({"length": 5})["length"] == 6
    assert scenes.clean_outro({"length": 8})["length"] == 8


def test_into_the_game_is_kept_between_0_and_15_seconds():
    assert scenes.clean_intro({"music": {"overlap": 40}})["music"]["overlap"] == 15
    assert scenes.clean_outro({"music": {"overlap": -3}})["music"]["overlap"] == 0
    assert scenes.clean_intro({"music": {"overlap": 7}})["music"]["overlap"] == 7


def test_a_background_kind_must_be_one_that_scene_offers():
    assert scenes.clean_intro({"background": {"kind": "glow"}})["background"]["kind"] == "stadium"
    assert scenes.clean_outro({"background": {"kind": "slant"}})["background"]["kind"] == "slant"


def test_changing_the_intros_match_details_never_changes_the_thumbnails():
    p = edit.clean({"thumbnail": {"match": {"title": "WEEK 9"}}})
    assert scenes.look(p, "intro")["match"]["title"] == "WEEK 9"
    p["intro"]["match"] = {"title": "FINAL"}
    p = edit.clean(p)
    assert scenes.look(p, "intro")["match"]["title"] == "FINAL" and p["thumbnail"]["match"]["title"] == "WEEK 9"


def test_the_intro_and_outro_carry_over_without_this_matchs_parts():
    p = edit.clean({"intro": {"on": True, "match": {"title": "FINAL"}, "teams": {"away": {"color": "#000002"}},
                              "texts": {"teams.away_line": {"on": True, "words": "AWAY TODAY"}},
                              "background": {"kind": "game", "game_t": 90.0}},
                    "outro": {"on": True, "teams": {"away": {"color": "#000003"}},
                              "background": {"kind": "game", "game_t": 5.0}}})
    kept = scenes.carry_over(p)
    assert kept["intro"]["on"] and kept["intro"]["match"] is None and kept["intro"]["teams"]["away"]["color"] is None
    assert kept["intro"]["texts"]["teams.away_line"] == scenes.INTRO["texts"]["teams.away_line"]
    assert kept["intro"]["background"]["kind"] == "stadium" and kept["intro"]["background"]["game_t"] is None
    assert kept["outro"]["on"] and kept["outro"]["teams"]["away"]["color"] is None
    assert kept["outro"]["background"]["kind"] == "glow" and kept["outro"]["background"]["game_t"] is None


def test_the_bundled_media_is_there_and_the_right_shape():
    video = export.video_info(scenes.bundled("stadium-lights.mp4"))
    assert (video["width"], video["height"], video["audio"]) == (1920, 1080, True)
    assert video["duration"] == pytest.approx(18.5, abs=0.2)
    assert music.length(scenes.bundled("default-intro.m4a")) == pytest.approx(91, abs=1)
    assert music.length(scenes.bundled("default-outro.m4a")) == pytest.approx(134.7, abs=1)
    assert scenes.bundled("stadium.jpg").is_file()


def test_bundled_only_gives_the_four_named_media_files():
    assert scenes.bundled("default-outro.m4a") == paths.resource_dir() / "gui/web/media/default-outro.m4a"
    for name in ("../scenes.py", "other.mp4", "default-intro.wav", ""):
        with pytest.raises(ValueError):
            scenes.bundled(name)


def test_a_length_of_eight_is_kept_as_the_whole_number_eight():
    length = scenes.clean_intro({"length": 8.0})["length"]
    assert length == 8 and type(length) is int
    assert type(scenes.clean_outro({"length": 4.0})["length"]) is int


@pytest.mark.parametrize("design", ["floodlights", "colours", "panel"])
def test_the_thumbnails_picture_behind_an_intro_or_outro_keeps_its_framing(design):
    p = edit.clean({"thumbnail": {"design": design, design: {"picture": {"zoom": 1.6, "x": 30, "y": 70}}}})
    for kind in ("intro", "outro"):
        framing = scenes.look(p, kind)["background"]["thumb_picture"]
        assert (framing["zoom"], framing["x"], framing["y"]) == (1.6, 30, 70)
    assert "thumb_picture" not in scenes.look(p, "thumbnail").get("background", {})
    assert "thumb_picture" not in p["intro"]["background"]          # worked out for the look, never kept


def test_a_game_clip_that_carries_over_as_the_usual_background_has_its_usual_look():
    p = edit.clean({"intro": {"background": {"kind": "game", "game_t": 90.0, "start": 7.0, "soft": False,
                                             "darken": 40, "sound": "full"}},
                    "outro": {"background": {"kind": "game", "game_t": 5.0, "start": 2.0, "soft": False,
                                             "darken": 35, "sound": "low", "color": "#223344"}}})
    kept = scenes.carry_over(p)
    for kind, template in (("intro", scenes.INTRO), ("outro", scenes.OUTRO)):
        bg, usual = kept[kind]["background"], template["background"]
        assert {key: bg[key] for key in ("start", "soft", "darken", "sound")} == \
            {key: usual[key] for key in ("start", "soft", "darken", "sound")}
    assert kept["outro"]["background"]["color"] == "#223344"        # the glow's own colour is the person's


def test_a_pictures_focal_point_is_always_a_float():
    from trace_grabber import edit
    p = edit.clean({})
    for picture in (p["thumbnail"]["floodlights"]["picture"], p["thumbnail"]["panel"]["picture"]):
        assert isinstance(picture["x"], float) and isinstance(picture["y"], float)
