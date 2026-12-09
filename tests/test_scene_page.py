"""The scene page (gui/web/scenes) drawn in real Chromium: the three thumbnail
designs, with no crest pictures, long words, and bubbles in every font; and the
intro's scenes and the outro's layouts, drawn moment by moment from the time alone."""
import copy
import io
from pathlib import Path

import pytest
from PIL import Image

from trace_grabber import edit, scenes

PAGE = Path(__file__).resolve().parent.parent / "gui" / "web" / "scenes" / "scene.html"
DESIGNS = ["floodlights", "colours", "panel"]
NO_ASSETS = {"crests": {"home": None, "away": None}, "picture": None, "centre": None, "panel": None}


@pytest.fixture(scope="module")
def browser():
    try:
        from playwright.sync_api import sync_playwright
        play = sync_playwright().start()
    except Exception:
        pytest.skip("Chromium isn't installed")
    try:
        chromium = play.chromium.launch()
    except Exception:
        play.stop()
        pytest.skip("Chromium isn't installed")
    yield chromium
    chromium.close()
    play.stop()


@pytest.fixture
def page(browser):
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    page.errors = []
    page.on("console", lambda m: m.type == "error" and page.errors.append(m.text))
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    yield page
    page.close()


def project(design="floodlights", **match):
    p = edit.clean({"home": {"name": "Aliso", "color": "#2d0a3c"}, "away": {"name": "Rivals FC", "color": "#b3121f"},
                    "thumbnail": {"design": design}})
    p["thumbnail"]["match"].update({"title": "WEEK 9", "date": "Sat 6 Dec", "kickoff": "10:30 AM", "ground": "Aliso Park"})
    p["thumbnail"]["match"].update(match)
    return p


def settings(design="floodlights", **match):
    p = project(design, **match)
    return scenes.look(p, "thumbnail"), scenes.facts(p, [])


def show(page, look, facts, assets=NO_ASSETS, t=0):
    page.goto(PAGE.as_uri())
    page.evaluate("async a => { await stage.show(a[0], a[1], a[2], a[3]); stage.at(a[4]) }",
                  ["thumbnail", look, facts, assets, t])


def crest_file(tmp_path) -> str:
    path = tmp_path / "crest.png"
    Image.new("RGB", (100, 120), "#3355aa").save(path)
    return path.as_uri()


@pytest.mark.parametrize("design", DESIGNS)
def test_each_design_draws_without_errors_or_broken_pictures(page, design, tmp_path):
    look, facts = settings(design)
    show(page, look, facts, {**NO_ASSETS, "crests": {"home": crest_file(tmp_path), "away": None}})
    assert page.errors == []
    sizes = page.evaluate("[...document.images].map(i => [i.src, i.naturalWidth])")
    assert sizes and all(width > 0 for _, width in sizes), sizes


@pytest.mark.parametrize("design", DESIGNS)
def test_a_team_with_no_crest_gets_a_shield_in_its_colour_with_its_code(page, design):
    look, facts = settings(design)
    show(page, look, facts)
    shields = page.evaluate("""[...document.querySelectorAll('.td-shield')].map(s =>
        [s.textContent.trim(), s.querySelector('path').getAttribute('fill')])""")
    assert shields == [[facts["home"]["code"], look["teams"]["home"]["color"]],
                       [facts["away"]["code"], look["teams"]["away"]["color"]]]
    assert page.evaluate("document.querySelectorAll('img.td-crest-pic').length") == 0


def test_a_light_teams_shield_has_dark_letters_so_its_code_can_be_read(page):
    look, facts = settings("floodlights")
    look["teams"]["home"]["color"] = "#ffffff"
    look["teams"]["away"]["color"] = "#1e5ac8"
    show(page, look, facts)
    inks = page.evaluate("[...document.querySelectorAll('.td-shield text')].map(t => t.getAttribute('fill'))")
    assert inks == ["#1c1226", "#fff"]


@pytest.mark.parametrize("design", DESIGNS)
def test_crests_and_pictures_that_wont_load_never_show_broken(page, design, tmp_path):
    look, facts = settings(design)
    look["colours"]["centre"] = "picture"
    gone = lambda name: (tmp_path / name).as_uri()          # files that aren't there
    show(page, look, facts, {"crests": {"home": gone("home.png"), "away": gone("away.png")},
                             "picture": gone("picture.jpg"), "centre": gone("centre.jpg"), "panel": gone("panel.jpg")})
    assert page.evaluate("document.querySelectorAll('.td-shield').length") == 2
    sizes = page.evaluate("[...document.images].map(i => [i.src, i.naturalWidth])")
    assert sizes and all(width > 0 for _, width in sizes), sizes


@pytest.mark.parametrize("design", DESIGNS)
def test_long_names_and_titles_stay_inside_the_picture(page, design):
    long = "SADDLEBACK VALLEY UNITED FC"
    p = project(design, title="THE VERY LONG CUP FINAL TITLE!", ground="Saddleback Valley Sports Park North")
    p["home"]["name"] = p["away"]["name"] = long
    look, facts = scenes.look(p, "thumbnail"), scenes.facts(p, [])
    assert len(look["match"]["title"]) == 30
    show(page, look, facts)
    boxes = page.evaluate("""[...document.querySelectorAll('[data-text]')].map(e => {
        const r = e.getBoundingClientRect();
        return {text: e.dataset.text, left: r.left, top: r.top, right: r.right, bottom: r.bottom,
                scroll: e.scrollWidth, client: e.clientWidth}})""")
    assert boxes
    for box in boxes:
        assert box["left"] >= -0.5 and box["top"] >= -0.5, box
        assert box["right"] <= 1920.5 and box["bottom"] <= 1080.5, box
        assert box["scroll"] <= box["client"], box


@pytest.mark.parametrize("design, sizes", [
    ("floodlights", {"floodlights.title": 249.6, "floodlights.vs": 192}),
    ("colours", {"colours.title": 96, "colours.vs": 69.12, "colours.names": 163.2, "colours.info": 38.4}),
    ("panel", {"panel.title": 49.92, "panel.headline": 172.8, "panel.info": 42.24}),
])
def test_words_that_fit_keep_the_designs_full_size(page, design, sizes):
    look, facts = settings(design)
    show(page, look, facts)
    drawn = page.evaluate("Object.fromEntries([...document.querySelectorAll('[data-text]')].map(e => [e.dataset.text, parseFloat(e.style.fontSize)]))")
    for key, size in sizes.items():
        assert drawn[key] == pytest.approx(size), key


def ink_centre(png: bytes):
    """The middle of the dark pixels inside a pill-shaped bubble's picture, and the picture's middle."""
    image = Image.open(io.BytesIO(png)).convert("L")
    width, height = image.size
    radius, pixels = height / 2, image.load()
    xs, ys = [], []
    for y in range(height):
        for x in range(width):
            centre_x = min(max(x + 0.5, radius), width - radius)        # the nearer end's middle, inside the straight part
            inside = (x + 0.5 - centre_x) ** 2 + (y + 0.5 - radius) ** 2 < (radius - 3) ** 2
            if inside and pixels[x, y] < 110:
                xs.append(x)
                ys.append(y)
    assert xs, "no ink"
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2), ((width - 1) / 2, (height - 1) / 2)


@pytest.mark.parametrize("font", ["barlow", "bebas", "anton", "saira", "titillium", "poppins"])
def test_bubble_words_sit_in_the_middle_of_the_bubble(page, font):
    look, facts = settings("floodlights")
    look["bubbles"]["font"] = font
    show(page, look, facts)
    (ink_x, ink_y), (mid_x, mid_y) = ink_centre(page.locator(".td-bubble").first.screenshot())
    assert abs(ink_y - mid_y) <= 2, (ink_y, mid_y)
    assert abs(ink_x - mid_x) <= 2, (ink_x, mid_x)


def test_an_empty_detail_leaves_its_bubble_off(page):
    look, facts = settings("floodlights", ground="")
    show(page, look, facts)
    assert page.evaluate("[...document.querySelectorAll('.td-bubble')].map(b => b.textContent.trim())") == [
        "Sat 6 Dec", "10:30 AM"]


def test_a_line_that_is_off_is_not_shown(page):
    look, facts = settings("floodlights")
    look["texts"]["floodlights.title"]["on"] = False
    show(page, look, facts)
    assert page.evaluate("getComputedStyle(document.querySelector('[data-text=\"floodlights.title\"]')).visibility") == "hidden"


def test_the_panel_headline_breaks_where_the_words_do(page):
    look, facts = settings("panel")
    show(page, look, facts)
    assert page.evaluate("document.querySelector('[data-text=\"panel.headline\"]').innerText") == "FULL\nMATCH"
    assert page.evaluate("document.querySelector('[data-text=\"panel.title\"]').textContent") == "— WEEK 9 —"
    assert page.evaluate("document.querySelector('[data-text=\"panel.info\"]').textContent") == "Aliso vs Rivals FC · Sat 6 Dec"


def test_the_same_settings_draw_the_same_picture_twice(page):
    look, facts = settings("floodlights")
    show(page, look, facts)
    first = page.screenshot()
    show(page, copy.deepcopy(look), copy.deepcopy(facts))
    assert page.screenshot() == first


# ---- the intro's scenes and the outro's layouts ------------------------------

SCENES = [("intro", "teams"), ("intro", "vs"), ("outro", "classic"), ("outro", "bar"), ("outro", "split")]
OUTROS = ["classic", "bar", "split"]
GOALS = [{"t": 700.0, "kind": "goal_home"}, {"t": 1500.0, "kind": "goal_away"}, {"t": 2000.0, "kind": "goal_home"}]
LENGTH = 6


def scene_settings(kind, which, marks=GOALS, long=False):
    """The look and facts of an intro scene or outro layout, as the app hands them over."""
    p = project()
    p["marks"] = copy.deepcopy(marks)
    p[kind]["scene" if kind == "intro" else "layout"] = which
    for side, words in (("home", "EST. 2015"), ("away", "EST. 1998")):
        p["intro"]["texts"][f"teams.{side}_line"].update(on=True, words=words)
    if long:
        p["home"]["name"] = p["away"]["name"] = "SADDLEBACK VALLEY UNITED FC"
        for side in ("home", "away"):
            p["intro"]["texts"][f"teams.{side}_line"]["words"] = "UNDER FOURTEEN BOYS PREMIER"
    return scenes.look(p, kind), scenes.facts(p, [(0.0, 6000.0)])


def show_scene(page, kind, look, facts, assets=NO_ASSETS, t=0.0, transparent=False):
    page.goto(PAGE.as_uri())
    page.evaluate("async a => { await stage.show(a[0], a[1], a[2], a[3], {transparent: a[5]}); stage.at(a[4]) }",
                  [kind, look, facts, assets, t, transparent])


def at(page, t):
    page.evaluate("t => stage.at(t)", t)


def image(png: bytes):
    return Image.open(io.BytesIO(png))


@pytest.mark.parametrize("kind, which", SCENES)
def test_each_scene_draws_without_errors_at_every_quarter(page, kind, which):
    look, facts = scene_settings(kind, which)
    show_scene(page, kind, look, facts)
    assert page.evaluate("stage.length()") == LENGTH
    for t in (0, LENGTH / 4, LENGTH / 2, 3 * LENGTH / 4, LENGTH):
        at(page, t)
        assert page.errors == [], (t, page.errors)
    at(page, LENGTH / 2)
    low, high = image(page.screenshot()).convert("L").getextrema()
    assert high - low > 100            # something is drawn, not one flat colour


@pytest.mark.parametrize("kind, which", SCENES)
def test_a_moment_draws_the_same_picture_however_it_was_reached(page, kind, which):
    look, facts = scene_settings(kind, which)
    show_scene(page, kind, look, facts)
    at(page, 3.0)
    straight = page.screenshot()
    for t in (1, 5, 3.0):
        at(page, t)
    assert page.screenshot() == straight


@pytest.mark.parametrize("kind, which", SCENES)
def test_the_scene_moves(page, kind, which):
    look, facts = scene_settings(kind, which)
    if which == "vs":
        look["background"]["kind"] = "thumb"        # a still the stage draws (a video would move behind it)
    show_scene(page, kind, look, facts, t=LENGTH / 2)
    middle = page.screenshot()
    at(page, LENGTH - 0.01)
    assert page.screenshot() != middle


@pytest.mark.parametrize("layout", OUTROS)
def test_a_fading_outro_ends_on_black(page, layout):
    look, facts = scene_settings("outro", layout)
    assert look["ending"] == "fade"
    show_scene(page, "outro", look, facts, t=LENGTH)
    assert max(high for _, high in image(page.screenshot()).convert("RGB").getextrema()) <= 8


@pytest.mark.parametrize("layout", OUTROS)
def test_a_cut_outro_ends_on_the_picture(page, layout):
    look, facts = scene_settings("outro", layout)
    look["ending"] = "cut"
    show_scene(page, "outro", look, facts, t=LENGTH - 1)
    before = page.screenshot()
    at(page, LENGTH)
    end = page.screenshot()
    assert end == before
    assert image(end).convert("L").getextrema()[1] > 200        # the white score is still there


@pytest.mark.parametrize("kind, which, t", [("intro", "vs", LENGTH / 2), ("intro", "teams", 0),
                                           ("outro", "classic", LENGTH / 2), ("outro", "bar", LENGTH / 2)])
def test_a_transparent_stage_has_a_see_through_background(page, kind, which, t):
    look, facts = scene_settings(kind, which)
    look["background"]["kind"] = "stadium" if kind == "intro" else "video"
    show_scene(page, kind, look, facts, t=t, transparent=True)
    corner = lambda: image(page.screenshot(omit_background=True)).convert("RGBA").getpixel((0, 0))
    assert corner()[3] == 0
    look["background"]["kind"] = "drawn"            # a background the stage draws itself, and no see-through
    show_scene(page, kind, look, facts, t=t)
    assert corner()[3] == 255


@pytest.mark.parametrize("kind, which", [("intro", "teams"), ("outro", "classic"), ("outro", "bar"), ("outro", "split")])
def test_long_team_names_stay_inside_the_picture(page, kind, which):
    many = [{"t": 60.0 * n + 30, "kind": "goal_home" if n % 2 else "goal_away"} for n in range(14)]
    look, facts = scene_settings(kind, which, marks=many, long=True)
    show_scene(page, kind, look, facts, t=LENGTH / 2)
    boxes = page.evaluate("""[...document.querySelectorAll('[data-text]')].filter(e => e.offsetWidth).map(e => {
        const r = e.getBoundingClientRect();
        return {text: e.dataset.text, words: e.textContent, left: r.left, top: r.top, right: r.right, bottom: r.bottom,
                scroll: e.scrollWidth, client: e.clientWidth}})""")
    crests = page.evaluate("""[...document.querySelectorAll('.td-crest')].map(e => {
        const r = e.getBoundingClientRect(); return {left: r.left, top: r.top, right: r.right, bottom: r.bottom}})""")
    assert any("SADDLEBACK" in box["words"] for box in boxes) and len(crests) == 2
    for box in boxes:
        assert box["left"] >= -0.5 and box["top"] >= -0.5, box
        assert box["right"] <= 1920.5 and box["bottom"] <= 1080.5, box
        assert box["scroll"] <= box["client"], box
        for c in crests:
            apart = box["right"] <= c["left"] or c["right"] <= box["left"] or box["bottom"] <= c["top"] or c["bottom"] <= box["top"]
            assert apart, (box, c)


@pytest.mark.parametrize("layout", OUTROS)
def test_a_nil_nil_outro_has_no_goal_minutes_line(page, layout):
    look, facts = scene_settings("outro", layout, marks=[])
    show_scene(page, "outro", look, facts, t=LENGTH / 2)
    assert page.evaluate("[...document.querySelectorAll('[data-text=goals]')].filter(e => e.offsetWidth).length") == 0
    assert page.evaluate("[...document.querySelectorAll('[data-text=score]')].map(e => e.textContent).join(' ')") in (
        "0–0", "0 0")
    look, facts = scene_settings("outro", layout)
    show_scene(page, "outro", look, facts, t=LENGTH / 2)
    assert page.evaluate("[...document.querySelectorAll('[data-text=goals]')].filter(e => e.offsetWidth).map(e => e.textContent)") == [
        "12' · 34'", "26'"]


@pytest.mark.parametrize("t, score", [(0.5, "0–0"), (1.5, "1–0"), (2.5, "1–1"), (3.0, "2–1"), (5.5, "2–1")])
def test_a_counting_score_adds_one_goal_per_slice_of_the_first_half(page, t, score):
    look, facts = scene_settings("outro", "classic")
    look["arrive"] = "count"
    show_scene(page, "outro", look, facts, t=t)
    assert page.evaluate("document.querySelector('[data-text=score]').textContent") == score


@pytest.mark.parametrize("style", scenes.VS_STYLES)
def test_every_vs_style_draws(page, style):
    look, facts = scene_settings("intro", "vs")
    look["vs"]["style"] = style
    show_scene(page, "intro", look, facts, t=LENGTH / 2)
    assert page.errors == []
    box = page.evaluate("""(() => { const r = document.querySelector('.td-versus').getBoundingClientRect();
        return {x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2, w: r.width, h: r.height} })()""")
    assert box["w"] > 50 and box["h"] > 50, box
    assert abs(box["x"] - 960) <= 2 and abs(box["y"] - 540) <= 2, box
    words = page.evaluate("getComputedStyle(document.querySelector('[data-text=\"vs.vs\"]')).visibility")
    assert words == "visible"


@pytest.mark.parametrize("kind, which, sizes", [
    ("intro", "teams", {"teams.home_name": 61.44, "teams.home_line": 49.92}),
    ("intro", "vs", {"vs.title": 249.6, "vs.vs": 192}),
    ("outro", "classic", {"top": 46.08, "names": 53.76, "goals": 36.48, "bottom": 42.24}),
    ("outro", "bar", {"top": 46.08, "names": 46.08, "goals": 36.48}),
    ("outro", "split", {"top": 46.08, "names": 80.64, "goals": 36.48, "bottom": 34.56}),
])
def test_scene_words_that_fit_keep_their_full_size(page, kind, which, sizes):
    look, facts = scene_settings(kind, which)
    show_scene(page, kind, look, facts, t=LENGTH / 2)
    drawn = page.evaluate("""(() => { const d = {}; document.querySelectorAll('[data-text]').forEach(e => {
        if (!(e.dataset.text in d)) d[e.dataset.text] = parseFloat(e.style.fontSize) }); return d })()""")
    for key, size in sizes.items():
        assert drawn[key] == pytest.approx(size), key


def test_each_team_rides_in_with_its_name_and_line(page):
    look, facts = scene_settings("intro", "teams")
    show_scene(page, "intro", look, facts, t=0.3)                  # the bands are part way in
    rows = page.evaluate("""['home', 'away'].map(side => {
        const band = document.querySelector('.td-band-' + side).getBoundingClientRect();
        return ['name', 'line'].map(k => { const e = document.querySelector('[data-text="teams.' + side + '_' + k + '"]');
            return [e.getBoundingClientRect().left - band.left, getComputedStyle(e).opacity] }) })""")
    assert [[round(left, 1), opacity] for left, opacity in rows[0]] == [[115.2, "0.92"], [1164.8, "0.8"]]
    assert [[round(left, 1), opacity] for left, opacity in rows[1]] == [[115.2, "0.92"], [1164.8, "0.8"]]
    assert page.evaluate("document.querySelector('.td-band-home').getBoundingClientRect().left") < -100


@pytest.mark.parametrize("kind, which", [("intro", "vs"), ("outro", "classic")])
def test_the_thumbnails_picture_behind_keeps_the_thumbnails_framing(page, kind, which):
    look, facts = scene_settings(kind, which)
    look["background"]["kind"] = "thumb"
    pictures = []
    for framing in ({"zoom": 1.0, "x": 50, "y": 50}, {"zoom": 2.0, "x": 0, "y": 100}):
        look["background"]["thumb_picture"].update(framing)
        show_scene(page, kind, look, facts, t=LENGTH / 2)
        pictures.append(page.screenshot())
    assert pictures[0] != pictures[1]


def test_the_split_outros_halves_cover_the_picture_from_its_first_frame(page):
    """Sliding in, the halves showed the background behind them for a moment, which looked like a glitch."""
    look, facts = scene_settings("outro", "split")
    look["background"].update(kind="plain", color="#00ff00", darken=0)
    show_scene(page, "outro", look, facts)
    for t in (0, 0.1, 0.3, 0.6):
        at(page, t)
        shot = image(page.screenshot()).convert("RGB")
        green = sum(n for n, (r, g, b) in shot.getcolors(1 << 20) if g > 200 and r < 80 and b < 80)
        assert green == 0, t
        assert shot.getpixel((2, 2)) != shot.getpixel((2, 1077))         # each team's half, top and bottom
