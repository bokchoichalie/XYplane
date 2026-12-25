from ._base import Qt, QEnum  # noqa: F401
from ._core import make_stub as _make_stub
from ._geom import QPolygon, QPolygonF, QTransform  # noqa: F401
from ._gui import *  # noqa: F401,F403
from ._paint import *  # noqa: F401,F403


def __getattr__(name):
    if name.startswith("_"):
        raise AttributeError(name)
    cls = _make_stub(name, __name__)
    globals()[name] = cls
    return cls
