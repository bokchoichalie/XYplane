"""The color panel in a page: the eyedropper of the browser."""

from PySide6._widget import GUI
from xyplane.ui import eyedropper
from xyplane.ui.color_picker import ColorPalette
from xyweb import patches


def test_the_color_panel_uses_the_eyedropper_of_the_browser(themed, monkeypatch):
    for name in ("available", "start"):
        monkeypatch.setattr(eyedropper, name, getattr(eyedropper, name))
    answers = {"probe": True, "color": "#12AB34"}

    def request(kind, probe=False):
        assert kind == "pick-color"
        return answers["probe" if probe else "color"]

    monkeypatch.setattr(GUI, "request", request)
    patches.use_browser_eyedropper()
    palette = ColorPalette()
    picked = []
    palette.picked.connect(picked.append)
    palette.eyedropper.click()
    answers["color"] = ""
    palette.eyedropper.click()
    assert picked == ["#12AB34"] and palette.color() == "#12AB34"

    answers["probe"] = False
    patches.use_browser_eyedropper()
    assert ColorPalette().eyedropper is None
