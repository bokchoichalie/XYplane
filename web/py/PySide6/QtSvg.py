import importlib as _importlib

from ._core import make_stub as _make_stub

try:
    _module = _importlib.import_module(f"{__package__}._svg")
except ModuleNotFoundError as _error:
    if _error.name != f"{__package__}._svg":
        raise
else:
    for _export in _module.__all__:
        globals()[_export] = getattr(_module, _export)


def __getattr__(name):
    if name.startswith("_"):
        raise AttributeError(name)
    cls = _make_stub(name, __name__)
    globals()[name] = cls
    return cls
