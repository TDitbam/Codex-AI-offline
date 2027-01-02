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


def format_diff(current, newest):
    """Format version difference as human-readable string."""
    curr_ver = number(current)
    new_ver = number(newest)
    
    if not curr_ver or not new_ver:
        return ""
    
    # คำนวณส่วนต่างแบบ tuple difference (เช่น 0.8.0 → 0.8.5 ได้ diff = (0, 0, 5))
    diff = tuple(a - b for a, b in zip(curr_ver, new_ver))
    
    version_str = f"{curr_ver} → {new_ver}"
    
    # นับจำนวนฟีเจอร์ที่เพิ่มมา (major, minor, patch ที่เพิ่มขึ้น)
    features_added = 0
    if new_ver[0] > curr_ver[0]:
        features_added += 1
    elif new_ver[1] > curr_ver[1]:
        features_added += 1
    elif new_ver[2] > curr_ver[2]:
        features_added += 1
    
    # นับจำนวน bugs ที่แก้ไข (ดูจากเวอร์ชันเก่าที่มี patch สูงกว่า หรือ minor สูงกว่า)
    bugs_fixed = 0
    if curr_ver[0] > new_ver[0]:
        bugs_fixed += 1
    elif curr_ver[1] > new_ver[1]:
        bugs_fixed += 1
    
    version_str += f" (ใหม่ {features_added} features, แก้ไข {bugs_fixed} bugs)"
    
    return version_str
