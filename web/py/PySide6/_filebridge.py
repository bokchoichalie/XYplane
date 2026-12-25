"""Files between the page and the application's file paths.

The application reads and writes ordinary paths. In the browser a picked file is copied into a private folder and
the path of that copy is returned. A file the application writes there goes back to the page after the event that
wrote it: into the kept file handle when the page has one, else as a download."""

import mimetypes
import os
import re
import tempfile

from ._widget import GUI

_ROOT_NAME = "xyplane-web"
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# path -> [handle, signature, name]
_files = {}


def private_root():
    root = os.path.join(tempfile.gettempdir(), _ROOT_NAME)
    os.makedirs(root, exist_ok=True)
    return root


def sanitize(name):
    name = _BAD_CHARS.sub("_", os.path.basename(str(name).replace("\\", "/"))).strip(" .")
    return name or "file"


def _new_folder():
    return tempfile.mkdtemp(dir=private_root())


def named(text):
    """`text` with each bridged path replaced by its file name: the private folder says nothing to the reader."""
    text = str(text)
    for path in _files:
        if path in text:
            text = text.replace(path, os.path.basename(path))
    return text


def _signature(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


def _remember(path, handle, name, sig):
    _files[path] = [int(handle or 0), sig, name]
    install()


def parse_filter(text):
    """A Qt name filter as a list of (label, [patterns]). Filters are separated by ';;'; patterns by a space or a
    ';' inside the parentheses."""
    groups = []
    for part in str(text or "").split(";;"):
        part = part.strip()
        if not part:
            continue
        match = re.search(r"\(([^)]*)\)\s*$", part)
        body = match.group(1) if match else part
        patterns = [p for p in re.split(r"[\s;]+", body) if p]
        groups.append((part, patterns))
    return groups


def _extension(pattern):
    """'.csv' for '*.csv'; None for '*', '*.*' and patterns that name no extension."""
    if "." not in pattern:
        return None
    ext = pattern.rsplit(".", 1)[1]
    if not ext or "*" in ext or "?" in ext:
        return None
    return "." + ext.lower()


def accept_list(groups):
    """The extensions the page filters on. Empty when any group takes every file."""
    found = []
    for _, patterns in groups:
        exts = [_extension(p) for p in patterns]
        if not exts or None in exts:
            return []
        for ext in exts:
            if ext not in found:
                found.append(ext)
    return found


def _group_for(groups, name, selected):
    ext = os.path.splitext(name)[1].lower()
    if ext:
        for label, patterns in groups:
            if any(_extension(p) == ext for p in patterns):
                return label
    if selected:
        for label, _ in groups:
            if label == selected:
                return label
    return groups[0][0] if groups else ""


def _write(entry):
    folder = _new_folder()
    path = os.path.join(folder, sanitize(entry.get("name", "file")))
    data = GUI.host.read_url(entry["url"])
    with open(path, "wb") as fh:
        fh.write(data)
    _remember(path, entry.get("handle", 0), os.path.basename(path), _signature(path))
    return path


def import_file(entry):
    """Adopt an open-file entry {name, size, url, handle}, such as a dropped file. Returns its path."""
    return _write(entry)


def open_files(title, filter_text="", selected="", multiple=False):
    """Ask the page for files. Returns ([paths], selected filter); the list is empty when cancelled."""
    if GUI.host is None:
        return [], ""
    groups = parse_filter(filter_text)
    reply = GUI.request("open-file", title=str(title or ""), accept=accept_list(groups), multiple=bool(multiple))
    if not reply:
        return [], ""
    entries = list(reply)
    if not multiple:
        entries = entries[:1]
    paths = [_write(entry) for entry in entries]
    return paths, _group_for(groups, os.path.basename(paths[0]), selected)


def save_file(title, suggested="", filter_text="", selected=""):
    """Ask the page where to save. Returns (path, selected filter); the path is empty when cancelled. The file
    does not exist yet; what the application writes there goes to the page."""
    if GUI.host is None:
        return "", ""
    groups = parse_filter(filter_text)
    label = selected if any(selected == g[0] for g in groups) else (groups[0][0] if groups else "")
    patterns = dict(groups).get(label, [])
    suffix = next((e for e in (_extension(p) for p in patterns) if e), "")
    name = sanitize(os.path.basename(str(suggested or "").replace("\\", "/")))
    if str(suggested or "").strip() in ("", ".") or str(suggested).replace("\\", "/").endswith("/"):
        name = ""
    if name and not os.path.splitext(name)[1]:
        name = name + suffix if suffix else name
    if not name:
        name = "untitled" + suffix
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    accept = [suffix] if suffix else accept_list(groups)
    reply = GUI.request("save-file", title=str(title or ""), name=name, accept=accept, mime=mime)
    if not reply:
        return "", ""
    chosen = sanitize(reply.get("name") or name)
    if suffix and not os.path.splitext(chosen)[1]:
        chosen += suffix
    path = os.path.join(_new_folder(), chosen)
    _remember(path, reply.get("handle", 0), chosen, None)
    return path, _group_for(groups, chosen, label)


def known_paths():
    return list(_files)


def forget(path):
    _files.pop(str(path), None)


def reset():
    _files.clear()


def deliver(path, force=False):
    """Send the file at `path` to the page when it changed since the last time. Returns True when it was sent."""
    entry = _files.get(str(path))
    host = GUI.host
    if entry is None or host is None:
        return False
    sig = _signature(path)
    if sig is None or (sig == entry[1] and not force):
        return False
    entry[1] = sig
    with open(path, "rb") as fh:
        data = fh.read()
    if entry[0] > 0:
        if GUI.request("write-handle", handle=entry[0], bytes=data) is True:
            return True
        entry[0] = 0
    name = entry[2]
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    host.post_bytes({"t": "ui", "cmds": [{"c": "download", "name": name, "mime": mime}]}, data)
    return True


def _idle():
    for path in list(_files):
        deliver(path)


def install():
    """Register the delivery hook once. GUI.restart keeps idle_hooks, so it stays."""
    if _idle not in GUI.idle_hooks:
        GUI.idle_hooks.append(_idle)
