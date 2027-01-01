"""Never elevates for real: the Windows call is replaced."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import elevation
from codex_offline.core.store import Store
from codex_offline.ui import app


class Command(unittest.TestCase):
    def test_exe(self):
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", "C:\\a b\\app.exe"):
            self.assertEqual(elevation.command(["--graphics=software", "--elevated"]),
                             ("C:\\a b\\app.exe", "--graphics=software --elevated"))

    def test_source(self):
        parameters = elevation.command([])[1]
        self.assertIn("main.py", parameters)
        self.assertTrue(parameters.endswith(" --elevated"))


class Start(unittest.TestCase):
    def wants(self, setting, admin=False, arguments=(), allowed=True):
        """(elevated copy was started, number of times Windows was asked)"""
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder))
            store.settings["run_as_admin"] = setting
            with mock.patch.object(app, "is_admin", return_value=admin), \
                    mock.patch.object(app, "start_as_admin", return_value=allowed) as start:
                return app.hand_over(store, list(arguments)), start.call_count

    def test_asks_only_when_needed(self):
        self.assertEqual(self.wants(False), (False, 0))
        self.assertEqual(self.wants(True), (True, 1))
        self.assertEqual(self.wants(True, admin=True), (False, 0))
        self.assertEqual(self.wants(True, arguments=["--elevated"]), (False, 0))

    def test_refusing_opens_the_app_normally(self):
        self.assertEqual(self.wants(True, allowed=False), (False, 1))


if __name__ == "__main__":
    unittest.main()
