"""Keep web/tests out of a test run of the whole repository."""

from pathlib import Path

WEB = Path(__file__).resolve().parent


def pytest_ignore_collect(collection_path, config):
    # These tests replace PySide6 with the stand-in, so they cannot share a process with the desktop tests.
    if collection_path != WEB / "tests":
        return None
    start = config.invocation_params.dir
    asked = [(start / str(arg).split("::")[0]).resolve() for arg in config.args]
    return None if any(path == WEB or WEB in path.parents for path in asked) else True
