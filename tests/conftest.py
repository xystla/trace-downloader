"""Fixtures shared by more than one test file."""
import os
import subprocess
from pathlib import Path

import pytest

from trace_grabber import export, tools


def _shipped_ffmpeg():
    """The ffmpeg the app ships (bin/ffmpeg, fetched by packaging/fetch_ffmpeg.py), here or in
    the main checkout, or where TRACEDOWN_SHIPPED_FFMPEG says; None when it isn't here."""
    if os.environ.get("TRACEDOWN_SHIPPED_FFMPEG"):
        return Path(os.environ["TRACEDOWN_SHIPPED_FFMPEG"])
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    root = Path(__file__).resolve().parent.parent
    bases = [root]
    common = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True)
    if common.returncode == 0 and common.stdout.strip():
        bases.append(Path(common.stdout.strip()).parent)
    return next((base / "bin" / name for base in bases if (base / "bin" / name).is_file()), None)


@pytest.fixture(params=["default", "shipped"])
def real_ffmpeg(request, monkeypatch) -> str:
    """The test runs on the ffmpeg found as usual, and again on the one the app ships.
    Gives the path of the ffmpeg in use."""
    if request.param == "shipped":
        shipped = _shipped_ffmpeg()
        if shipped is None:
            pytest.skip("the ffmpeg the app ships (bin/ffmpeg) isn't here")
        monkeypatch.setattr(tools, "ffmpeg_path", lambda: str(shipped))
        monkeypatch.setattr(export, "ffmpeg_path", lambda: str(shipped))
    return export.ffmpeg_path()
