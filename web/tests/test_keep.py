"""The recovery backups go to the page, which keeps them between visits, and come back from it."""

import os

import pytest

from xyweb import automation, boot
from xyweb.keep import KeptFolder


@pytest.fixture
def themed(themed):
    hooks = list(themed.gui.idle_hooks)
    yield themed
    themed.gui.idle_hooks[:] = hooks


class Page:
    def __init__(self):
        self.kept = []

    def post(self, message):
        self.kept.append(message)

    def post_bytes(self, message, data):
        self.kept.append({**message, "bytes": bytes(data)})


def test_a_new_or_changed_file_goes_to_the_page_once(tmp_path):
    page = Page()
    folder = KeptFolder(page, tmp_path)
    (tmp_path / "session-1-a.xyp").write_bytes(b"one")
    folder.sync()
    folder.sync()
    assert [(m["t"], m["name"], m["bytes"]) for m in page.kept] == [("keep", "session-1-a.xyp", b"one")]
    assert page.kept[0]["at"] == pytest.approx((tmp_path / "session-1-a.xyp").stat().st_mtime, abs=1e-3)
    (tmp_path / "session-1-a.xyp").write_bytes(b"three")
    folder.sync()
    assert page.kept[-1]["bytes"] == b"three" and len(page.kept) == 2


def test_a_file_in_work_stays_and_a_folder_that_is_not_there_is_empty(tmp_path):
    page = Page()
    folder = KeptFolder(page, tmp_path / "recovery")
    folder.sync()
    (tmp_path / "recovery").mkdir()
    (tmp_path / "recovery" / "session-1-a.xyp.tmp").write_bytes(b"half")
    folder.sync()
    assert page.kept == []


def test_a_deleted_file_goes_from_the_page_too(tmp_path):
    page = Page()
    folder = KeptFolder(page, tmp_path)
    (tmp_path / "session-1-a.json").write_text("{}", encoding="utf-8")
    folder.sync()
    (tmp_path / "session-1-a.json").unlink()
    folder.sync()
    assert page.kept[-1] == {"t": "keep", "name": "session-1-a.json"}


def test_kept_files_come_back_with_their_time_and_are_not_sent_again(tmp_path):
    staging, target = tmp_path / "kept", tmp_path / "recovery"
    staging.mkdir()
    (staging / "session-1-a.xyp").write_bytes(b"data")
    page = Page()
    folder = KeptFolder(page, target)
    folder.restore(str(staging), [{"name": "session-1-a.xyp", "at": 1_700_000_000.5}])
    assert (target / "session-1-a.xyp").read_bytes() == b"data"
    assert (target / "session-1-a.xyp").stat().st_mtime == pytest.approx(1_700_000_000.5, abs=1e-3)
    assert os.listdir(staging) == []
    folder.sync()
    assert page.kept == []


def test_unsaved_work_is_offered_at_the_next_visit(themed, tmp_path, monkeypatch):
    from xyplane import recovery, xypfile
    from xyplane.app import build_window
    from xyplane.ui import mainwindow

    first = tmp_path / "first"
    monkeypatch.setenv("LOCALAPPDATA", str(first))
    page = Page()
    boot._keep_backups(themed.gui, page, (), "")
    window = build_window(autostart_mcp=False)
    window.show()
    window.start_autosave()
    automation.call("add_data", {"name": "Kept", "columns": {"A": [1, 2], "B": [3, 4]}})
    themed.advance(mainwindow.BACKUP_DELAY_MS + 100)
    sent = {m["name"]: m for m in page.kept}
    assert sorted(name.split(".", 1)[1] for name in sent) == ["json", "xyp"]

    # The next visit: the page gives the files back, and the application finds a backup to ask about.
    staging, second = tmp_path / "kept", tmp_path / "second"
    staging.mkdir()
    for name, message in sent.items():
        (staging / name).write_bytes(message["bytes"])
    monkeypatch.setenv("LOCALAPPDATA", str(second))
    again = Page()
    boot._keep_backups(themed.gui, again, [{"name": m["name"], "at": m["at"]} for m in sent.values()], str(staging))
    entries = recovery.pending_backups()
    assert [e.title for e in entries] == ["Untitled"]
    assert any(node.name == "Kept" for node in mainwindow.iter_nodes(xypfile.load(entries[0].xyp_path).root))

    # The application recovers the project and deletes that backup: the page drops its copy, and the
    # recovered work, which is unsaved, has a backup of its own at once.
    assert window.recover_backup(entries[0])
    themed.pump()
    assert sorted(m["name"] for m in again.kept if "bytes" not in m) == sorted(sent)
    fresh = [m["name"] for m in again.kept if "bytes" in m]
    assert sorted(name.split(".", 1)[1] for name in fresh) == ["json", "xyp"]
    assert [e.title for e in recovery.pending_backups()] == ["Untitled"]
