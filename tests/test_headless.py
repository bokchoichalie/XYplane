import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from xyplane import filelock, headless, mcp_address, prefs, recovery
from xyplane.headless import HeadlessError, Session
from xyplane.ui import background
from xyplane.ui.commands import Command

ROOT = Path(__file__).resolve().parents[1]
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
DATA = {"t": [0, 1, 2, 3, 4], "v": [0.0, 1.5, 2.0, 2.5, 5.0], "w": [1, 2, 3, 4, 5]}


@pytest.fixture
def session():
    with Session() as s:
        yield s


def graph_session(session):
    book = session.add_book("Run", DATA, units={"t": "s"})
    graph = session.plot(book, "t", ["v", "w"], kind="line+symbol")
    return book, graph


def test_add_book_and_summary(session):
    book = session.add_book("Run", DATA, units={"t": "s"}, roles={"w": "YErr"})
    info = session.summary()["books"][0]
    assert info["id"] == book
    assert [(c["name"], c["unit"], c["role"], c["length"]) for c in info["sheets"][0]["columns"]] == [
        ("t", "s", "X", 5), ("v", "", "Y", 5), ("w", "", "YErr", 5)]


def test_plot_and_export_png(session, tmp_path):
    _, graph = graph_session(session)
    out = session.export(graph, tmp_path / "g.png", dpi=100)
    data = Path(out).read_bytes()
    assert data.startswith(PNG_SIGNATURE) and len(data) > 1000
    assert [s["y"] for s in session.summary()["graphs"][0]["series"]] == ["v", "w"]


def test_render_png_bytes(session):
    _, graph = graph_session(session)
    data = session.render_png(graph, dpi=72)
    assert data.startswith(PNG_SIGNATURE) and len(data) > 1000


def test_axis_and_title(session):
    _, graph = graph_session(session)
    session.set_axis(graph, "x", minimum=0, maximum=10, title="Time (s)")
    session.set_axis(graph, "y", log=True, minimum=0.1, maximum=100)
    session.set_title(graph, "Run 1")
    node = session.project.root.children[0].children[-1]
    layer = node.settings["layers"][0]
    assert layer["x_range"] == [0.0, 10.0] and layer["x_title"] == "Time (s)" and layer["y_scale"] == "log10"
    assert node.settings["annotations"][0]["text"] == "Run 1"
    session.set_title(graph, "")
    assert "annotations" not in node.settings
    with pytest.raises(HeadlessError, match="Invalid range"):
        session.set_axis(graph, "y", minimum=-1, maximum=5)
    with pytest.raises(HeadlessError, match="both minimum and maximum"):
        session.set_axis(graph, "x", minimum=1)
    assert session.render_png(graph, dpi=50).startswith(PNG_SIGNATURE)


def test_save_reopen_same_summary(session, tmp_path):
    graph_session(session)
    path = tmp_path / "p.xyp"
    session.save(path)
    before = session.summary()
    before["path"] = str(path)
    with Session(path) as again:
        assert again.summary() == before


def test_save_refuses_overwrite(session, tmp_path):
    graph_session(session)
    path = tmp_path / "p.xyp"
    session.save(path)
    with pytest.raises(HeadlessError, match="overwrite=True"):
        session.save(path)
    session.save(path, overwrite=True)
    assert (tmp_path / "p.xyp.bak").is_file()


def test_save_needs_path(session):
    with pytest.raises(HeadlessError, match="no path"):
        session.save()


def test_lock_conflict(tmp_path, monkeypatch):
    path = tmp_path / "p.xyp"
    with Session() as s:
        graph_session(s)
        s.save(path)
    # Another session id in a live process holds the lock.
    filelock.lock_path(path).write_text('{"pid": %d, "session_id": "other"}' % os.getpid(), encoding="utf-8")
    monkeypatch.setattr(recovery, "_pid_alive", lambda pid: True)
    with pytest.raises(HeadlessError, match="open in another XYplane"):
        Session(path)
    with Session() as s:
        graph_session(s)
        with pytest.raises(HeadlessError, match="open in another XYplane"):
            s.save(path, overwrite=True)


def test_close_releases_lock(tmp_path):
    path = tmp_path / "p.xyp"
    with Session() as s:
        s.add_book("B", DATA)
        s.save(path)
        assert filelock.lock_path(path).exists()
    assert not filelock.lock_path(path).exists()


def test_missing_names_list_choices(session):
    book = session.add_book("Run", DATA)
    with pytest.raises(HeadlessError) as e:
        session.plot(book, "t", "nope")
    assert "No column 'nope'" in str(e.value) and "Columns: t, v, w" in str(e.value)
    with pytest.raises(HeadlessError) as e:
        session.plot("Missing", "t", "v")
    assert "No book 'Missing'" in str(e.value) and "Run" in str(e.value)
    with pytest.raises(HeadlessError, match="Unknown kind 'pie'"):
        session.plot(book, "t", "v", kind="pie")
    with pytest.raises(HeadlessError, match="No graph"):
        session.export("x", "x.png")


def test_book_by_name_and_two_y_kind(session):
    session.add_book("Run", DATA)
    session.plot("Run", "t", ["v", "w"], kind="fill_between")
    with pytest.raises(HeadlessError, match="two Y columns"):
        session.plot("Run", "t", "v", kind="fill_between")


def test_import_csv(session, tmp_path):
    csv = tmp_path / "d.csv"
    csv.write_text("x,y\n1,2\n2,4\n3,9\n", encoding="utf-8")
    book = session.import_file(csv)
    graph = session.plot(book, "x", "y", kind="scatter")
    assert session.render_png(graph, dpi=50).startswith(PNG_SIGNATURE)
    with pytest.raises(HeadlessError, match="Unsupported"):
        session.import_file(tmp_path / "d.pdf")


def test_run_command_set_range_and_undo(session):
    _, graph = graph_session(session)
    node = session.project.root.children[0].children[-1]
    session.run("graph.set_range", item=graph, axis="x", minimum=1, maximum=3)
    assert node.settings["layers"][0]["x_range"] == [1.0, 3.0]
    session.run("edit.undo")
    assert "x_range" not in node.settings["layers"][0]


def test_run_command_errors(session):
    _, graph = graph_session(session)
    with pytest.raises(HeadlessError, match="Unknown command"):
        session.run("no.such")
    with pytest.raises(HeadlessError, match="Wrong arguments"):
        session.run("graph.set_range", item=graph, bogus=1)
    with pytest.raises(HeadlessError, match="Invalid axis range"):
        session.run("graph.set_range", item=graph, axis="x", minimum=5, maximum=1)


def test_command_with_dialog_does_not_hang(session):
    with pytest.raises(HeadlessError, match="needs a dialog"):
        session.run("help.about")


def test_hidden_window_does_not_start_the_mcp_server(session, tmp_path, monkeypatch):
    address = tmp_path / "mcp.json"
    monkeypatch.setattr(mcp_address, "address_path", lambda: address)
    monkeypatch.setattr(prefs, "mcp_autostart", lambda *args: True)
    window = session._main_window()
    for _ in range(3):
        QApplication.processEvents()
    assert window._assistant.content.mcp is None
    assert not address.exists()


def test_progress_dialog_is_not_rejected(session, monkeypatch):
    # A job that outlasts the delay shows its progress window, and the command must still finish.
    monkeypatch.setattr(background, "SHOW_AFTER_MS", 50)
    window = session._main_window()
    window.commands.register(Command("test.slow", "Slow", run=lambda: background.run_with_progress(
        window, "Working", lambda: (time.sleep(0.4), 7)[1])))
    assert session.run("test.slow") == 7


def test_export_refuses_to_replace_a_file(session, tmp_path):
    _, graph = graph_session(session)
    out = tmp_path / "g.png"
    session.export(graph, out, dpi=50)
    with pytest.raises(HeadlessError, match="overwrite=True"):
        session.export(graph, out, dpi=50)
    session.export(graph, out, dpi=50, overwrite=True)


def test_force_offscreen_keeps_the_user_values(monkeypatch):
    monkeypatch.setattr(headless, "_user_env", {})
    monkeypatch.setenv("QT_QPA_PLATFORM", "windows")
    monkeypatch.delenv("QT_QPA_FONTDIR", raising=False)
    original = headless.force_offscreen()
    assert os.environ["QT_QPA_PLATFORM"] == "offscreen"
    assert original == {"QT_QPA_PLATFORM": "windows", "QT_QPA_FONTDIR": None}
    assert headless.force_offscreen() == original


def test_help_names_the_frozen_program(monkeypatch):
    assert headless._build_parser().prog == "python -m xyplane"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert headless._build_parser().prog == "xyplane-cli"


def test_error_dialog_becomes_error(session, tmp_path):
    session.add_book("B", DATA)
    session._main_window()
    with pytest.raises(HeadlessError, match="Could not"):
        session._window.show_error("Could not do it.", "Why.")


# Command line

def run_cli(*args, cwd=None):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    return subprocess.run([sys.executable, "-m", "xyplane", "--background", *args], cwd=cwd or ROOT, env=env,
                          capture_output=True, text=True, timeout=120)


JOB = textwrap.dedent("""
    import sys
    book = xy.add_book("Run", {"t": [0, 1, 2, 3], "v": [0, 1, 4, 9]})
    xy.plot(book, "t", "v", kind="line+symbol")
    assert __name__ == "__main__"
    assert sys.argv[1:] == ["a", "b"], sys.argv
    assert project is xy.project
""")


def test_cli_script_save_export(tmp_path):
    job = tmp_path / "job.py"
    job.write_text(JOB, encoding="utf-8")
    done = run_cli("--python", str(job), "--save", str(tmp_path / "o.xyp"), "--export", str(tmp_path / "o.png"),
                   "--", "a", "b")
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "o.xyp").is_file()
    assert (tmp_path / "o.png").read_bytes().startswith(PNG_SIGNATURE)
    again = run_cli(str(tmp_path / "o.xyp"), "--export", str(tmp_path / "again.png"))
    assert again.returncode == 0, again.stderr
    assert (tmp_path / "again.png").is_file()


def test_cli_data_file(tmp_path):
    csv = tmp_path / "d.csv"
    csv.write_text("x,y\n1,2\n2,4\n", encoding="utf-8")
    job = tmp_path / "job.py"
    job.write_text('xy.plot(xy.summary()["books"][0]["id"], "x", "y")\n', encoding="utf-8")
    done = run_cli(str(csv), "--python", str(job), "--export", str(tmp_path / "o.png"))
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "o.png").is_file()


def test_cli_overwrite_and_no_graph(tmp_path):
    out = tmp_path / "o.xyp"
    first = run_cli("--save", str(out))
    assert first.returncode == 0, first.stderr
    again = run_cli("--save", str(out))
    assert again.returncode == 1 and "overwrite" in again.stderr
    assert run_cli("--save", str(out), "--overwrite").returncode == 0
    png = tmp_path / "o.png"
    job = tmp_path / "job.py"
    job.write_text('xy.plot(xy.add_book("B", {"x": [1, 2], "y": [3, 4]}), "x", "y")\n', encoding="utf-8")
    assert run_cli("--python", str(job), "--export", str(png)).returncode == 0
    refused = run_cli("--python", str(job), "--export", str(png))
    assert refused.returncode == 1 and "overwrite" in refused.stderr
    assert run_cli("--python", str(job), "--export", str(png), "--overwrite").returncode == 0
    png.unlink()
    nothing = run_cli("--export", str(tmp_path / "o.png"))
    assert nothing.returncode == 1 and "no graph" in nothing.stderr


def test_cli_script_errors(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    failed = run_cli("--python", str(bad))
    assert failed.returncode == 1 and "Traceback" in failed.stderr and "boom" in failed.stderr
    soft = tmp_path / "soft.py"
    soft.write_text("xy.plot('none', 'a', 'b')\n", encoding="utf-8")
    failed = run_cli("--python", str(soft))
    assert failed.returncode == 1 and failed.stderr.startswith("error: No book")
    assert "Traceback" not in failed.stderr


def test_cli_argument_errors(tmp_path):
    assert run_cli("--python", str(tmp_path / "missing.py")).returncode == 2
    assert run_cli("--bogus").returncode == 2
    assert run_cli("data.pdf").returncode == 2
    assert run_cli("--export", "out.gif").returncode == 2


def test_cli_missing_project_is_error(tmp_path):
    done = run_cli(str(tmp_path / "none.xyp"))
    assert done.returncode == 1 and "File not found" in done.stderr


def test_cli_help():
    done = subprocess.run([sys.executable, "-m", "xyplane", "--help"], cwd=ROOT, capture_output=True, text=True,
                          env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), timeout=120)
    assert done.returncode == 0 and "--background" in done.stdout
