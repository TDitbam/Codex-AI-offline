"""The last good state of a project, kept outside of it, so that half finished work can be taken back.

Also after a power cut and without Git. Before anything is put back, the present content goes into a
folder of its own: what the owner changed in the meantime is never lost.
"""
import hashlib
import json
import os
import zipfile
from datetime import datetime

from .workspace import ToolError


class Copy:
    def __init__(self, folder, root):
        name = hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:24]
        self.path, self.aside = folder / "copies" / (name + ".zip"), folder / "copies" / name

    def save(self, workspace, branch="", cancel=None):
        """``branch``: of Git. The copy is only put back on the same one."""
        files = workspace.snapshot(cancel)
        part = self.path.with_suffix(".part")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as target:
                for path, content in files.items():
                    if isinstance(content, bytes):
                        target.writestr("files/" + path, content)
                target.writestr("about.json", json.dumps({"branch": branch, "large": [path for path, content in files.items() if not isinstance(content, bytes)]}))
            os.replace(part, self.path)
        except OSError as error:
            raise ToolError("เก็บสำเนาของโปรเจกต์ไม่ได้: %s" % error) from error

    def _load(self):
        try:
            with zipfile.ZipFile(self.path) as source:
                about = json.loads(source.read("about.json"))
                return about, {name[6:]: source.read(name) for name in source.namelist() if name.startswith("files/")}
        except (OSError, KeyError, ValueError, zipfile.BadZipFile) as error:
            raise ToolError("เปิดสำเนาของโปรเจกต์ไม่ได้: %s" % error) from error

    def branch(self):
        """The Git branch this copy belongs to, "" without Git, or None when there is no copy."""
        return str(self._load()[0].get("branch", "")) if self.path.is_file() else None

    def restore(self, workspace, branch=""):
        """Returns (paths that were put back, folder with what was there before or ""); raises ToolError."""
        if not self.path.is_file():
            return [], ""
        about, good = self._load()
        if about.get("branch", "") != branch:
            raise ToolError("โปรเจกต์อยู่คนละ Git branch กับสำเนา จึงไม่ย้อนให้")
        large, now = set(about.get("large") or ()), workspace.snapshot()
        changed = [path for path in sorted({*good, *now}) if good.get(path) != now.get(path) and path not in large and not isinstance(now.get(path), tuple)]
        if not changed:
            return [], ""
        aside = self.aside / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        try:
            for path in changed:        # everything is safe before the first file is touched
                if now.get(path) is not None:
                    (aside / path).parent.mkdir(parents=True, exist_ok=True)
                    (aside / path).write_bytes(now[path])
            for path in changed:
                full = workspace.resolve(path, writing=True)
                if path in good:
                    full.parent.mkdir(parents=True, exist_ok=True)
                    full.write_bytes(good[path])
                else:
                    full.unlink(missing_ok=True)
        except OSError as error:
            raise ToolError("ย้อนโปรเจกต์ได้ไม่ครบ: %s (ของก่อนย้อนอยู่ที่ %s)" % (error, aside)) from error
        return changed, str(aside) if aside.exists() else ""
