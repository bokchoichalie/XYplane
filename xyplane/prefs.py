"""Application-wide persistent preferences stored in QSettings."""

import json
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings, Qt

MAX_RECENT_FILES = 10
EXPORT_FORMATS = ("png", "svg", "pdf", "jpg", "tif")
SIZE_UNITS = ("mm", "inch")
MIN_DIGITS = 3
MAX_DIGITS = 8
DEFAULT_RESULT_DIGITS = 4
SCI_EXPONENTS = (3, 4, 5, 6)
DEFAULT_SCI_EXPONENT = 5

_MIN_LEFT_PANEL = 160
_MIN_RIGHT_PANEL = 240
_MAX_RIGHT_PANEL = 400


def app_settings():
    """Return the persistent application QSettings instance."""
    return QSettings("XYplane", "XYplane")


def _store(settings):
    return app_settings() if settings is None else settings


def _as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
        return default
    return bool(value)


def _as_int(value, default, minimum, maximum):
    try:
        num = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, num))


def _is_int(value):
    try:
        int(value)
    except (TypeError, ValueError):
        return False
    return True


def _norm_key(path):
    text = str(path)
    return text.lower() if sys.platform == "win32" else text


def _dedupe_paths(paths):
    out = []
    seen = set()
    for p in paths:
        if not isinstance(p, str):
            continue
        text = p.strip()
        if not text:
            continue
        key = _norm_key(text)
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= MAX_RECENT_FILES:
            break
    return out


def default_font(settings=None):
    val = _store(settings).value("general/default_font", "Arial")
    text = str(val).strip() if val is not None else ""
    return text or "Arial"


def set_default_font(family, settings=None):
    text = str(family).strip() if family is not None else ""
    _store(settings).setValue("general/default_font", text or "Arial")


def default_export_format(settings=None):
    val = _store(settings).value("general/default_export_format", "png")
    fmt = str(val).strip().lower() if val is not None else "png"
    return fmt if fmt in EXPORT_FORMATS else "png"


def set_default_export_format(fmt, settings=None):
    text = str(fmt).strip().lower() if fmt is not None else "png"
    if text not in EXPORT_FORMATS:
        text = "png"
    _store(settings).setValue("general/default_export_format", text)


def default_export_dpi(settings=None):
    val = _store(settings).value("general/default_export_dpi", 300)
    return _as_int(val, 300, 1, 2400)


def set_default_export_dpi(dpi, settings=None):
    _store(settings).setValue("general/default_export_dpi", _as_int(dpi, 300, 1, 2400))


def reader_digits(settings=None):
    """Significant digits of the Data reader, or None for Auto (follows the axis tick step)."""
    val = _store(settings).value("numbers/reader_digits", "auto")
    if str(val).strip().lower() == "auto":
        return None
    return _as_int(val, None, MIN_DIGITS, MAX_DIGITS) if _is_int(val) else None


def set_reader_digits(digits, settings=None):
    store = _store(settings)
    if digits is None or str(digits).strip().lower() == "auto" or not _is_int(digits):
        store.setValue("numbers/reader_digits", "auto")
    else:
        store.setValue("numbers/reader_digits", _as_int(digits, DEFAULT_RESULT_DIGITS, MIN_DIGITS, MAX_DIGITS))


def result_digits(settings=None):
    val = _store(settings).value("numbers/result_digits", DEFAULT_RESULT_DIGITS)
    return _as_int(val, DEFAULT_RESULT_DIGITS, MIN_DIGITS, MAX_DIGITS)


def set_result_digits(digits, settings=None):
    _store(settings).setValue("numbers/result_digits",
                              _as_int(digits, DEFAULT_RESULT_DIGITS, MIN_DIGITS, MAX_DIGITS))


def sci_exponent(settings=None):
    """The power of ten from which a number shows in scientific notation (5: 1e5 and above, below 1e-5)."""
    val = _store(settings).value("numbers/sci_exponent", DEFAULT_SCI_EXPONENT)
    return _as_int(val, DEFAULT_SCI_EXPONENT, min(SCI_EXPONENTS), max(SCI_EXPONENTS))


def set_sci_exponent(exponent, settings=None):
    _store(settings).setValue("numbers/sci_exponent",
                              _as_int(exponent, DEFAULT_SCI_EXPONENT, min(SCI_EXPONENTS), max(SCI_EXPONENTS)))


def export_transparent(settings=None):
    return _as_bool(_store(settings).value("export/transparent", False), False)


def set_export_transparent(on, settings=None):
    _store(settings).setValue("export/transparent", bool(on))


def size_unit(settings=None):
    val = _store(settings).value("export/size_unit", "mm")
    text = str(val).strip().lower() if val is not None else "mm"
    return text if text in SIZE_UNITS else "mm"


def set_size_unit(unit, settings=None):
    text = str(unit).strip().lower() if unit is not None else "mm"
    _store(settings).setValue("export/size_unit", text if text in SIZE_UNITS else "mm")


def autosave_enabled(settings=None):
    val = _store(settings).value("autosave/enabled", True)
    return _as_bool(val, True)


def set_autosave_enabled(enabled, settings=None):
    _store(settings).setValue("autosave/enabled", bool(enabled))


def autosave_interval_min(settings=None):
    val = _store(settings).value("autosave/interval_min", 5)
    return _as_int(val, 5, 1, 120)


def set_autosave_interval_min(minutes, settings=None):
    _store(settings).setValue("autosave/interval_min", _as_int(minutes, 5, 1, 120))


def mcp_autostart(settings=None):
    return _as_bool(_store(settings).value("mcp/autostart", False), False)


def set_mcp_autostart(value, settings=None):
    _store(settings).setValue("mcp/autostart", bool(value))


def last_dir(settings=None):
    val = _store(settings).value("recent/last_dir", "")
    return str(val).strip() if val is not None else ""


def set_last_dir(path, settings=None):
    text = str(path).strip() if path is not None else ""
    _store(settings).setValue("recent/last_dir", text)


def _read_recent_raw(store):
    raw = store.value("recent/files", None)
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x) for x in raw]
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return []
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return [str(x) for x in parsed]
            except ValueError:
                pass
        return [s]
    return []


def _write_recent(store, paths):
    store.setValue("recent/files", json.dumps(paths[:MAX_RECENT_FILES]))


def recent_files(settings=None):
    return _dedupe_paths(_read_recent_raw(_store(settings)))


def add_recent_file(path, settings=None):
    store = _store(settings)
    resolved = str(Path(path).resolve())
    items = [resolved] + _read_recent_raw(store)
    deduped = _dedupe_paths(items)
    _write_recent(store, deduped)
    return deduped


def remove_recent_file(path, settings=None):
    store = _store(settings)
    key_target = _norm_key(str(Path(path).resolve()))
    key_raw = _norm_key(str(path))
    items = [p for p in recent_files(store) if _norm_key(p) not in (key_target, key_raw)]
    _write_recent(store, items)
    return items


def clear_recent_files(settings=None):
    _store(settings).setValue("recent/files", "[]")


def prune_recent_files(settings=None):
    store = _store(settings)
    current = recent_files(store)
    kept = [p for p in current if Path(p).is_file()]
    if kept != current:
        _write_recent(store, kept)
    return kept


def save_window_state(window, settings=None):
    store = _store(settings)
    store.setValue("window/geometry", window.saveGeometry())
    store.setValue("window/maximized", bool(window.isMaximized()))
    lw, rw = window._normal_panel_widths
    store.setValue("window/panel_widths", json.dumps([int(lw), int(rw)]))


def _parse_panel_widths(raw):
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            lw, rw = int(raw[0]), int(raw[1])
        except (TypeError, ValueError):
            return None
        if lw >= _MIN_LEFT_PANEL and _MIN_RIGHT_PANEL <= rw <= _MAX_RIGHT_PANEL:
            return lw, rw
    return None


def restore_window_state(window, settings=None):
    store = _store(settings)
    geom = store.value("window/geometry", None)
    if isinstance(geom, (bytes, bytearray)):
        geom = QByteArray(geom)
    if isinstance(geom, QByteArray) and not geom.isEmpty():
        window.restoreGeometry(geom)

    widths = _parse_panel_widths(store.value("window/panel_widths", None))
    if widths is not None:
        lw, rw = widths
        window._normal_panel_widths = (lw, rw)
        if not window._compact_panels:
            window._split.setSizes([lw, max(1, window.width() - lw - rw), rw])

    if _as_bool(store.value("window/maximized", False), False):
        window.setWindowState(window.windowState() | Qt.WindowMaximized)
