"""A stand-in for the `xyweb_host` module of the browser build, for tests and screenshots.

It applies the `ui` messages of the stand-in PySide6 to a screen model the way js/display.js does and keeps the
messages. Text is measured and screens are rendered by qtserver.py, a child process that runs the real Qt. The
child is separate because the stand-in package is also named PySide6. This module imports no Qt.
"""

import base64
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

SERVER = Path(__file__).resolve().with_name("qtserver.py")
_SIZE = re.compile(r"(\d+(?:\.\d+)?)px")


class Idle(Exception):
    """wait_event(-1) was called with nothing queued and nothing that could queue an event."""


class _Server:
    def __init__(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        env["QT_QPA_PLATFORM"] = "offscreen"
        self.proc = subprocess.Popen([sys.executable, "-I", str(SERVER)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        self.err = collections.deque(maxlen=60)
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self):
        for line in self.proc.stderr:
            self.err.append(line.decode("utf-8", "replace").rstrip())

    def tail(self):
        return "\n".join(self.err)

    def call(self, request):
        proc = self.proc
        try:
            proc.stdin.write((json.dumps(request) + "\n").encode("utf-8"))
            proc.stdin.flush()
            line = proc.stdout.readline()
        except (BrokenPipeError, OSError):
            line = b""
        if not line:
            raise RuntimeError("qtserver stopped\n" + self.tail())
        reply = json.loads(line.decode("utf-8"))
        if "err" in reply:
            raise RuntimeError("qtserver: " + reply["err"] + "\n" + self.tail())
        return reply["r"]

    def close(self):
        proc = self.proc
        if proc.poll() is None:
            try:
                proc.stdin.write(b'{"op":"quit"}\n')
                proc.stdin.flush()
                proc.stdin.close()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        for pipe in (proc.stdout, proc.stderr):
            try:
                pipe.close()
            except Exception:
                pass


def _px(css_font):
    m = _SIZE.search(css_font)
    return float(m.group(1)) if m else 12.0


def _svg_text(msg):
    """The SVG the page writes for a display list. Without Node there is only an empty drawing of that size."""
    node = shutil.which("node")
    if node:
        request = json.dumps({"ops": msg.get("ops") or [], "w": msg.get("w"), "h": msg.get("h"),
                              "title": msg.get("title", "")})
        run = subprocess.run([node, os.path.join(os.path.dirname(os.path.abspath(__file__)), "svg_of.mjs")],
                             input=request.encode("utf-8"), capture_output=True)
        if run.returncode == 0:
            return run.stdout.decode("utf-8")
    return '<svg xmlns="http://www.w3.org/2000/svg" width="%s" height="%s"><title>%s</title></svg>' % (
        msg.get("w"), msg.get("h"), msg.get("title", ""))


def _pdf(msg):
    """The answer of the page to a PDF request: None when the drawing has no vector form."""
    node = shutil.which("node")
    if not node:
        return None
    request = json.dumps({key: msg.get(key) for key in ("ops", "w", "h", "pw", "ph", "title")})
    run = subprocess.run([node, os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdf_of.mjs")],
                         input=request.encode("utf-8"), capture_output=True)
    if run.returncode == 3:
        return None
    if run.returncode:
        raise RuntimeError(run.stderr.decode("utf-8", "replace"))
    return {"b64": base64.b64encode(run.stdout).decode("ascii")}


class FakeHost:
    def __init__(self, width=1280, height=800, dpr=1.0, server=True):
        self.width = width
        self.height = height
        self.dpr = dpr
        self.bg = "#E9EEF5"
        self.use_server = server
        self._server = None
        self._now = 0.0
        self._queue = collections.deque()
        self._measured = {}
        self._widgets = {}
        self._roots = []
        self.messages = []
        self.commands = []
        self.images = {}
        self.writes = []
        self.title = ""
        self.files = {}
        self.reply_for = {}
        self.on_idle = None
        self.idle_on_wait = False
        self._spins = 0
        self.on_request = None

    # ------------------------------------------------------------------------------ the xyweb_host API

    def post(self, message):
        if isinstance(message, (str, bytes)):
            message = json.loads(message)
        self.messages.append(message)
        t = message.get("t")
        if t == "ui":
            self._apply_ui(message)
        elif t == "req":
            self._answer(message)

    def post_bytes(self, message, data):
        if isinstance(message, (str, bytes)):
            message = json.loads(message)
        if message.get("t") == "ui" and message.get("cmds"):
            message["cmds"][-1]["bytes"] = data
        else:
            message["bytes"] = data
        self.post(message)

    def wait_event(self, timeout_ms):
        # With `idle_on_wait`, waiting for a timer counts as idle too: an application with a repeating timer
        # never waits without a limit, and the test must get control back.
        timed = timeout_ms is not None and timeout_ms >= 0
        idle = not timed or (self.idle_on_wait and timeout_ms > 0)
        if not self._queue and idle and self.on_idle is not None:
            self.on_idle(self)
        if self._queue:
            self._now += 1
            self._spins = 0
            return self._queue.popleft()
        if not idle:
            self._spins = self._spins + 1 if timeout_ms == 0 else 0
            if self._spins > 200000:
                raise RuntimeError("the loop polls without end: a zero timer restarts itself")
            self._now += timeout_ms
            return None
        raise Idle()

    def measure_text(self, css_font, text):
        key = (css_font, text)
        r = self._measured.get(key)
        if r is None:
            if self.use_server:
                r = self._call({"op": "measure", "font": css_font, "text": text})
            else:
                r = self._approx(css_font, text)
            self._measured[key] = r
        return list(r)

    def measure_many(self, css_font, texts):
        """Measures several strings of one font in one round trip and fills the cache."""
        todo = [t for t in dict.fromkeys(texts) if t and (css_font, t) not in self._measured]
        if todo and self.use_server:
            for t, r in zip(todo, self._call({"op": "measure_many", "font": css_font, "texts": todo})):
                self._measured[(css_font, t)] = r
        return [self.measure_text(css_font, t) for t in texts]

    def read_url(self, url):
        if url in self.files:
            return self.files[url]
        path = url[8:] if url.startswith("file:///") else url
        with open(path, "rb") as fh:
            return fh.read()

    def now(self):
        return self._now

    # ------------------------------------------------------------------------------ the test side

    def push(self, event):
        self._queue.append(event)

    def register_file(self, name, data, handle=0):
        """Makes `data` readable through read_url and returns the entry of an open-file reply."""
        url = "blob:fake/%d/%s" % (len(self.files) + 1, name)
        self.files[url] = bytes(data)
        return {"name": name, "size": len(data), "url": url, "handle": handle}

    def screen(self):
        widgets = {}
        for wid, rec in self._widgets.items():
            widgets[str(wid)] = dict(rec)
        return {"w": self.width, "h": self.height, "bg": self.bg, "roots": self._root_order(), "widgets": widgets}

    def screenshot(self, path, scale=1):
        if not self.use_server:
            raise RuntimeError("screenshot needs the qtserver process (server=True)")
        path = str(path)
        self._call({"op": "render", "screen": self.screen(), "path": path, "scale": int(scale)})
        return path

    def pixel(self, path, x, y):
        """[r, g, b, a] of a PNG written by screenshot."""
        return self._call({"op": "pixel", "path": str(path), "x": x, "y": y})

    def diff_count(self, path, rect, ref):
        """How many pixels of `rect` [x, y, w, h] in a PNG are not the color `ref` [r, g, b, a]."""
        return self._call({"op": "diff_count", "path": str(path), "rect": list(rect), "ref": list(ref)})

    def find(self, **match):
        out = []
        for rec in self._widgets.values():
            for k, v in match.items():
                have = rec.get(k)
                if not (v(have) if callable(v) else have == v):
                    break
            else:
                out.append(dict(rec))
        return out

    def close(self):
        if self._server is not None:
            self._server.close()
            self._server = None

    # ------------------------------------------------------------------------------ internals

    def _call(self, request):
        if self._server is None:
            self._server = _Server()
        return self._server.call(request)

    @staticmethod
    def _approx(css_font, text):
        px = _px(css_font)
        return [0.55 * px * len(text), 0.8 * px, 0.2 * px]

    def _root_order(self):
        return [i for i in self._roots if i in self._widgets]

    def _apply_ui(self, msg):
        for wid in msg.get("rm", ()):
            self._widgets.pop(wid, None)
        self._roots = [i for i in self._roots if i in self._widgets]
        for rec in msg.get("w", ()):
            wid = rec["id"]
            old = self._widgets.get(wid)
            new = dict(rec)
            new.setdefault("vis", True)
            new.setdefault("kind", "box")
            new.setdefault("ch", [])
            new.setdefault("op", 1.0)
            new.setdefault("win", None)
            # The record fields `pw` (password) and `ph` (placeholder) clash with the paint size, so the model
            # keeps the control fields under longer names.
            if "pw" in new:
                new["password"] = new.pop("pw")
            if "ph" in new:
                new["placeholder"] = new.pop("ph")
            new["ops"] = old["ops"] if old else None
            new["pw"] = old["pw"] if old else 0
            new["ph"] = old["ph"] if old else 0
            self._widgets[wid] = new
            if new.get("p", 0) == 0:
                if wid not in self._roots:
                    self._roots.append(wid)
            elif wid in self._roots:
                self._roots.remove(wid)
        for entry in msg.get("paint", ()):
            rec = self._widgets.get(entry["id"])
            if rec is None:
                continue
            if entry.get("ops") is None:
                rec["ops"] = None
            else:
                rec["ops"] = entry["ops"]
                rec["pw"] = entry["w"]
                rec["ph"] = entry["h"]
        for cmd in msg.get("cmds", ()):
            self.commands.append(cmd)
            c = cmd.get("c")
            if c == "roots":
                listed = [i for i in cmd["ids"] if i in self._widgets]
                self._roots = listed + [i for i in self._roots if i not in listed]
            elif c == "image":
                self.images[cmd["key"]] = cmd
                if self.use_server and cmd.get("b64"):
                    # The picture is what the command carries, not what the file holds when it is drawn.
                    self._call({"op": "image", "key": cmd["key"], "b64": cmd["b64"]})
            elif c == "title":
                self.title = cmd.get("text", "")

    def _answer(self, msg):
        kind = msg.get("kind")
        if kind == "write-handle":
            self.writes.append((msg.get("handle"), msg.get("bytes")))
        result = NotImplemented
        if kind in self.reply_for:
            v = self.reply_for[kind]
            result = v(msg) if callable(v) else v
        elif self.on_request is not None:
            result = self.on_request(kind, msg)
        if result is NotImplemented:
            result = self._default_reply(kind, msg)
        self._queue.appendleft({"e": "reply", "rid": msg.get("rid"), "result": result})

    def _default_reply(self, kind, msg):
        if kind == "fonts":
            cands = list(msg.get("candidates", []))
            if self.use_server and cands:
                return self._call({"op": "families", "candidates": cands})
            return cands
        if kind in ("open-file", "save-file"):
            return None
        if kind == "clipboard-text":
            return ""
        if kind == "write-handle":
            return True
        if kind == "encode-ops":
            if msg.get("fmt") == "svg":
                return {"text": _svg_text(msg)}
            if msg.get("fmt") == "pdf":
                return _pdf(msg)
            if not self.use_server:
                return None
            return self._call({"op": "encode", "ops": msg.get("ops") or [], "w": msg.get("w"), "h": msg.get("h"),
                               "scale": msg.get("scale", 1), "fmt": msg.get("fmt", "png"), "bg": msg.get("bg"),
                               "quality": msg.get("quality", 0.92)})
        return None
