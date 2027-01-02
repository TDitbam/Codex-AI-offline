"""Backend: saved chats, and pictures for a question."""
import hashlib
import os

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QGuiApplication, QImage

from ..core.store import new_session
from .text import segments

class ChatPart:
    """A part of Backend: no object of its own. Signals and properties are in backend.py."""

    # ----- chats -----

    def _show_session(self, session):
        self.session = session
        self._messages.set_rows([self._row(**row) for row in session["rows"]])
        self._update(session=session["id"], stats="")
        self._list_sessions()

    def _list_sessions(self):
        self._sessions.set_rows(self.store.list_sessions(str(self.workspace.root), self._state["mode"]))

    @staticmethod
    def _row(role="assistant", text="", thinking="", ok=True, detail=""):
        return {"role": role, "text": text, "thinking": thinking, "ok": ok, "detail": detail,
                "segments": segments(text) if role == "assistant" else []}

    def _add_row(self, role, **values):
        self._messages.append(self._row(role, **values))

    def _save(self):
        session = self.session
        if not session["title"]:
            first = next((row["text"] for row in self._messages.rows if row["role"] == "user"), "")
            session["title"] = " ".join(first.split())[:60]
        session["rows"] = [{key: row[key] for key in ("role", "text", "thinking", "ok", "detail")}
                           for row in self._messages.rows]
        try:
            self.store.save_session(session)
        except OSError as error:
            self._update(status="บันทึกแชทไม่ได้: %s" % error)
        self._list_sessions()

    @Slot()
    def newChat(self):
        if self._state["busy"]:
            return
        if self.workspace is not None:
            self._show_session(new_session(str(self.workspace.root), self._state["mode"]))
        else:
            self.session = None
            self._messages.set_rows([])
            self._sessions.set_rows([])
            self._update(session="")

    @Slot(str)
    def openSession(self, session_id):
        if self._state["busy"]:
            return
        session = self.store.load_session(session_id)
        if session is None:
            self._update(status="เปิดแชทนี้ไม่ได้ ไฟล์อาจเสีย")
        else:
            self._show_session(session)

    @Slot(str)
    def deleteSession(self, session_id):
        """Also while the AI works, but not the chat it writes in."""
        if self._state["busy"] and self.session and self.session["id"] == session_id:
            return
        self.store.delete_session(session_id)
        if self.session and self.session["id"] == session_id:
            self.newChat()
        else:
            self._list_sessions()

    # ----- pictures for the chat -----

    @Slot(result=bool)
    def pasteImage(self):
        """True if the clipboard held a picture; otherwise the text field pastes as usual."""
        data = QGuiApplication.clipboard().mimeData()
        if self._state["mode"] != "chat":
            return False
        if not data.hasImage() or data.hasText():
            return False
        self._add_image(QGuiApplication.clipboard().image())
        return True

    @Slot(QUrl)
    def attachImage(self, url):
        self._add_image(QImage(url.toLocalFile()))

    def _add_image(self, image):
        if image.isNull():
            self._update(status="เปิดรูปนี้ไม่ได้")
            return
        if len(self._state["images"]) >= 3:
            self._update(status="แนบได้ไม่เกิน 3 รูปต่อครั้ง")
            return
        if max(image.width(), image.height()) > 1280:
            image = image.scaled(1280, 1280, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        folder = self.store.folder / "images"
        temporary = folder / "new.png"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not image.save(str(temporary)):
                raise OSError("save failed")
            path = folder / (hashlib.sha256(temporary.read_bytes()).hexdigest()[:32] + ".png")
            os.replace(temporary, path)
        except OSError as error:
            self._update(status="แนบรูปไม่ได้: %s" % error)
            return
        if str(path) not in self._state["images"]:
            self._update(images=self._state["images"] + [str(path)], status="" if self._state["can_see"] else
                         "โมเดลนี้ดูรูปไม่ได้ เลือกโมเดลที่รองรับรูปก่อนส่ง")

    @Slot()
    def clearImages(self):
        self._update(images=[], status="")
