"""The page as the stand-in toolkit sees it: the `xyweb_host` module of worker.js behind Python types."""

import json

import xyweb_host as _js  # registered by worker.js
from pyodide.ffi import to_js


class Host:
    def __init__(self):
        self._ready = False

    def post(self, message):
        _js.post(json.dumps(message, separators=(",", ":")))
        if not self._ready and message.get("t") == "ui":
            self._ready = True
            _js.post('{"t":"ready"}')

    def post_bytes(self, message, data):
        _js.post_bytes(json.dumps(message, separators=(",", ":")), to_js(bytes(data)))

    def wait_event(self, timeout_ms):
        # "" means no event: a JavaScript null does not arrive as None in every Pyodide version.
        text = _js.wait_event(timeout_ms)
        return json.loads(text) if text else None

    def measure_text(self, css_font, text):
        return _js.measure_text(css_font, text).to_py()

    def read_url(self, url):
        return _js.read_url(url).to_bytes()

    def now(self):
        return _js.now()
