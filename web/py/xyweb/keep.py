"""A folder of the application that the page keeps between visits (PROTOCOL.md, `keep`)."""

import os

STAGING = "/kept"


class KeptFolder:
    """The page gets each file of the folder that changed and each name that went. A file in work (`.tmp`)
    stays here: the application renames it when it is complete."""

    def __init__(self, host, folder):
        self.host = host
        self.folder = str(folder)
        self.sent = {}
        self.given_back = set()
        self.after_take = None

    def restore(self, staging, entries):
        """Move in what the page kept: `entries` are {name, at} of files in `staging`, `at` the time each file
        had. The application sorts its backups by that time."""
        if not entries:
            return
        os.makedirs(self.folder, exist_ok=True)
        for entry in entries:
            name = os.path.basename(entry["name"])
            path = os.path.join(self.folder, name)
            os.replace(os.path.join(staging, name), path)
            os.utime(path, (entry["at"], entry["at"]))
            self.given_back.add(name)
        self.sent = self._stamps()

    def _stamps(self):
        try:
            entries = list(os.scandir(self.folder))
        except OSError:
            return {}
        stamps = {}
        for entry in entries:
            if entry.is_file() and not entry.name.endswith(".tmp"):
                status = entry.stat()
                stamps[entry.name] = (status.st_mtime_ns, status.st_size)
        return stamps

    def sync(self):
        now = self._stamps()
        for name, stamp in now.items():
            if self.sent.get(name) != stamp:
                with open(os.path.join(self.folder, name), "rb") as source:
                    self.host.post_bytes({"t": "keep", "name": name, "at": stamp[0] / 1e9}, source.read())
        gone = self.sent.keys() - now.keys()
        for name in gone:
            self.host.post({"t": "keep", "name": name})
        self.sent = now
        if gone & self.given_back:
            # The application deleted a backup of an earlier visit: it recovered the project or dropped it.
            # What `after_take` writes then goes to the page in the same turn.
            self.given_back -= gone
            if self.after_take is not None:
                self.after_take()
                self.sync()
