"""Assistant API keys in the Windows Credential Manager.

A key never goes to a log, a file or QSettings. Every failure returns a plain value so no exception text can
carry the key. The base URL is stored as the credential user name, so a key is only returned for the host it was
saved for."""

import ctypes
import sys
from ctypes import wintypes

TARGET_PREFIX = "XYplane/assistant/"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class CREDENTIALW(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]


_api = None


def _load():
    """The advapi32 functions, or None when this is not Windows. Tests replace this function."""
    global _api
    if _api is None and sys.platform == "win32":
        dll = ctypes.WinDLL("advapi32", use_last_error=True)
        dll.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
        dll.CredWriteW.restype = wintypes.BOOL
        dll.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.POINTER(ctypes.POINTER(CREDENTIALW))]
        dll.CredReadW.restype = wintypes.BOOL
        dll.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        dll.CredDeleteW.restype = wintypes.BOOL
        dll.CredFree.argtypes = [ctypes.c_void_p]
        dll.CredFree.restype = None
        _api = dll
    return _api


def _target(provider):
    return TARGET_PREFIX + provider


def available():
    try:
        return _load() is not None
    except Exception:
        return False


def save(provider, url, key):
    """Store the key. False means the caller must keep it in memory only."""
    try:
        api = _load()
        if api is None:
            return False
        blob = key.encode("utf-16-le")
        buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        try:
            cred = CREDENTIALW()
            cred.Type = CRED_TYPE_GENERIC
            cred.TargetName = _target(provider)
            cred.UserName = url
            cred.CredentialBlobSize = len(blob)
            cred.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
            cred.Persist = CRED_PERSIST_LOCAL_MACHINE
            return bool(api.CredWriteW(ctypes.byref(cred), 0))
        finally:
            ctypes.memset(buffer, 0, len(blob))
    except Exception:
        return False


def load(provider, url):
    """The stored key, or '' when none is stored, it belongs to another URL, or the lookup fails."""
    try:
        api = _load()
        if api is None:
            return ""
        found = ctypes.POINTER(CREDENTIALW)()
        if not api.CredReadW(_target(provider), CRED_TYPE_GENERIC, 0, ctypes.byref(found)):
            return ""
        try:
            cred = found.contents
            if (cred.UserName or "") != url or not cred.CredentialBlobSize:
                return ""
            return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-16-le")
        finally:
            api.CredFree(found)
    except Exception:
        return ""


def forget(provider):
    """Delete the stored key. True when no key remains for the provider."""
    try:
        api = _load()
        if api is None:
            return False
        return bool(api.CredDeleteW(_target(provider), CRED_TYPE_GENERIC, 0)) or ctypes.get_last_error() == ERROR_NOT_FOUND
    except Exception:
        return False
