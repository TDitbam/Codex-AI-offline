"""The tools with which the AI tries its own work; programs, windows and PowerShell are real."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import night_checks, trying
from codex_offline.core.ollama import CancelToken
from codex_offline.core.workspace import ToolError, Workspace

WINDOW = """import os, sys
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
app, window = QApplication([]), QWidget()
window.setWindowTitle('Shop')
price, shown, button = QLineEdit(), QLabel('empty'), QPushButton('Half')
price.setAccessibleName('price')
button.clicked.connect(lambda: shown.setText('half is %d' % (int(price.text()) // 2)))
rows = QVBoxLayout(window)
for part in (price, shown, button):
    rows.addWidget(part)
window.move(-3000, 0)
window.show()
open(sys.argv[1], 'w').write(str(os.getpid()))
app.exec()
"""


class Trying(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.pids, self.cancel = Path(folder.name).resolve(), {}, CancelToken()
        self.trier = trying.Trier(Workspace(self.root), lambda: self.pids)

    def test_tests(self):
        self.assertIn("no test file", self.trier.tests({}, self.cancel))
        for name, wrong in (("test_a.py", 1), ("test_b.py", 2)):
            (self.root / name).write_text("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        self.assertEqual(1, %d)\n" % wrong)
        with mock.patch.object(night_checks, "python_of", lambda _root: '& "%s"' % sys.executable):
            said = self.trier.tests({}, self.cancel)
            self.assertIn("1 tests fail: test_it in test_b.py", said)
            self.assertIn("1 != 2", said)
            self.assertEqual(self.trier.tests({"file": "test_a"}, self.cancel), "All tests pass: test_a.py")

    def test_a_window(self):
        with self.assertRaisesRegex(ToolError, "not started"):
            self.trier.window({"action": "look"}, self.cancel)
        place = self.root / "pid.txt"
        process = subprocess.Popen([sys.executable, "-c", WINDOW, str(place)], env={name: value for name, value in os.environ.items() if name != "QT_QPA_PLATFORM"}, creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(process.wait)
        self.addCleanup(lambda: subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True))
        self.pids = {1: "other.exe"}
        end = time.monotonic() + 30
        while not (place.is_file() and place.read_text()) and time.monotonic() < end:
            time.sleep(0.1)
        self.assertIn("No window", self.trier.window({"action": "look"}, self.cancel))      # only what the job started is seen
        self.pids = {int(place.read_text()): "python.exe"}
        while "Half" not in (said := self.trier.window({"action": "look"}, self.cancel)) and time.monotonic() < end:
            time.sleep(0.3)
        self.assertIn("Window: Shop", said)
        self.trier.window({"action": "write", "name": "Edit 'price'", "text": "84"}, self.cancel)
        self.assertIn("half is 42", self.trier.window({"action": "click", "name": "Half"}, self.cancel))
        with self.assertRaisesRegex(ToolError, "nothing named 'Gone'"):
            self.trier.window({"action": "click", "name": "Gone"}, self.cancel)

    def test_commands(self):
        self.assertIn("-Recurse", self.trier.command({"about": "Get-ChildItem"}, self.cancel))
        self.assertIn("Get-Process", self.trier.command({"about": "list process"}, self.cancel))
        self.assertIn("Get-NetTCPConnection", self.trier.command({"about": "list port"}, self.cancel))
        self.trier.command({"about": "x'; New-Item pwned.txt; '"}, self.cancel)
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
