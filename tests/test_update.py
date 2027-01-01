import json
import unittest
from unittest import mock

from codex_offline import __version__
from codex_offline.core import update
from codex_offline.core.workspace import ToolError


def release(tag, **more):
    return {"tag_name": tag, "html_url": update.PAGE + "/tag/" + tag, "draft": False, "prerelease": False, **more}


class Update(unittest.TestCase):
    def newest(self, answer):
        data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        with mock.patch.object(update, "fetch", return_value=(update.LIST, "application/json", data)):
            return update.newest()

    def test_the_highest_public_version_wins(self):
        self.assertEqual(self.newest([release("v0.9.0"), release("v0.10.0"), release("v2.0.0", draft=True), release("v3.0.0", prerelease=True),
                                      release("nightly"), "odd"]), ("0.10.0", update.PAGE + "/tag/v0.10.0"))

    def test_no_release_yet(self):
        self.assertIsNone(self.newest([]))

    def test_only_our_own_page_is_opened(self):
        for page in ("https://evil.example/x", "https://github.com/TDitbam/Codex-AI-offline/releases.evil.example", None):
            self.assertEqual(self.newest([release("v1.0.0", html_url=page)])[1], update.PAGE)

    def test_unreadable_answers(self):
        for answer in (b"<html>", b"\xff", {"message": "x"}):
            with self.subTest(answer), self.assertRaises(ToolError):
                self.newest(answer)

    def test_comparing(self):
        self.assertTrue(update.is_newer("0.10.0", "0.9.9"))
        for version in ("0.9.9", "0.9.8", "junk"):
            self.assertFalse(update.is_newer(version, "0.9.9"))
        self.assertIsNotNone(update.number(__version__))


if __name__ == "__main__":
    unittest.main()
