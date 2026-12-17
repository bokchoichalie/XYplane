"""GitHub Releases update checker for XYplane."""

import json
import re
import urllib.request
from urllib.parse import unquote, urlsplit
from dataclasses import dataclass

from xyplane import __version__

RELEASES_PAGE_URL = "https://github.com/bokchoichalie/XYplane/releases"
LATEST_RELEASE_API_URL = "https://api.github.com/repos/bokchoichalie/XYplane/releases/latest"

_VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+)*)", re.IGNORECASE)


@dataclass
class UpdateCheckResult:
    status: str  # "up_to_date", "update_available", or "error"
    current_version: str
    latest_version: str = ""
    release_url: str = RELEASES_PAGE_URL
    error: str = ""


def parse_version(text):
    """Extract leading dot-separated integer parts from a version string."""
    match = _VERSION_RE.match(str(text or "").strip())
    if not match:
        return (0,)
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(latest, current):
    """Return True when `latest` parses as strictly newer than `current`."""
    a = parse_version(latest)
    b = parse_version(current)
    width = max(len(a), len(b))
    a_pad = a + (0,) * (width - len(a))
    b_pad = b + (0,) * (width - len(b))
    return a_pad > b_pad


def fetch_latest_release(timeout=8.0):
    """Fetch the latest GitHub Release JSON payload."""
    req = urllib.request.Request(
        LATEST_RELEASE_API_URL,
        headers={
            "User-Agent": f"XYplane/{__version__}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _is_releases_url(url):
    # A plain prefix test lets ".." segments climb out of the releases path.
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    base = urlsplit(RELEASES_PAGE_URL).path
    segments = unquote(parts.path).split("/")
    return (parts.scheme == "https" and parts.netloc == "github.com"
            and (parts.path == base or parts.path.startswith(base + "/"))
            and ".." not in segments and "." not in segments)


def check_latest_version(current_version=__version__, timeout=8.0):
    """Query GitHub Releases and compare the latest version against `current_version`."""
    try:
        data = fetch_latest_release(timeout=timeout)
        tag = str(data.get("tag_name") or data.get("name") or "").strip()
        url = str(data.get("html_url") or "").strip()
        # The URL is opened in a browser, so accept only our own releases page.
        if not _is_releases_url(url):
            url = RELEASES_PAGE_URL
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            error=str(exc) or type(exc).__name__,
        )

    if not tag:
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            error="Release version information was missing.",
        )

    latest = tag.lstrip("vV")
    status = "update_available" if is_newer(latest, current_version) else "up_to_date"
    return UpdateCheckResult(
        status=status,
        current_version=current_version,
        latest_version=latest,
        release_url=url,
    )
