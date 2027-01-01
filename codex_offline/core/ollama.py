"""Small Ollama client (standard library only), based on Streamer Suite's core/local_ai.py.

Only loopback addresses are accepted and Ollama's cloud models are hidden, so
code never leaves this PC.
"""
import http.client
import ipaddress
import json
import os
import socket
import threading
import urllib.parse

DEFAULT_URL = "http://127.0.0.1:11434"


class OllamaError(RuntimeError):
    """Ollama answered with an error."""


class OllamaUnavailable(OllamaError):
    """Ollama could not be reached."""


class Cancelled(Exception):
    """The user pressed Stop."""


class CancelToken:
    """A stop flag that can also interrupt a blocking call at once."""

    def __init__(self):
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._callbacks = []

    def set(self):
        with self._lock:
            self._event.set()
            callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            callback()

    def is_set(self):
        return self._event.is_set()

    def check(self):
        if self._event.is_set():
            raise Cancelled()

    def on_cancel(self, callback):
        with self._lock:
            if not self._event.is_set():
                self._callbacks.append(callback)
                return
        callback()

    def forget(self, callback):
        with self._lock:
            if callback in self._callbacks:
                self._callbacks.remove(callback)


def parse_url(url):
    """(host, port) of a local Ollama server."""
    url = (url or "").strip() or DEFAULT_URL
    if "://" not in url:
        url = "http://" + url
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    try:
        local = host == "localhost" or ipaddress.ip_address(host).is_loopback
        port = parts.port or 11434
    except ValueError:
        local, port = False, 0
    if parts.scheme != "http" or not local:
        raise ValueError("ใช้ได้เฉพาะ Ollama ในเครื่องนี้ เช่น http://127.0.0.1:11434")
    return host, port


def is_cloud(model):
    """Ollama can list models that run on its servers; those are not offline."""
    name = model.get("name", "")
    return bool(model.get("remote_host") or model.get("remote_model")) or name.endswith(("-cloud", ":cloud"))


class OllamaClient:
    def __init__(self, url=DEFAULT_URL):
        self.host, self.port = parse_url(url)
        self.embedder = ""      # an embedding model, found by models()

    def _open(self, method, path, body, timeout, cancel=None):
        """Returns (response, close). Talks to the socket directly: no system proxy."""
        connection = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        abort = None
        try:
            connection.connect()
            sock = connection.sock

            def abort():
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                    if os.name == "nt":
                        # Windows does not wake a waiting recv() on shutdown, only on close.
                        socket.close(sock.detach())
                except OSError:
                    pass

            if cancel is not None:
                cancel.on_cancel(abort)
            data = None if body is None else json.dumps(body).encode("utf-8")
            connection.request(method, path, data, {"Content-Type": "application/json"})
            response = connection.getresponse()
        except (OSError, http.client.HTTPException) as error:
            connection.close()
            if cancel is not None:
                if abort is not None:
                    cancel.forget(abort)
                cancel.check()
            raise OllamaUnavailable("ติดต่อ Ollama ไม่ได้ที่ %s:%s" % (self.host, self.port)) from error

        def close():
            if cancel is not None:
                cancel.forget(abort)
            response.close()
            connection.close()

        if response.status != 200:
            try:
                detail = json.loads(response.read().decode("utf-8")).get("error", "")
            except (ValueError, OSError, AttributeError, http.client.HTTPException):
                detail = ""
            close()
            raise OllamaError(detail or "Ollama ตอบ HTTP %s" % response.status)
        return response, close

    def models(self, timeout=5.0):
        """Installed local models: [{name, tools, thinking, vision, insert, size}]."""
        response, close = self._open("GET", "/api/tags", None, timeout)
        try:
            reply = json.loads(response.read().decode("utf-8"))
        except (ValueError, OSError, http.client.HTTPException) as error:
            raise OllamaError("อ่านรายชื่อโมเดลไม่ได้") from error
        finally:
            close()
        result = []
        for model in reply.get("models") or []:
            if not model.get("name") or is_cloud(model):
                continue
            # Older servers do not report capabilities: assume the best and let chat() say no.
            abilities = model.get("capabilities") or ["completion", "tools"]
            if "embedding" in abilities and not self.embedder:
                self.embedder = model["name"]
            if "completion" in abilities:
                result.append({"name": model["name"], "size": model.get("size", 0),
                               "tools": "tools" in abilities, "thinking": "thinking" in abilities,
                               "vision": "vision" in abilities, "insert": "insert" in abilities})
        return sorted(result, key=lambda m: m["name"])

    def _post(self, path, body, timeout, cancel):
        response, close = self._open("POST", path, body, timeout, cancel)
        try:
            reply = json.loads(response.read().decode("utf-8"))
        except (OSError, ValueError, http.client.HTTPException) as error:
            if cancel is not None:
                cancel.check()
            raise OllamaError("การเชื่อมต่อกับ Ollama ขาดกลางทาง") from error
        finally:
            close()
        if cancel is not None:
            cancel.check()
        return reply

    def generate(self, model, prompt, suffix, options, cancel=None):
        """Text between ``prompt`` and ``suffix``; only for models with the ability "insert"."""
        return str(self._post("/api/generate", {"model": model, "prompt": prompt, "suffix": suffix, "stream": False, "options": options,
                                                "keep_alive": "30m"}, 60, cancel).get("response") or "")

    def embed(self, model, texts, cancel=None):
        vectors = self._post("/api/embed", {"model": model, "input": texts, "truncate": True}, 300, cancel).get("embeddings") or []
        if len(vectors) != len(texts):
            raise OllamaError("โมเดลทำดัชนีตอบไม่ครบ")
        return vectors

    def unload(self, model):
        """Free the graphics memory; the next question loads the model again."""
        response, close = self._open("POST", "/api/generate", {"model": model, "keep_alive": 0}, 30)
        try:
            response.read()
        finally:
            close()

    def chat(self, model, messages, tools=None, options=None, think=None,
             on_text=None, on_thinking=None, cancel=None, timeout=600.0):
        """Stream one answer. Returns (assistant message, statistics)."""
        body = {"model": model, "messages": messages, "stream": True, "keep_alive": "30m", "options": options or {}}
        if tools:
            body["tools"] = tools
        if think is not None:
            body["think"] = think
        response, close = self._open("POST", "/api/chat", body, timeout, cancel)
        text, thinking, calls, stats = [], [], [], None
        try:
            for line in response:
                if cancel is not None:
                    cancel.check()
                if not line.strip():
                    continue
                chunk = json.loads(line.decode("utf-8"))
                if chunk.get("error"):
                    raise OllamaError(str(chunk["error"]))
                message = chunk.get("message") or {}
                if message.get("thinking"):
                    thinking.append(message["thinking"])
                    if on_thinking:
                        on_thinking(message["thinking"])
                if message.get("content"):
                    text.append(message["content"])
                    if on_text:
                        on_text(message["content"])
                calls.extend(message.get("tool_calls") or ())
                if chunk.get("done"):
                    stats = chunk
                    break
        except (OSError, ValueError, http.client.HTTPException) as error:
            if cancel is not None:
                cancel.check()
            raise OllamaError("การเชื่อมต่อกับ Ollama ขาดกลางทาง") from error
        finally:
            close()
        if cancel is not None:
            cancel.check()
        if stats is None:
            raise OllamaError("การเชื่อมต่อกับ Ollama ขาดกลางทาง")
        answer = {"role": "assistant", "content": "".join(text)}
        if thinking:
            answer["thinking"] = "".join(thinking)
        if calls:
            answer["tool_calls"] = calls
        return answer, {key: stats.get(key) for key in
                        ("done_reason", "prompt_eval_count", "eval_count", "eval_duration")}
