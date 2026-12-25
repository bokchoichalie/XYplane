"""Stand-in for shiboken6 in the browser build."""

from PySide6._core import is_valid


def isValid(obj):
    return is_valid(obj)


def delete(obj):
    if hasattr(obj, "_delete"):
        obj._delete()
