"""Looking at the PC. The lists are made up, except in the last test."""
import os
import unittest
from unittest import mock

from codex_offline.core import system, tools
from codex_offline.core.ollama import CancelToken
from codex_offline.core.workspace import ToolError


def program(number, name, cpu=0, mb=10, hangs=False, minutes=5):
    return {"id": number, "name": name, "cpu": cpu, "mb": mb, "hangs": hangs, "minutes": minutes}


class Looking(unittest.TestCase):
    def setUp(self):
        self.cancel, self.group = CancelToken(), mock.Mock()
        self.group.programs.return_value = {7: "python.exe", 8: "opencode.exe"}
        self.names = {7: "python.exe", 50: "svchost.exe", 51: "", 52: "game.exe"}
        self.group.name_of.side_effect = lambda pid: self.names.get(pid, "")
        self.group.end.return_value = True

    def test_own_hanging_and_busy_programs(self):
        rows = [program(number, "quiet%d" % number) for number in range(100, 200)] + [program(7, "python"), program(9, "stuck", hangs=True), program(10, "busy", cpu=90), program(11, "big", mb=9000, minutes=-1)]
        with mock.patch.object(system, "programs", return_value=rows):
            text = tools.Stopper(self.group).status({}, self.cancel)
            self.assertIn("python (7): processor 0%, memory 10 MB, runs for 5 minutes, started by you", text)
            self.assertIn("stuck (9)", text)
            self.assertEqual(text.count("DOES NOT ANSWER"), 1)
            self.assertIn("busy (10)", text)
            self.assertIn("big (11): processor 0%, memory 9000 MB", text)
            self.assertLess(len(text.splitlines()), 20)
            self.assertEqual(len(tools.Stopper(self.group).status({"name": "STUCK.exe"}, self.cancel).splitlines()), 1)
            self.assertIn("No such", tools.Stopper(self.group).status({"name": "nothing"}, self.cancel))

    def test_services_are_only_looked_at(self):
        rows = [{"name": "Spooler", "title": "Print Spooler", "state": "Running"}, {"name": "W32Time", "title": "Windows Time", "state": "Stopped"}]
        with mock.patch.object(system, "services", return_value=rows):
            self.assertEqual(tools.Stopper(self.group).status({"about": "services", "name": "print"}, self.cancel), "Spooler (Print Spooler): Running")

    def test_windows_itself_is_never_ended(self):
        free = tools.Stopper(self.group, True)
        for pid in (50, 51):
            with self.assertRaises(ToolError):
                free.stop({"program": str(pid)}, self.cancel)
        self.group.end.assert_not_called()
        self.assertIn("game.exe (52)", free.stop({"program": "52"}, self.cancel))
        with self.assertRaises(ToolError):
            tools.Stopper(self.group).stop({"program": "52"}, self.cancel)

    def test_windows_that_does_not_answer(self):
        with mock.patch.object(system, "_run", return_value=""), self.assertRaises(ToolError):
            system.programs(self.cancel)

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_this_pc(self):
        self.assertIn(os.getpid(), [row["id"] for row in system.programs(self.cancel)])
        text = system.machine(".", self.cancel)
        self.assertIn("Memory:", text)
        self.assertNotIn("0.0 of 0.0", text)


if __name__ == "__main__":
    unittest.main()
