"""Drawing a scene (the thumbnail, later the intro and outro) in headless Chromium
and saving what it shows. Each Renderer starts its own browser on the thread that
calls it; the app's logged-in browser is never touched."""
from pathlib import Path

from playwright.sync_api import sync_playwright

from . import paths, tools

PAGE = paths.resource_dir() / "gui/web/scenes/scene.html"
THUMBNAIL_SIZE = (1280, 720)
THUMBNAIL_LIMIT = 2_000_000          # bytes: YouTube takes thumbnails up to 2 MB
QUALITIES = (92, 85, 75, 60)


class Renderer:
    """A headless Chromium window of one size that a scene is drawn in."""

    def __init__(self, width: int, height: int):
        self.size = {"width": width, "height": height}
        self._play = self._browser = self.page = None

    def __enter__(self):
        try:
            self._play = sync_playwright().start()
            self._browser = self._play.chromium.launch()
            self.page = self._browser.new_page(viewport=self.size)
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
        self._play = self._browser = self.page = None

    def show(self, kind, look, facts, assets, transparent=False) -> None:
        """Draw a scene and wait until its fonts and pictures are ready."""
        self.page.goto(PAGE.as_uri())
        self.page.evaluate(
            "([kind, look, facts, assets, transparent]) => window.stage.show(kind, look, facts, assets, {transparent})",
            [kind, look, facts, assets, transparent])
        self.page.wait_for_function("document.fonts.status === 'loaded'")

    def at(self, t: float) -> None:
        """Move the scene to `t` seconds into it."""
        self.page.evaluate("t => window.stage.at(t)", t)

    def png(self, transparent=False) -> bytes:
        return self.page.screenshot(type="png", omit_background=transparent)

    def jpeg(self, quality: int) -> bytes:
        return self.page.screenshot(type="jpeg", quality=quality)


def as_urls(files: dict, to_url) -> dict:
    """The assets of a scene with each file turned into an address (None stays None)."""
    def convert(value):
        if isinstance(value, dict):
            return {key: convert(item) for key, item in value.items()}
        return None if value is None else to_url(Path(value))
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
    with tools.complete_or_nothing(dest) as part:
        part.write_bytes(data)
    return dest
