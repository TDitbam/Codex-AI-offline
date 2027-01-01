"""Tools of other programs over the Model Context Protocol (stdio servers only).

The servers are programs the user wrote into mcp.json; they run with the user's
rights and may use the internet. What they say about their own tools is not
trusted: every call is shown to the user first.
"""
import json
import logging
import re
import shutil
import subprocess
import threading
from pathlib import Path

from .. import __version__
from .process import NO_WINDOW, popen
from .workspace import ToolError

log = logging.getLogger("codex")
START_TIMEOUT, CALL_TIMEOUT = 30, 180
MAX_TOOLS = 20          # more only confuses small models
MAX_RESULT = 20_000
EXAMPLE = {"mcpServers": {"example": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-everything"], "disabled": True}}}


def read_config(path):
    """{name: entry} of the servers that are turned on. ToolError if the file is broken."""
    try:
        servers = json.loads(Path(path).read_text(encoding="utf-8-sig")).get("mcpServers")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError) as error:
        raise ToolError("อ่าน mcp.json ไม่ได้: %s" % error) from error
    if not isinstance(servers, dict):
        raise ToolError("mcp.json ต้องมี mcpServers")
    return {str(name): entry for name, entry in servers.items()
            if isinstance(entry, dict) and isinstance(entry.get("command"), str) and not entry.get("disabled")}


def create_config(path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(EXAMPLE, indent=2) + "\n", encoding="utf-8")


class Server:
    def __init__(self, name, entry, folder):
        self.name, self.tools = name, []
        self._waiting, self._lock, self._number = {}, threading.Lock(), 0
        program = shutil.which(entry["command"]) or entry["command"]    # finds npx.cmd
        env = {str(key): str(value) for key, value in (entry.get("env") or {}).items()}
        try:
            self._process = popen([program, *map(str, entry.get("args") or [])], env, cwd=folder, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **NO_WINDOW)
        except OSError as error:
            raise ToolError("เปิด MCP %s ไม่ได้: %s" % (name, error)) from error
        threading.Thread(target=self._read, name="mcp " + name, daemon=True).start()
        try:
            self._ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "codex-ai-offline", "version": __version__}}, START_TIMEOUT)
            self._send({"method": "notifications/initialized"})
            cursor = None
            while len(self.tools) < 200:
                page = self._ask("tools/list", {"cursor": cursor} if cursor else {}, START_TIMEOUT)
                self.tools += [tool for tool in page.get("tools") or [] if isinstance(tool, dict) and isinstance(tool.get("name"), str)]
                cursor = page.get("nextCursor")
                if not cursor:
                    break
        except BaseException:
            self.close()
            raise

    @property
    def alive(self):
        return self._process.poll() is None

    def _send(self, message):
        try:
            with self._lock:
                self._process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode("utf-8") + b"\n")
                self._process.stdin.flush()
        except (OSError, ValueError) as error:
            raise ToolError("MCP %s ปิดไปแล้ว" % self.name) from error

    def _read(self):
        for line in self._process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue    # some servers print other things
            if not isinstance(message, dict):
                continue
            if "method" in message:
                if "id" in message:     # we offer nothing but must answer
                    known = message["method"] == "ping"
                    try:
                        self._send({"id": message["id"], **({"result": {}} if known else {"error": {"code": -32601, "message": "not supported"}})})
                    except ToolError:
                        break
                continue
            box = self._waiting.get(message.get("id"))
            if box is not None:
                box["answer"] = message
                box["done"].set()
        self._process.stdout.close()
        for box in list(self._waiting.values()):
            box["done"].set()

    def _ask(self, method, params, timeout, cancel=None):
        with self._lock:
            self._number += 1
            number = self._number
        box = self._waiting[number] = {"done": threading.Event(), "answer": None}
        try:
            self._send({"id": number, "method": method, "params": params})
            if cancel is not None:
                cancel.on_cancel(box["done"].set)
            finished = box["done"].wait(timeout)
        finally:
            del self._waiting[number]
            if cancel is not None:
                cancel.forget(box["done"].set)
        if box["answer"] is None:
            if cancel is not None and cancel.is_set():
                self._send({"method": "notifications/cancelled", "params": {"requestId": number}})
                cancel.check()
            raise ToolError("MCP %s %s" % (self.name, "ปิดไปแล้ว" if finished else "ไม่ตอบในเวลาที่กำหนด"))
        if "error" in box["answer"]:
            error = box["answer"]["error"]
            raise ToolError("MCP %s: %s" % (self.name, error.get("message") if isinstance(error, dict) else error))
        result = box["answer"].get("result")
        return result if isinstance(result, dict) else {}

    def call(self, tool, arguments, cancel):
        result = self._ask("tools/call", {"name": tool, "arguments": arguments}, CALL_TIMEOUT, cancel)
        parts = [part.get("text") if part.get("type") == "text" else "(%s, not shown)" % part.get("type")
                 for part in result.get("content") or [] if isinstance(part, dict)]
        text = "\n".join(str(part) for part in parts)[:MAX_RESULT] or "(no output)"
        if result.get("isError"):
            raise ToolError(text)
        return text

    def close(self):
        if self.alive:
            self._process.kill()
        try:
            self._process.stdin.close()
        except OSError:
            pass
        self._process.wait(5)


class Servers:
    """All servers of mcp.json. Started at the first question, kept until the file changes or the app ends."""

    def __init__(self, path):
        self.path, self.servers, self._config, self._folder = Path(path), [], None, None

    def start(self, folder, cancel):
        """Problems as texts; servers that work are in ``servers``."""
        config = read_config(self.path)
        if config == self._config and folder == self._folder and all(server.alive for server in self.servers):
            return []
        self.close()
        problems = []
        for name, entry in config.items():
            cancel.check()
            try:
                self.servers.append(Server(name, entry, folder))
            except ToolError as error:
                problems.append(str(error))
        # A server that did not start is tried again with the next question.
        self._config, self._folder = None if problems else config, folder
        return problems

    def tools(self):
        """[(definition for the model, server, real name)], with names that are safe and unique."""
        result, used = [], set()
        for server in self.servers:
            for tool in server.tools:
                name = re.sub(r"\W+", "_", "mcp_%s_%s" % (server.name, tool["name"]), flags=re.A)[:60]
                schema = tool.get("inputSchema")
                if name in used or len(result) >= MAX_TOOLS:
                    continue
                used.add(name)
                result.append(({"type": "function", "function": {
                    "name": name, "description": str(tool.get("description") or tool["name"])[:600],
                    "parameters": schema if isinstance(schema, dict) else {"type": "object", "properties": {}}}}, server, tool["name"]))
        return result

    def close(self):
        for server in self.servers:
            server.close()
        self.servers, self._config = [], None
