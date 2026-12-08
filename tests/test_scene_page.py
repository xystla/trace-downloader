"""The scene page (gui/web/scenes) drawn in real Chromium: the three thumbnail
designs, with no crest pictures, long words, and bubbles in every font."""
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
