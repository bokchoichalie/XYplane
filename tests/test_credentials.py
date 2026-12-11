import ctypes
import sys

import pytest

from xyplane import credentials

URL = "https://example.org/v1"


class FakeAdvapi:
    """Stands in for advapi32 so the real Credential Manager is never touched."""

    def __init__(self):
        self.store = {}
        self.fail = False
        self.freed = 0
        self._alive = []

    def CredWriteW(self, ref, flags):
        if self.fail:
            return 0
        cred = ref._obj
        assert cred.Type == credentials.CRED_TYPE_GENERIC and cred.Persist == credentials.CRED_PERSIST_LOCAL_MACHINE
        self.store[cred.TargetName] = (cred.UserName, ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize))
        return 1

    def CredReadW(self, target, kind, flags, out):
        if self.fail or target not in self.store:
            return 0
        user, blob = self.store[target]
        buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        cred = credentials.CREDENTIALW()
        cred.UserName = user
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
        self._alive.append((buffer, cred))
        out._obj.contents = cred
        return 1

    def CredDeleteW(self, target, kind, flags):
        if self.fail:
            ctypes.set_last_error(5)
            return 0
        if target not in self.store:
            ctypes.set_last_error(credentials.ERROR_NOT_FOUND)
            return 0
        del self.store[target]
        return 1

    def CredFree(self, pointer):
        self.freed += 1


@pytest.fixture
def api(monkeypatch):
    fake = FakeAdvapi()
    monkeypatch.setattr(credentials, "_load", lambda: fake)
    return fake


def test_save_load_and_forget_round_trip(api):
    assert credentials.available()
    assert credentials.save("OpenAI compatible", URL, "sk-ключ-secret")
    assert list(api.store) == ["XYplane/assistant/OpenAI compatible"]
    assert credentials.load("OpenAI compatible", URL) == "sk-ключ-secret"
    assert api.freed == 1
    assert credentials.save("OpenAI compatible", URL, "replacement")
    assert credentials.load("OpenAI compatible", URL) == "replacement"
    assert credentials.forget("OpenAI compatible")
    assert not api.store and credentials.load("OpenAI compatible", URL) == ""


def test_a_key_is_only_returned_for_the_url_it_was_saved_for(api):
    credentials.save("OpenAI compatible", URL, "secret")
    assert credentials.load("OpenAI compatible", "https://other.example/v1") == ""
    assert credentials.load("Google", URL) == ""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows last-error code")
def test_forgetting_a_missing_key_succeeds(api):
    assert credentials.forget("Google")


def test_failures_return_plain_values_without_the_key(api):
    api.fail = True
    assert not credentials.save("Google", URL, "secret")
    assert credentials.load("Google", URL) == ""
    assert not credentials.forget("Google")


def test_exceptions_are_swallowed(monkeypatch):
    def broken():
        raise OSError("secret in message")

    monkeypatch.setattr(credentials, "_load", broken)
    assert not credentials.available()
    assert not credentials.save("Google", URL, "secret")
    assert credentials.load("Google", URL) == ""
    assert not credentials.forget("Google")


def test_without_windows_nothing_is_stored(monkeypatch):
    monkeypatch.setattr(credentials, "_load", lambda: None)
    assert not credentials.available()
    assert not credentials.save("Google", URL, "secret")
    assert credentials.load("Google", URL) == "" and not credentials.forget("Google")
