import importlib as _importlib

from ._core import make_stub as _make_stub
from ._gui import QAction, QActionGroup, QShortcut, QUndoCommand, QUndoStack  # noqa: F401
from ._layout import *  # noqa: F401,F403
from ._widget import *  # noqa: F401,F403

# Each module imports only from the ones before it at load time; what it needs from a later one it imports
# where it uses it.
_MODULES = ("_controls", "_inputs", "_containers", "_menus", "_style", "_views", "_itemwidgets", "_dialogs")

# A module that fails to load must not take the others with it: its classes stay stubs and the error is kept
# here. The test suite asserts that this is empty.
BROKEN = {}

for _name in _MODULES:
    _full = f"{__package__}.{_name}"
    try:
        _module = _importlib.import_module(_full)
        _exports = {_export: getattr(_module, _export) for _export in _module.__all__}
    except ModuleNotFoundError as _error:
        if _error.name != _full:
            BROKEN[_name] = repr(_error)
        continue
    except (ImportError, AttributeError, NameError, SyntaxError) as _error:
        BROKEN[_name] = repr(_error)
        continue
    globals().update(_exports)


def __getattr__(name):
    if name.startswith("_"):
        raise AttributeError(name)
    cls = _make_stub(name, __name__)
    globals()[name] = cls
    return cls
