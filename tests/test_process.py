import os
import unittest

from codex_offline.core.process import clean_env


class CleanEnv(unittest.TestCase):
    def test_removes_only_the_bundle(self):
        bundle = os.path.join(os.sep, "app", "parts")
        other = os.path.join(os.sep, "app", "parts2")
        env = {"PATH": os.pathsep.join([bundle, other, os.path.join(bundle, "PySide6"), "x"]),
               "QT_PLUGIN_PATH": os.path.join(bundle, "PySide6", "plugins"), "_PYI_ARCHIVE_FILE": "a",
               "PATHEXT": ".EXE;;.BAT", "EMPTY": ""}
        self.assertEqual(clean_env(env, bundle), {
            "PATH": os.pathsep.join([other, "x"]), "PATHEXT": ".EXE;;.BAT", "EMPTY": ""})
        self.assertEqual(clean_env(env, None), env)


if __name__ == "__main__":
    unittest.main()
