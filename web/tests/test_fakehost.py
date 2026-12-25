"""FakeHost: the screen model, the event clock, request replies, and rendering through the real Qt."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "web" / "tools"
PY = ROOT / "web" / "py"
if str(TOOLS) not in sys.path:
    sys.path.append(str(TOOLS))

from fakehost import FakeHost, Idle  # noqa: E402

UI_FONT = '12px "Segoe UI Variable Text", "Segoe UI", sans-serif'


@pytest.fixture
def host():
    h = FakeHost(server=False)
    yield h
    h.close()


@pytest.fixture(scope="module")
def qt():
    h = FakeHost(400, 300)
    yield h
    h.close()


def rec(wid, p=0, g=(0, 0, 100, 100), **kw):
    return {"id": wid, "p": p, "g": list(g), **kw}


# ----------------------------------------------------------------------------------------- screen model

def test_ui_messages_build_the_screen(host):
    host.post({"t": "ui", "w": [rec(1, win={"type": "main"}, ch=[2]), rec(2, p=1, g=(5, 6, 20, 30))],
               "paint": [{"id": 2, "w": 20, "h": 30, "ops": [["R", 0, 0, 5, 5]]}]})
    s = host.screen()
    assert s["roots"] == [1]
    assert s["widgets"]["2"]["g"] == [5, 6, 20, 30]
    assert s["widgets"]["2"]["ops"] == [["R", 0, 0, 5, 5]]
    assert (s["widgets"]["2"]["pw"], s["widgets"]["2"]["ph"]) == (20, 30)
    assert s["widgets"]["1"]["vis"] is True and s["widgets"]["1"]["kind"] == "box"


def test_a_new_record_keeps_the_display_list_and_null_removes_it(host):
    host.post({"t": "ui", "w": [rec(1)], "paint": [{"id": 1, "w": 10, "h": 10, "ops": [["R", 0, 0, 1, 1]]}]})
    host.post({"t": "ui", "w": [rec(1, g=(3, 3, 50, 50))]})
    assert host.screen()["widgets"]["1"]["ops"] == [["R", 0, 0, 1, 1]]
    host.post({"t": "ui", "paint": [{"id": 1, "w": 10, "h": 10, "ops": None}]})
    assert host.screen()["widgets"]["1"]["ops"] is None


def test_rm_removes_widgets_and_roots(host):
    host.post({"t": "ui", "w": [rec(1), rec(2)]})
    assert host.screen()["roots"] == [1, 2]
    host.post({"t": "ui", "rm": [1]})
    s = host.screen()
    assert s["roots"] == [2] and "1" not in s["widgets"]


def test_roots_command_orders_and_appends_unlisted(host):
    host.post({"t": "ui", "w": [rec(1), rec(2), rec(3)]})
    host.post({"t": "ui", "cmds": [{"c": "roots", "ids": [3, 1]}]})
    assert host.screen()["roots"] == [3, 1, 2]


def test_commands_and_images_are_recorded(host):
    host.post({"t": "ui", "cmds": [{"c": "title", "text": "XY"}, {"c": "cursor", "css": "wait"},
                                   {"c": "image", "key": "k", "mime": "image/svg+xml", "text": "<svg/>"}]})
    assert host.title == "XY"
    assert [c["c"] for c in host.commands] == ["title", "cursor", "image"]
    assert host.images["k"]["text"] == "<svg/>"
    host.post({"t": "log", "level": "info", "text": "x"})
    assert host.messages[-1]["t"] == "log"


def test_find_matches_fields(host):
    host.post({"t": "ui", "w": [rec(1, win={"type": "main"}), rec(2, p=1, kind="input", text="a")]})
    assert [r["id"] for r in host.find(kind="input")] == [2]
    assert [r["id"] for r in host.find(p=lambda v: v == 0)] == [1]


# ----------------------------------------------------------------------------------------- events and clock

def test_wait_event_returns_queued_events_and_advances_the_clock(host):
    host.push({"e": "a"})
    t0 = host.now()
    assert host.wait_event(100) == {"e": "a"}
    assert host.now() == t0 + 1


def test_wait_event_timeout_advances_the_clock(host):
    t0 = host.now()
    assert host.wait_event(250) is None
    assert host.now() == t0 + 250
    assert host.wait_event(0) is None


def test_wait_forever_raises_idle_unless_on_idle_pushes(host):
    with pytest.raises(Idle):
        host.wait_event(-1)
    calls = []

    def on_idle(h):
        calls.append(1)
        h.push({"e": "late"})

    host.on_idle = on_idle
    assert host.wait_event(-1) == {"e": "late"}
    host.on_idle = lambda h: None
    with pytest.raises(Idle):
        host.wait_event(-1)
    assert calls == [1]


def test_on_idle_is_not_called_when_an_event_is_queued(host):
    host.on_idle = lambda h: pytest.fail("called")
    host.push({"e": "x"})
    assert host.wait_event(-1) == {"e": "x"}


# ----------------------------------------------------------------------------------------- requests

def test_default_replies_go_to_the_front(host):
    host.push({"e": "other"})
    host.post({"t": "req", "rid": 7, "kind": "clipboard-text"})
    assert host.wait_event(0) == {"e": "reply", "rid": 7, "result": ""}
    assert host.wait_event(0) == {"e": "other"}
    host.post({"t": "req", "rid": 8, "kind": "open-file", "title": "t", "accept": [], "multiple": False})
    host.post({"t": "req", "rid": 9, "kind": "save-file"})
    assert host.wait_event(0)["result"] is None
    assert host.wait_event(0)["result"] is None


def test_write_handle_replies_true_and_keeps_the_bytes(host):
    host.post_bytes({"t": "req", "rid": 3, "kind": "write-handle", "handle": 5}, b"abc")
    assert host.wait_event(0) == {"e": "reply", "rid": 3, "result": True}
    assert host.writes == [(5, b"abc")]


def test_post_bytes_attaches_to_the_last_command(host):
    host.post_bytes({"t": "ui", "cmds": [{"c": "title", "text": "a"}, {"c": "download", "name": "f"}]}, b"xy")
    assert host.commands[-1]["bytes"] == b"xy"


def test_on_request_overrides_and_can_fall_back(host):
    host.on_request = lambda kind, msg: ["Z"] if kind == "fonts" else NotImplemented
    host.post({"t": "req", "rid": 1, "kind": "fonts", "candidates": ["A"]})
    assert host.wait_event(0)["result"] == ["Z"]
    host.post({"t": "req", "rid": 2, "kind": "clipboard-text"})
    assert host.wait_event(0)["result"] == ""


def test_fonts_reply_asks_the_server(qt):
    qt.post({"t": "req", "rid": 1, "kind": "fonts", "candidates": ["Arial", "No Such Family 12345"]})
    result = qt.wait_event(0)["result"]
    assert "No Such Family 12345" not in result
    assert isinstance(result, list)


def test_registered_files_are_read_by_url(host):
    entry = host.register_file("a.csv", b"1,2\n")
    assert host.read_url(entry["url"]) == b"1,2\n"
    assert entry["size"] == 4


# ----------------------------------------------------------------------------------------- measuring

def test_measure_without_a_server_is_deterministic(host):
    adv, asc, desc = host.measure_text('12px "Segoe UI"', "abcd")
    assert adv == pytest.approx(0.55 * 12 * 4)
    assert (asc, desc) == (pytest.approx(9.6), pytest.approx(2.4))
    with pytest.raises(RuntimeError):
        host.screenshot("unused.png")


def test_measure_with_the_server(qt):
    a = qt.measure_text(UI_FONT, "Hello")
    b = qt.measure_text(UI_FONT, "Hello, wider world")
    assert b[0] > a[0] > 0
    assert a[1] > a[2] > 0
    big = qt.measure_text(UI_FONT.replace("12px", "24px"), "Hello")
    assert big[0] > a[0] * 1.5
    assert qt.measure_text(UI_FONT, "") [0] == 0
    many = qt.measure_many(UI_FONT, ["Hello", "x", "Hello, wider world"])
    assert many[0] == a and many[2] == b


# ----------------------------------------------------------------------------------------- rendering

def color_at(host, path, x, y):
    return host.pixel(path, x, y)


def near(c, rgb, tol=3):
    return all(abs(a - b) <= tol for a, b in zip(c[:3], rgb)) and c[3] == 255


def test_render_ops_children_and_clipping(qt, tmp_path):
    qt.post({"t": "ui", "w": [
        rec(1, g=(0, 0, 200, 100), win={"type": "main"}, ch=[2, 3]),
        rec(2, p=1, g=(150, 20, 40, 40)),
        rec(3, p=1, g=(100, 60, 30, 30), op=0.5),
    ], "paint": [
        {"id": 1, "w": 200, "h": 100, "ops": [
            ["FR", 0, 0, 200, 100, "#FFFFFF"],
            ["p", 0], ["b", "#FF0000"], ["R", 10, 10, 30, 30],
            ["p", ["#0000FF", 3, 0, 0, 2, 0, 0, 0]], ["L", 60, 50, 120, 50],
            ["f", '700 20px "Segoe UI", sans-serif', 0, 0], ["p", ["#000000", 1, 1, 1, 2, 0, 0, 0]],
            ["t", 10, 90, "HHHH"],
        ]},
        {"id": 2, "w": 40, "h": 40, "ops": [["FR", 0, 0, 80, 80, "#00FF00"]]},
        {"id": 3, "w": 30, "h": 30, "ops": [["FR", 0, 0, 30, 30, "#FF0000"]]},
    ]})
    path = qt.screenshot(tmp_path / "a.png")
    assert near(qt.pixel(path, 20, 20), (255, 0, 0))
    assert near(qt.pixel(path, 90, 50), (0, 0, 255))
    assert near(qt.pixel(path, 170, 40), (0, 255, 0))
    assert near(qt.pixel(path, 195, 40), (255, 255, 255))
    assert near(qt.pixel(path, 110, 70), (255, 128, 128), 4)
    assert near(qt.pixel(path, 300, 250), (0xE9, 0xEE, 0xF5))
    assert qt.diff_count(path, (10, 70, 60, 24), (255, 255, 255, 255)) > 50


def test_render_scale_two_doubles_the_image(qt, tmp_path):
    qt.post({"t": "ui", "w": [rec(1, g=(0, 0, 50, 50), win={"type": "main"})],
             "paint": [{"id": 1, "w": 50, "h": 50, "ops": [["FR", 10, 10, 10, 10, "#FF0000"]]}]})
    path = qt.screenshot(tmp_path / "b.png", scale=2)
    assert qt._call({"op": "size", "path": path}) == [800, 600]
    assert near(qt.pixel(path, 30, 30), (255, 0, 0))
    assert near(qt.pixel(path, 38, 38), (255, 0, 0))
    assert not near(qt.pixel(path, 44, 44), (255, 0, 0))


def test_render_dialog_frame_and_modal_dim(qt, tmp_path):
    qt.post({"t": "ui", "rm": [1, 2, 3], "w": [
        rec(10, g=(0, 0, 400, 300), win={"type": "main"}),
        rec(11, g=(100, 100, 200, 100), win={"type": "dialog", "title": "Hi", "modal": True}),
    ]})
    path = qt.screenshot(tmp_path / "c.png")
    # bg #E9EEF5 under the dim rgba(11,34,66,.18)
    assert near(qt.pixel(path, 10, 10), (193, 201, 213), 3)
    assert near(qt.pixel(path, 200, 150), (0xF8, 0xFA, 0xFD))
    assert near(qt.pixel(path, 99, 150), (0xCB, 0xD8, 0xE6))
    assert near(qt.pixel(path, 250, 80), (0xF8, 0xFA, 0xFD))
    assert qt.diff_count(path, (110, 70, 40, 24), (0xF8, 0xFA, 0xFD, 255)) > 5


def test_render_native_controls_draw_text(qt, tmp_path):
    qt.post({"t": "ui", "rm": [10, 11], "w": [
        rec(20, g=(0, 0, 400, 300), win={"type": "main"}, ch=[21, 22, 23]),
        rec(21, p=20, g=(10, 10, 150, 24), kind="input", text="secret", pw=True, font=UI_FONT, color="#000000",
            pad=[4, 2, 4, 2], align="left"),
        rec(22, p=20, g=(10, 50, 150, 24), kind="input", text="", ph="Type here", phcolor="#FF0000", font=UI_FONT,
            pad=[4, 2, 4, 2], align="left"),
        rec(23, p=20, g=(10, 90, 150, 60), kind="html", html="<table><tr><td>One</td><td>Two</td></tr></table>",
            font=UI_FONT, color="#000000", pad=[2, 2, 2, 2]),
    ], "paint": [{"id": 20, "w": 400, "h": 300, "ops": [["FR", 0, 0, 400, 300, "#FFFFFF"]]}]})
    path = qt.screenshot(tmp_path / "d.png")
    white = (255, 255, 255, 255)
    assert qt.diff_count(path, (10, 10, 150, 24), white) > 20
    assert qt.diff_count(path, (10, 50, 150, 24), white) > 20
    assert qt.diff_count(path, (10, 90, 150, 60), white) > 20
    assert qt.diff_count(path, (200, 10, 150, 100), white) == 0


def test_render_nested_lists_images_clips_and_hatches(qt, tmp_path):
    svg = tmp_path / "sq.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" '
                   'fill="#FF00FF"/></svg>')
    missing = str(tmp_path / "none.png")
    nested = [["fill", "#00FF00"], ["p", 0], ["b", "#0000FF"], ["R", 0, 0, 5, 5]]
    ops = [
        ["FR", 0, 0, 200, 100, "#FFFFFF"],
        ["N", nested, 10, 10, 0, 0, 10, 10, 10, 10, 20, 20, 0],
        ["N", nested, 10, 10, 0, 0, 10, 10, 50, 10, 20, 20, 1],
        ["I", str(svg), 0, 0, 0, 0, 100, 10, 20, 20],
        ["I", missing, 0, 0, 0, 0, 130, 10, 20, 20],
        ["s"], ["cr", 0, 10, 50, 20, 20], ["FR", 0, 40, 200, 60, "#FF0000"], ["r"],
        ["FR", 100, 50, 20, 20, ["h", 9, "#000000", ""]],
        ["FR", 150, 50, 40, 40, ["g", 0, 150, 0, 190, 0, 0, 0, [0, "#000000", 1, "#FFFFFF"]]],
    ]
    qt.post({"t": "ui", "rm": [30], "w": [rec(40, g=(0, 0, 200, 100), win={"type": "main"})],
             "paint": [{"id": 40, "w": 200, "h": 100, "ops": ops}]})
    path = qt.screenshot(tmp_path / "f.png")
    assert near(qt.pixel(path, 12, 12), (0, 0, 255))
    assert near(qt.pixel(path, 25, 25), (0, 255, 0))
    assert near(qt.pixel(path, 52, 12), (0, 0, 255))
    assert near(qt.pixel(path, 65, 25), (0, 255, 0))
    assert near(qt.pixel(path, 110, 20), (255, 0, 255))
    assert near(qt.pixel(path, 135, 20), (255, 255, 255))
    assert near(qt.pixel(path, 15, 60), (255, 0, 0))
    assert near(qt.pixel(path, 40, 60), (255, 255, 255))
    assert qt.diff_count(path, (100, 50, 20, 20), (255, 255, 255, 255)) > 20
    left, right = qt.pixel(path, 152, 70), qt.pixel(path, 188, 70)
    assert left[0] < 40 and right[0] > 215


# ----------------------------------------------------------------------------------------- the stand-in painter

PAINT_SCRIPT = r"""
import json, sys
sys.path.insert(0, %(tools)r)
sys.path.insert(0, %(py)r)
import fakehost
host = fakehost.FakeHost(server=False)
import PySide6._paint as P
from PySide6._base import Qt
P.set_text_measurer(lambda css, text: host.measure_text(css, text))
pm = P.QPixmap(200, 100)
pm.fill(P.QColor("#FFFFFF"))
p = P.QPainter(pm)
p.setPen(Qt.NoPen)
p.setBrush(P.QColor("#FF0000"))
p.drawRect(P.QRectF(10, 10, 30, 30))
p.setBrush(P.QColor("#0000FF"))
p.drawRoundedRect(P.QRectF(50, 10, 40, 30), 8, 8)
g = P.QLinearGradient(100, 0, 100, 100)
g.setColorAt(0, P.QColor("#000000"))
g.setColorAt(1, P.QColor("#FFFFFF"))
p.setBrush(P.QBrush(g))
p.drawRect(P.QRectF(100, 0, 100, 100))
font = P.QFont("Segoe UI")
font.setPixelSize(20)
font.setBold(True)
p.setFont(font)
p.setPen(P.QColor("#008000"))
p.drawText(P.QPointF(10, 90), "HHHH")
p.end()
print(json.dumps(pm._paint_ops()))
"""


def test_ops_of_the_standin_painter_render_through_qt(qt, tmp_path):
    script = PAINT_SCRIPT % {"tools": str(TOOLS), "py": str(PY)}
    env = {k: v for k, v in __import__("os").environ.items() if k != "PYTHONPATH"}
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode == 0, out.stderr
    ops = json.loads(out.stdout.strip().splitlines()[-1])
    qt.post({"t": "ui", "rm": [20, 21, 22, 23], "w": [rec(30, g=(0, 0, 200, 100), win={"type": "main"})],
             "paint": [{"id": 30, "w": 200, "h": 100, "ops": ops}]})
    path = qt.screenshot(tmp_path / "e.png")
    assert near(qt.pixel(path, 25, 25), (255, 0, 0))
    assert near(qt.pixel(path, 70, 25), (0, 0, 255))
    assert qt.pixel(path, 51, 11)[:3] == [255, 255, 255] or qt.pixel(path, 51, 11)[0] > 200
    top, bottom = qt.pixel(path, 150, 5), qt.pixel(path, 150, 95)
    assert top[0] < 40 and bottom[0] > 215
    assert qt.diff_count(path, (10, 70, 60, 24), (255, 255, 255, 255)) > 50
