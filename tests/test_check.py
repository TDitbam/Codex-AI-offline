import tempfile
import unittest
from pathlib import Path

from codex_offline.core import agent as agent_module
from codex_offline.core.check import Module, new_problems
from codex_offline.core.workspace import Workspace

from .fake_ollama import call
from .test_agent import Base


class Checking(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def after(self, files, **changes):
        """Problems after changing ``files``; keys use __ for / and _py for .py."""
        for name, text in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text, encoding="utf-8")
        workspace = Workspace(self.root)
        workspace.begin_task()
        for name, text in changes.items():
            path = name.replace("__", "/").replace("_py", ".py").replace("_json", ".json")
            workspace.apply(workspace.prepare_write(path, text))
        return new_problems(workspace)

    def test_half_a_rename(self):
        files = {"tax.py": "def calc(x):\n    return x\n", "bill.py": "from tax import calc\n\ndef bill(x):\n    return calc(x)\n",
                 "report.py": "import tax\nprint(tax.calc(1))\n"}
        found = self.after(files, tax_py="def vat(x):\n    return x\n", bill_py="from tax import vat\n\ndef bill(x):\n    return calc(x)\n")
        self.assertEqual(sorted(found), ["bill.py, line 4: the name 'calc' is not defined",
                                         "report.py, line 2: 'calc' does not exist in tax.py, but tax.calc is used"])

    def test_a_file_that_was_not_touched_still_imports_it(self):
        found = self.after({"pkg/__init__.py": "", "pkg/a.py": "def old(): pass\n", "pkg/b.py": "from .a import old\n", "main.py": "from pkg.a import old\n"},
                           pkg__a_py="def new(): pass\n")
        self.assertEqual(len(found), 2, found)

    def test_syntax_and_json(self):
        found = self.after({}, a_py="def x(:\n", b_json='{"a": 1,}')
        self.assertEqual(len(found), 2, found)
        self.assertIn("syntax error", found[0])
        self.assertIn("not valid JSON", found[1])

    def test_old_problems_are_not_reported(self):
        self.assertEqual(self.after({"a.py": "print 'python 2'\n", "b.py": "missing()\n", "c.json": "{ // note\n}"},
                                    a_py="print 'changed'\n", b_py="missing()\nx = 1\n", c_json="{ // other\n}"), [])

    def test_valid_code_is_left_alone(self):
        for text in ("from os import *\nprint(getcwd())\n",
                     "def f():\n    global made\n    made = 1\ndef g():\n    return made\n",
                     "class A:\n    x: int\n    y = [i for i in range(3) if i]\n    def f(self) -> 'A':\n        return __class__\n",
                     "try:\n    unicode\nexcept NameError:\n    unicode = str\n",
                     "def f[T](x: T) -> T:\n    match x:\n        case {'a': b, **rest}:\n            return b, rest\n    return x\n",
                     "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from a import Later\ndef f(x: 'Later', y: Later): return lambda z: (x, y, z, __file__)\n",
                     "import json as tool\ndef f(tool):\n    return tool.anything\nwith open('x') as h, h as k:\n    print(k)\n",
                     "if (n := 3) > 2:\n    print(n)\ndel n\nfor q in (): pass\nelse: print(q)\n"):
            with self.subTest(text):
                module = Module(text)
                self.assertEqual((module.error, module.unknown), ("", set()))

    def test_the_apps_own_code_has_no_false_alarms(self):
        root = Path(__file__).resolve().parent.parent
        for path in [*(root / "codex_offline").rglob("*.py"), *(root / "tests").glob("*.py"), *(root / "tools").glob("*.py")]:
            with self.subTest(path.name):
                module = Module(path.read_text(encoding="utf-8"))
                self.assertEqual((module.error, module.unknown), ("", set()))


class InTheAgent(Base):
    def test_sent_back_until_it_is_repaired(self):
        status = self.run_agent({"calls": [call("write_file", path="a.py", content="print(y)\n")]}, {"text": "done"},
                                {"calls": [call("write_file", path="a.py", content="y = 1\nprint(y)\n")]}, {"text": "now it is"}, auto_edit=True)
        self.assertEqual(status, "")
        self.assertTrue(any(m.get("auto") and "'y' is not defined" in m["content"] for m in self.history))
        self.assertEqual(self.fake.replies, [])

    def test_gives_up_and_tells_the_user(self):
        broken = [reply for n in range(agent_module.MAX_CHECKS + 1)
                  for reply in ({"calls": [call("write_file", path="a.py", content="print(y%d)\n" % n)]}, {"text": "done"})]
        self.assertIn("พัง", self.run_agent(*broken, auto_edit=True))
        self.assertEqual(self.fake.replies, [])


if __name__ == "__main__":
    unittest.main()
