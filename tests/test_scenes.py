from trace_grabber import scenes, edit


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
