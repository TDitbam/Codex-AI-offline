"""Asks GitHub whether a newer version was released. It never downloads or installs anything."""
import json
import re

from .. import __version__
from .web import fetch
from .workspace import ToolError

PAGE = "https://github.com/TDitbam/Codex-AI-offline/releases"
LIST = "https://api.github.com/repos/TDitbam/Codex-AI-offline/releases?per_page=20"


def number(text):
    """(0, 7, 0) of "v0.7.0"; None for anything else, such as a test version."""
    found = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})(?:\.(\d{1,6}))?", str(text).strip())
    return tuple(int(part or 0) for part in found.groups()) if found else None


def newest():
    """(version, address of its page) of the newest public release, or None when there is none yet."""
    _url, _kind, data = fetch(LIST, headers={"Accept": "application/vnd.github+json"})
    try:
        releases = json.loads(data.decode("utf-8"))
    except ValueError as error:
        raise ToolError("GitHub ตอบกลับมาอ่านไม่ได้") from error
    if not isinstance(releases, list):
        raise ToolError("GitHub ตอบกลับมาอ่านไม่ได้")
    found = []
    for release in releases:
        if isinstance(release, dict) and not release.get("draft") and not release.get("prerelease"):
            version = number(release.get("tag_name"))
            if version:
                page = str(release.get("html_url") or "")
                found.append((version, page if page.startswith(PAGE + "/") else PAGE))
    if not found:
        return None
    version, page = max(found)
    return ".".join(map(str, version)), page


def is_newer(version, current=__version__):
    return (number(version) or ()) > (number(current) or ())
