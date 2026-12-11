import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from xyplane import credentials
from xyplane.ui import assistant, board, graph, sheet
from xyplane.ui.mainwindow import MainWindow
from xyplane.ui.settings_dialog import SettingsDialog

SECRET = "sk-settings-secret"


class FakeCredentials:
    """In-memory stand-in for xyplane.credentials; the real Credential Manager is never touched."""

    def __init__(self):
        self.store = {}
        self.usable = True
        self.calls = []

    def available(self):
        return self.usable

    def save(self, provider, url, key):
        self.calls.append(("save", provider))
        if self.usable:
            self.store[provider] = (url, key)
        return self.usable

    def load(self, provider, url):
        saved = self.store.get(provider)
        return saved[1] if self.usable and saved and saved[0] == url else ""

    def forget(self, provider):
        self.calls.append(("forget", provider))
        self.store.pop(provider, None)
        return self.usable


@pytest.fixture
def vault(monkeypatch):
    fake = FakeCredentials()
    for name in ("available", "save", "load", "forget"):
        monkeypatch.setattr(credentials, name, getattr(fake, name))
    return fake


@pytest.fixture
def window(tmp_path, monkeypatch, vault):
    app = QApplication.instance() or QApplication([])
    ini = str(tmp_path / "assistant.ini")
    monkeypatch.setattr(assistant, "QSettings", lambda *_: QSettings(ini, QSettings.IniFormat))
    w = MainWindow()
    for module in (graph, sheet, board, assistant):
        module.install(w)
    yield w
    w.setWindowModified(False)
    w.close()
    app.processEvents()


def _apply(window, remember, key=SECRET):
    dialog = SettingsDialog(window)
    dialog.provider.setCurrentText("Google")
    dialog.model.setText("gemini-2.5-flash")
    dialog.key.setText(key)
    dialog.remember.setChecked(remember)
    dialog._mark_assistant_dirty()
    dialog.accept()
    dialog.deleteLater()
    return dialog


def test_remember_on_saves_key(window, vault):
    dialog = _apply(window, True)
    assert dialog.result() == SettingsDialog.Accepted
    assert ("save", "Google") in vault.calls
    assert vault.store["Google"][1] == SECRET
    assert window._assistant.content.remember is True


def test_remember_off_forgets_key(window, vault):
    vault.store["Google"] = ("https://x", "old")
    _apply(window, False)
    assert ("forget", "Google") in vault.calls and "Google" not in vault.store
    assert not any(call[0] == "save" for call in vault.calls)
    assert window._assistant.content.remember is False


def test_remember_starts_from_pref(window):
    chat = window._assistant.content
    chat.prefs.setValue("remember_key", False)
    chat.remember = False
    assert not SettingsDialog(window).remember.isChecked()


def test_forget_key_button_clears_stored_key(window, vault):
    chat = window._assistant.content
    chat.configure("Google", "m", chat.profile("Google")[1], SECRET, True, True)
    dialog = SettingsDialog(window)
    dialog.provider.setCurrentText("Google")
    assert dialog.key.text() == SECRET
    dialog.forget_button.click()
    assert "Google" not in vault.store and not dialog.key.text()
    assert ("Google", chat.profile("Google")[1]) not in chat.keys
    dialog.deleteLater()


def test_unavailable_store_shows_note(window, vault):
    vault.usable = False
    dialog = _apply(window, True)
    assert dialog.result() == SettingsDialog.Accepted
    assert window._assistant.content.key_store_failed
    shown = SettingsDialog(window)
    assert shown.key_note.text() == assistant.UNAVAILABLE_NOTE
    shown.deleteLater()


def test_local_provider_hides_every_key_row(window):
    dialog = SettingsDialog(window)
    dialog.provider.setCurrentText("Google")
    assert not dialog.key_note.isHidden() and not dialog.key.isHidden()
    dialog.provider.setCurrentText("Local")
    assert dialog.key_note.isHidden() and dialog.key.isHidden() and dialog.remember_row.isHidden()
    dialog.provider.setCurrentText("Google")
    assert not dialog.key_note.isHidden()
    dialog.deleteLater()


def test_missing_key_message_matches_the_popover(window):
    dialog = SettingsDialog(window)
    dialog.provider.setCurrentText("Google")
    dialog.model.setText("gemini-2.5-flash")
    dialog.key.setText("")
    dialog._mark_assistant_dirty()
    dialog.accept()
    assert dialog.assistant_hint.text() == "Enter a model and the API key."
    assert dialog.result() != SettingsDialog.Accepted
    dialog.deleteLater()


def test_key_never_written_to_settings(window, tmp_path):
    _apply(window, True)
    chat = window._assistant.content
    chat.prefs.sync()
    for name in os.listdir(tmp_path):
        path = tmp_path / name
        if path.is_file():
            assert SECRET.encode() not in path.read_bytes()
    assert all(SECRET not in str(chat.prefs.value(k)) for k in chat.prefs.allKeys())
