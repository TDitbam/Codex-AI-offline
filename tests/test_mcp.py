import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from codex_offline.core.complete import clean
from codex_offline.core.mcp import Servers, create_config, read_config
from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.project import hook_command
from codex_offline.core.workspace import ToolError

SERVER = r'''
import json, sys, time
def send(**message): print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)
print("starting up, not JSON", flush=True)
for line in sys.stdin:
    message = json.loads(line)
    method, number = message.get("method"), message.get("id")
    if method == "initialize":
        send(id=77, method="roots/list")
        send(id=number, result={"protocolVersion": "2025-06-18", "capabilities": {}})
    elif method == "tools/list":
        send(id=number, result={"tools": [{"name": "say-it", "description": "Says it", "inputSchema": {"type": "object"}}, {"name": "slow"}, {"bad": 1}]})
    elif method == "tools/call" and message["params"]["name"] == "slow":
        time.sleep(30)
    elif method == "tools/call":
        said = message["params"]["arguments"]
        send(id=number, result={"content": [{"type": "text", "text": "said %s" % said.get("text")}, {"type": "image"}], "isError": said.get("text") == "bad"})
'''


class Mcp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder, self.cancel = Path(folder.name), CancelToken()
        (self.folder / "server.py").write_text(SERVER, encoding="utf-8")
        self.servers = Servers(self.folder / "mcp.json")
        self.addCleanup(self.servers.close)

    def config(self, **servers):
        (self.folder / "mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")

    def good(self):
        return {"command": sys.executable, "args": ["-X", "utf8", str(self.folder / "server.py")]}

    def test_tools(self):
        self.config(**{"my server": self.good(), "gone": {"command": "no-such-program-here"}, "off": {"command": "x", "disabled": True}})
        problems = self.servers.start(self.folder, self.cancel)
        self.assertEqual(len(problems), 1)
        self.assertIn("gone", problems[0])
        tools = self.servers.tools()
        self.assertEqual([tool[0]["function"]["name"] for tool in tools], ["mcp_my_server_say_it", "mcp_my_server_slow"])
        _definition, server, name = tools[0]
        self.assertEqual(server.call(name, {"text": "สวัสดี"}, self.cancel), "said สวัสดี\n(image, not shown)")
        with self.assertRaisesRegex(ToolError, "said bad"):
            server.call(name, {"text": "bad"}, self.cancel)

    def test_stop_and_restart(self):
        self.config(one=self.good())
        self.assertEqual(self.servers.start(self.folder, self.cancel), [])
        server = self.servers.servers[0]
        self.assertEqual(self.servers.start(self.folder, self.cancel), [])
        self.assertIs(self.servers.servers[0], server)
        threading.Timer(0.3, self.cancel.set).start()
        with self.assertRaises(Cancelled):
            server.call("slow", {}, self.cancel)
        self.servers.close()
        end = time.monotonic() + 5
        while server.alive and time.monotonic() < end:
            time.sleep(0.02)
        with self.assertRaises(ToolError):
            server.call("say-it", {}, CancelToken())

    def test_config(self):
        path = self.folder / "mcp.json"
        self.assertEqual(read_config(path), {})
        create_config(path)
        self.assertEqual(read_config(path), {})     # the example is off
        path.write_text("{", encoding="utf-8")
        with self.assertRaises(ToolError):
            read_config(path)


class Small(unittest.TestCase):
    def test_completion_is_cleaned(self):
        for reply, before, after, wanted in (
                ("```py\ndef a(): pass\n```", "def a", "", "(): pass"), ("return x)", "", ")\n", "return x"), ("return x", "    ", "", "return x"),
                ("\n", "x", "", ""), ("y", "x = ", "y\n", ""), ("x\n" * 30, "", "", "\n".join("x" * 12))):
            self.assertEqual(clean(reply, before, after), wanted, reply)

    def test_hook_quotes_the_file(self):
        self.assertEqual(hook_command("fmt {file}", "a'; rm x"), "fmt 'a''; rm x'")


if __name__ == "__main__":
    unittest.main()
