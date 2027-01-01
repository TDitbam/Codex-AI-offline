"""Finding code by meaning, with an embedding model of Ollama. The index stays on this PC."""
import base64
import hashlib
import json
import os
from array import array
from math import sqrt, sumprod

from .workspace import CODE, ToolError

LINES, STEP = 40, 30        # lines of one piece, and where the next one starts
MAX_PIECES = 6000
MAX_CHARS = 2000            # of one piece
BATCH = 16
BEST = 6
TEXTS = CODE | {".md", ".txt", ".html", ".css", ".sql", ".sh", ".yaml", ".yml", ".toml", ".json"}


def _pack(vector):
    length = sqrt(sumprod(vector, vector)) or 1.0
    return base64.b64encode(array("f", [value / length for value in vector]).tobytes()).decode("ascii")


def _unpack(text):
    return array("f", base64.b64decode(text))


def _pieces(text):
    lines = text.split("\n")
    for start in range(0, max(len(lines) - (LINES - STEP), 1), STEP):
        body = "\n".join(lines[start:start + LINES])
        if body.strip():
            yield start + 1, body[:MAX_CHARS]


class Index:
    def __init__(self, workspace, client, model, folder, show=lambda text: None):
        self.workspace, self.client, self.model, self.show = workspace, client, model, show
        self.path = folder / (hashlib.sha256(("%s\n%s" % (workspace.root, model)).encode("utf-8")).hexdigest()[:24] + ".json")

    def _read(self):
        try:
            files = json.loads(self.path.read_text(encoding="utf-8"))["files"]
            return files if isinstance(files, dict) else {}
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def update(self, cancel):
        """{path: {stamp, pieces: [[line, vector]]}}; only new and changed files are read again."""
        old, files, todo, count = self._read(), {}, [], 0
        for path in self.workspace.file_names():
            if os.path.splitext(path)[1].lower() not in TEXTS:
                continue
            try:
                info = self.workspace.resolve(path).stat()
                stamp = [info.st_mtime_ns, info.st_size]
                if path in old and old[path].get("stamp") == stamp:
                    files[path] = old[path]
                    count += len(old[path]["pieces"])
                    continue
                if info.st_size > 400_000:
                    continue
                pieces = list(_pieces(self.workspace.load(path).text))
            except (ToolError, OSError):
                continue
            count += len(pieces)
            if count > MAX_PIECES:
                break
            files[path] = {"stamp": stamp, "pieces": []}
            todo += [(path, line, body) for line, body in pieces]
        for start in range(0, len(todo), BATCH):
            self.show("กำลังทำดัชนีโค้ด %d%%" % (start * 100 // len(todo)))
            part = todo[start:start + BATCH]
            vectors = self.client.embed(self.model, ["%s\n%s" % (path, body) for path, _line, body in part], cancel)
            for (path, line, _body), vector in zip(part, vectors, strict=True):
                files[path]["pieces"].append([line, _pack(vector)])
        if todo or files.keys() != old.keys():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"files": files}), encoding="utf-8")
            os.replace(temporary, self.path)
        return files

    def search(self, query, cancel):
        """The pieces of code nearest to ``query``, as text for the model."""
        if not query.strip():
            raise ToolError("query is empty")
        files = self.update(cancel)
        wanted = _unpack(_pack(self.client.embed(self.model, [query], cancel)[0]))
        found = []
        for path, entry in files.items():
            cancel.check()
            for line, vector in entry["pieces"]:
                vector = _unpack(vector)
                if len(vector) == len(wanted):
                    found.append((sumprod(vector, wanted), path, line))
        found.sort(reverse=True)
        parts = []
        for score, path, line in found[:BEST]:
            try:
                lines = self.workspace.load(path).text.split("\n")[line - 1:line - 1 + LINES]
            except (ToolError, OSError):
                continue
            parts.append("%s, from line %d (likeness %.2f)\n%s" % (path, line, score, "\n".join(lines)[:MAX_CHARS]))
        return "\n\n---\n\n".join(parts) or "Nothing to search in."
