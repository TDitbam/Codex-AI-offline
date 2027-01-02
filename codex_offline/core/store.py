"""Settings and saved chats: JSON files in %APPDATA%\\Codex-AI-offline."""
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

# "web" is the search of the chat, "web_code" the one of the two modes for code.
# "free": the AI of the modes for code works without any rules.
# "cloud": the modes for code use "cloud_model", a free model in the cloud of opencode; what it reads leaves the PC.
# "ui_scale": percent, 0 follows the size of the window.
# "push_first": the open work goes to GitHub before the AI starts.
# "helper": the larger model that steps in, "" for the usual one and "off" for none.
# "go_on": the mode for 24 hours thinks of more work when its list is done.
# "model" is for the chat; "model_code" and "model_night" are "" until the user picks one.
DEFAULTS = {"url": "http://127.0.0.1:11434", "mode": "chat", "model": "", "model_code": "", "model_night": "", "helper": "", "num_ctx": 16384, "think": False,
            "run_as_admin": False, "tts_off": [], "tts_mic": [], "starts": {}, "log_off": [], "workspace": "", "web": False, "web_code": True, "free": False, "cloud": False, "cloud_model": "", "go_on": True, "push_first": False, "web_key": "",
            "update_auto": False, "update_last": "", "ui_scale": 0, "to_tray": True, "notify": True, "keys": {}}


def data_dir():
    override = os.environ.get("CODEX_OFFLINE_HOME")
    if override:
        return Path(override)
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home()) / "Codex-AI-offline"
    return Path.home() / ".codex-ai-offline"


def _write(path, value):
    """Write beside the file and swap, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


class Store:
    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else data_dir()
        self.sessions = self.folder / "sessions"
        saved = _read(self.folder / "settings.json") or {}
        # A value of the wrong type (edited by hand) falls back to the default.
        # Settings of other versions stay in the file, so going back to one loses nothing.
        self.settings = {**saved, **{key: saved[key] if type(saved.get(key)) is type(value) else value for key, value in DEFAULTS.items()}}

    def set(self, key, value):
        self.settings[key] = value
        _write(self.folder / "settings.json", self.settings)

    def _path(self, session_id):
        if not re.fullmatch(r"[0-9a-f-]{8,64}", session_id or ""):
            raise ValueError("bad session id")
        return self.sessions / (session_id + ".json")

    def save_session(self, session):
        session["updated"] = datetime.now().isoformat(timespec="seconds")
        _write(self._path(session["id"]), session)

    def load_session(self, session_id):
        session = _read(self._path(session_id))
        if not session or not isinstance(session.get("rows"), list) or not isinstance(session.get("history"), list):
            return None
        return session

    def delete_session(self, session_id):
        self._path(session_id).unlink(missing_ok=True)

    def list_sessions(self, workspace, mode):
        """Chats of one folder and mode, newest first. Chats of older versions have no mode."""
        found = []
        for path in self.sessions.glob("*.json"):
            session = _read(path)
            if session and session.get("workspace") == workspace and session.get("id") == path.stem and (session.get("mode") or mode) == mode:
                found.append({"id": path.stem, "title": str(session.get("title") or "แชท"),
                              "updated": str(session.get("updated") or "")})
        return sorted(found, key=lambda s: s["updated"], reverse=True)


def new_session(workspace, mode):
    return {"id": uuid.uuid4().hex, "title": "", "workspace": workspace, "mode": mode, "rows": [], "history": [], "summary": ""}
