"""Enum values and the base class of the stand-in Qt classes.

The browser has no Qt. Each class of this package keeps the name of the Qt class it stands in for, and reads
the values of its enum members (`Qt.AlignLeft`, `QPainter.Antialiasing`, `QFont.Weight.Bold`) from
`_enumdata.json`, which `web/tools/gen_qt_enums.py` writes from the real PySide6.
"""

import json
from pathlib import Path

_DATA = None


def _data():
    global _DATA
    if _DATA is None:
        _DATA = json.loads((Path(__file__).with_name("_enumdata.json")).read_text(encoding="utf-8"))
    return _DATA


class QEnum(int):
    """An enum member: an int that knows its name and the name of its enum (`etype`). The enum name tells
    apart members of different enums that share a value, such as Qt.NoPen and Qt.NoBrush."""

    def __new__(cls, value, name="", etype=""):
        obj = int.__new__(cls, value)
        obj.name = name
        obj.etype = etype
        return obj

    @property
    def value(self):
        return int(self)

    def __repr__(self):
        return f"{self.etype}.{self.name}" if self.name else str(int(self))

    __str__ = __repr__

    def __or__(self, other):
        return QEnum(int(self) | int(other), "", self.etype)

    __ror__ = __or__

    def __and__(self, other):
        return QEnum(int(self) & int(other), "", self.etype)

    __rand__ = __and__

    def __invert__(self):
        return QEnum(~int(self), "", self.etype)

    def __hash__(self):
        return int.__hash__(self)

    def __reduce__(self):
        return QEnum, (int(self), self.name, self.etype)


class EnumSpace:
    """The enum itself, as in `QFont.Weight`: members by attribute, `QFont.Weight(700)` by value."""

    def __init__(self, etype, members):
        self._etype = etype
        self._members = {name: QEnum(value, name, etype) for name, value in members.items()}

    def __getattr__(self, name):
        try:
            return self._members[name]
        except KeyError:
            raise AttributeError(name) from None

    def __call__(self, value=0):
        value = int(value)
        for member in self._members.values():
            if int(member) == value:
                return member
        return QEnum(value, "", self._etype)

    def __iter__(self):
        return iter(self._members.values())

    def __contains__(self, value):
        return any(int(m) == int(value) for m in self._members.values())


def enum_member(class_names, name):
    """The member or enum called `name` of the first class in `class_names` that has it, else None."""
    data = _data()
    for class_name in class_names:
        table = data.get(class_name)
        if not table:
            continue
        if name in table:
            return EnumSpace(name, table[name])
        for etype, members in table.items():
            if name in members:
                return QEnum(members[name], name, etype)
    return None


class QtMeta(type):
    def __getattr__(cls, name):
        if not name.startswith("_"):
            found = enum_member([k.__name__ for k in cls.__mro__], name)
            if found is not None:
                type.__setattr__(cls, name, found)
                return found
        raise AttributeError(f"{cls.__name__} has no attribute {name!r}")


class QtBase(metaclass=QtMeta):
    """Base of every stand-in class. Enum members are also reachable from an instance (`painter.Antialiasing`)."""

    def __getattr__(self, name):
        if name[:1].isupper():
            found = enum_member([k.__name__ for k in type(self).__mro__], name)
            if found is not None:
                return found
        raise AttributeError(f"{type(self).__name__} has no attribute {name!r}")


class Qt(QtBase):
    """The Qt namespace: `Qt.AlignLeft`, `Qt.Key_Escape`, `Qt.AlignmentFlag.AlignLeft`."""
