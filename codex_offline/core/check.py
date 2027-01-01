"""Finds what a change broke, without running any code: syntax, unknown names, and names other files still use.

Small models often rename something in one place only and then say that all is done.
Only problems that were not there before the task are reported. When in doubt it says nothing.
"""
import ast
import builtins
import json
import symtable
import warnings
from pathlib import PurePosixPath

from .workspace import MAX_SEARCH_BYTES, ToolError, decode

KNOWN = set(dir(builtins)) | {"__file__", "__path__", "__builtins__", "__annotations__"}
MAX_PROBLEMS = 12


class Module:
    """One Python file. ``names`` is None when its names cannot be known for sure."""

    def __init__(self, text):
        self.tree, self.names, self.unknown, self.rebound, self.error = None, None, set(), set(), ""
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.tree = ast.parse(text)
                top = symtable.symtable(text, "file", "exec")
        except SyntaxError as error:
            self.error = "line %s: syntax error: %s" % (error.lineno, error.msg)
            return
        except (ValueError, RecursionError, MemoryError):
            return
        names, used, tables = set(), set(), [top]
        while tables:
            table = tables.pop()
            tables += table.get_children()
            for symbol in table.get_symbols():
                name = symbol.get_name()
                made = symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace() or symbol.is_annotated()
                if made and (table is top or symbol.is_declared_global()):
                    names.add(name)
                if symbol.is_assigned() or symbol.is_parameter():
                    self.rebound.add(name)
                if symbol.is_referenced() and (table is top or symbol.is_global()):
                    used.add(name)
        star = any(isinstance(node, ast.ImportFrom) and node.names[0].name == "*" for node in ast.walk(self.tree))
        if star or "__getattr__" in names or "globals()" in text:
            return
        self.names = names
        if "NameError" not in text:     # the file tries out names itself
            self.unknown = {name for name in used - names - KNOWN if name.isidentifier() and not name.startswith("__")}


def _target(path, module, level, exists):
    """The project's file for an import, or ""."""
    folder = PurePosixPath(path).parent
    starts = [folder, PurePosixPath(".")]
    if level:
        for _up in range(level - 1):
            folder = folder.parent
        starts = [folder]
    for start in starts:
        base = start.joinpath(*module.split(".")) if module else start
        for name in (base.as_posix() + ".py", (base / "__init__.py").as_posix()):
            if exists(name):
                return name
    return ""


def _python(path, load, exists):
    """{problem without line: line}"""
    module, found = load(path), {}
    if module is None or module.tree is None:
        return {module.error.split(": ", 1)[1]: module.error.split(":")[0]} if module is not None and module.error else {}
    aliases, stored = {}, set()
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Name) and node.id in module.unknown:
            found.setdefault("the name '%s' is not defined" % node.id, "line %d" % node.lineno)
        elif isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Load):
            stored.add(node.attr)
        elif isinstance(node, ast.Import):
            for item in node.names:
                if item.asname or "." not in item.name:
                    aliases[item.asname or item.name] = _target(path, item.name, 0, exists)
        elif isinstance(node, ast.ImportFrom):
            target = _target(path, node.module or "", node.level, exists)
            other = load(target) if target and target != path else None
            for item in node.names:
                inside = _target(path, ((node.module + ".") if node.module else "") + item.name, node.level, exists)
                if inside:
                    aliases[item.asname or item.name] = inside
                elif other is not None and other.names is not None and item.name not in other.names:
                    found.setdefault("'%s' does not exist in %s, but it is imported from there" % (item.name, target), "line %d" % node.lineno)
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and isinstance(node.ctx, ast.Load):
            target = aliases.get(node.value.id, "")
            if not target or target.endswith("__init__.py") or node.value.id in module.rebound or node.attr in stored or node.attr.startswith("__"):
                continue
            other = load(target)
            if other is not None and other.names is not None and node.attr not in other.names:
                found.setdefault("'%s' does not exist in %s, but %s.%s is used" % (node.attr, target, node.value.id, node.attr),
                                 "line %d" % node.lineno)
    return found


def _json(text):
    try:
        json.loads(text)
    except ValueError as error:
        return {"not valid JSON: %s" % getattr(error, "msg", error): "line %s" % getattr(error, "lineno", "?")}
    except RecursionError:
        pass
    return {}


def _text(raw):
    try:
        return decode(raw).text
    except ToolError:
        return None


def new_problems(workspace, cancel=None):
    """What the running task broke, as lines "file, line 3: ..."."""
    before, after = {}, {}
    for change in workspace.current_changes():
        before.setdefault(change.path, change.before)
        after[change.path] = None
    for path in after:
        try:
            after[path] = workspace.resolve(path).read_bytes()
        except (ToolError, OSError):
            pass        # gone again
    changed = [path for path in after if before[path] != after[path]]
    python = [path for path in changed if path.endswith(".py")]
    texts = {}
    if python:
        # Other files matter only when they mention a changed module.
        words = {PurePosixPath(path).stem if not path.endswith("__init__.py") else PurePosixPath(path).parent.name for path in python} - {""}
        names = [name for name in workspace.file_names() if name.endswith(".py")]
        for name in names:
            if cancel is not None:
                cancel.check()
            try:
                full = workspace.resolve(name)
                if full.stat().st_size <= MAX_SEARCH_BYTES:
                    texts[name] = _text(full.read_bytes())
            except (ToolError, OSError):
                continue
        looked = [name for name, text in texts.items() if name in python or text and any(word in text for word in words)]

    def look(overlay):
        known = {**texts, **{path: None if raw is None else _text(raw) for path, raw in overlay.items()}}
        modules = {}

        def load(path):
            if path not in modules:
                text = known.get(path)
                modules[path] = None if text is None else Module(text)
            return modules[path]

        found = {}
        for path in looked if python else ():
            if cancel is not None:
                cancel.check()
            found.update({(path, problem): line for problem, line in _python(path, load, lambda name: known.get(name) is not None).items()})
        for path in changed:
            if path.endswith(".json") and known.get(path) is not None:
                found.update({(path, problem): line for problem, line in _json(known[path]).items()})
        return found

    now = look({path: after[path] for path in changed})
    if not now:
        return []
    old = look({path: before[path] for path in changed})
    was_broken = {path for path, problem in old if "syntax error" in problem or "not valid JSON" in problem}
    return ["%s, %s: %s" % (path, line, problem) for (path, problem), line in now.items()
            if (path, problem) not in old and path not in was_broken][:MAX_PROBLEMS]
