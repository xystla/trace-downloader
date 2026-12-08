"""Saving a thumbnail through real Chromium."""
import io
from pathlib import Path

import pytest
from PIL import Image

from trace_grabber import edit, scene_render, scenes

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


def test_the_real_thumbnail_can_be_kept_for_a_look(tmp_path):
    """Writes the default thumbnail where a person can look at it, when asked to."""
    import os
    target = os.environ.get("KEEP_THUMBNAIL")
    if not target:
        pytest.skip("only when KEEP_THUMBNAIL names a file")
    look, facts = _scene()
    scene_render.save_thumbnail(look, facts, NO_ASSETS, Path(target))
