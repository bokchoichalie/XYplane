"""Make the stand-in PySide6 the one that imports, and fill in the Qt modules that are not written yet."""

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "web" / "py"
TESTS = Path(__file__).resolve().parent


def _purge():
    for name in [n for n in sys.modules if n == "PySide6" or n.startswith("PySide6.") or n.split(".")[0] == "shiboken6"]:
        del sys.modules[name]


_purge()
for path in (str(TESTS), str(ROOT), str(PY)):
    if path in sys.path:
        sys.path.remove(path)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(PY))

import PySide6  # noqa: E402

assert Path(PySide6.__file__).resolve().parent == PY / "PySide6", "the real PySide6 was imported"


def _dummy_class(name):
    def init(self, *args, **kwargs):
        pass

    def getattr_(self, attr):
        if attr.startswith("__"):
            raise AttributeError(attr)
        return lambda *a, **k: None

    return type(name, (), {"__init__": init, "__getattr__": getattr_})


def _fallback_module(name, source=None):
    """A module that exports `source`'s names and a placeholder class for every other name asked for."""
    module = types.ModuleType(name)
    if source is not None:
        module.__dict__.update({k: v for k, v in source.__dict__.items() if not k.startswith("__")})

    def module_getattr(attr):
        if attr.startswith("__"):
            raise AttributeError(attr)
        cls = _dummy_class(attr)
        setattr(module, attr, cls)
        return cls

    module.__getattr__ = module_getattr
    sys.modules[name] = module
    setattr(PySide6, name.split(".")[1], module)
    return module


def _install_fallbacks():
    if not (PY / "PySide6" / "QtGui.py").exists():
        try:
            from PySide6 import _paint
        except ImportError:
            _paint = None
        if _paint is not None:
            _fallback_module("PySide6.QtGui", _paint)
    if not (PY / "PySide6" / "QtSvg.py").exists():
        _fallback_module("PySide6.QtSvg")


_install_fallbacks()

sys.path.insert(1, str(ROOT / "web" / "tools"))

import pytest  # noqa: E402


@pytest.fixture
def session():
    """The stand-in toolkit on a fake page of 1280 x 800, with real text metrics."""
    from harness import Session
    current = Session(1280, 800)
    yield current
    current.close()


@pytest.fixture
def themed(session):
    session.apply_theme()
    return session
