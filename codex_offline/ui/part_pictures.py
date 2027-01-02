"""Backend: pictures that the AI makes, and its download."""
import logging
import os
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Slot
from PySide6.QtGui import QGuiApplication, QImage

from ..core import images
from ..core.ollama import Cancelled, CancelToken, OllamaError
from ..core.process import popen

log = logging.getLogger("codex")


class PicturePart:
    """A part of Backend: no object of its own. Signals and properties are in backend.py."""

    # ----- making pictures -----

    @staticmethod
    def picture_folder():
        return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)) / "Codex AI Offline"

    @Slot()
    def refreshDraw(self):
        if self._images_download is None:
            size = images.need()
            self._update(draw="missing" if size else "ready", draw_size="%.1f GB" % (size / 1e9) if size > 1e9 else "%.0f MB" % (size / 1e6))

    @Slot()
    def downloadImages(self):
        if self._images_download is not None or self._state["draw"] != "missing":
            return
        cancel = self._images_download = CancelToken()
        self._update(draw="loading", draw_percent=0, draw_note="")

        def done(_result, error):
            self._images_download = None
            self._update(draw_note="" if error is None or isinstance(error, Cancelled) else str(error))
            self.refreshDraw()
        self._background(lambda: images.download(lambda percent: self._post("draw_percent", percent), cancel), done)

    def _on_draw_percent(self, percent):
        self._update(draw_percent=percent)

    @Slot()
    def stopImages(self):
        if self._images_download is not None:
            self._images_download.set()

    def _draw(self, client, model, prompt, shape, cancel):
        """Worker thread: make one picture."""
        self._post("doing", "กำลังเตรียมสร้างภาพ...")
        try:
            client.unload(model)    # both do not fit into the memory of most graphics cards
        except OllamaError as error:
            log.info("Could not unload the model: %s", error)
        target = images.new_name(self.picture_folder())
        images.draw(prompt, shape, target, cancel, lambda step: self._post("doing", "กำลังสร้างภาพ %d/%d" % (step, images.STEPS)))
        self._post("doing", "กำลังคิด...")
        return target

    def _on_picture(self, row):
        self._add_row("picture", **row)

    @Slot(str)
    def openPicture(self, path):
        """Show one of our pictures, or the folder for ""."""
        target = Path(path) if path else self.picture_folder()
        if path and not self._is_picture(path):
            return
        try:
            if not path:
                target.mkdir(parents=True, exist_ok=True)
            os.startfile(target)
        except OSError as error:
            self._update(status="เปิดภาพไม่ได้: %s" % error)

    def _is_picture(self, path):
        """Only files that this chat shows."""
        return Path(path).suffix == ".png" and Path(path).is_file() and any(row["role"] == "picture" and row["detail"] == path for row in self._messages.rows)

    @Slot(str)
    def copyPicture(self, path):
        if self._is_picture(path):
            QGuiApplication.clipboard().setImage(QImage(path))

    @Slot(str)
    def showPicture(self, path):
        if self._is_picture(path):
            self._explore(Path(path))

    def _explore(self, full):
        """The folder in the File Explorer, with the file marked."""
        try:
            popen('explorer.exe /select,"%s"' % full)       # its own way of quoting, so no list
        except OSError as error:
            self._update(status="เปิด File Explorer ไม่ได้: %s" % error)

    def _on_opencode_changed(self, paths):
        self._show_undo()
        self.refreshFiles()
        if self._state["file"] in paths and (self.workspace.root / self._state["file"]).is_file():
            self._file_changed(self._state["file"])

    def _on_doing(self, text):
        if self._state["busy"]:
            self._update(status=text)
