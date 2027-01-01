"""Chat text for QML: split into prose and code, and colour code."""
import re

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([^\s`]*)[^`]*$")


def safe_markdown(text):
    """Markdown without pictures or raw HTML: both could load things from the internet."""
    parts = re.split(r"(`+[^`\n]+`+)", text)
    for i in range(0, len(parts), 2):
        parts[i] = parts[i].replace("![", "[").replace("<", "&lt;")
    return "".join(parts)


def segments(text):
    """[{code, lang, body}] in order. An unfinished block (still streaming) counts as code."""
    result, lines, fence, lang = [], [], None, ""

    def flush(code):
        body = "\n".join(lines)
        body = body if code else safe_markdown(body.strip())
        if body or code:
            result.append({"code": code, "lang": lang if code else "", "body": body})
        lines.clear()

    for line in text.split("\n"):
        match = _FENCE.match(line)
        if fence is None and match:
            flush(False)
            fence, lang = match.group(1), match.group(2)
        elif fence is not None and match and not match.group(2) and match.group(1).startswith(fence):
            flush(True)
            fence = None
        else:
            lines.append(line)
    flush(fence is not None)
    return result


_KEYWORDS = (
    "abstract and as assert async await break case catch class const continue def default del delete do elif else "
    "enum except export extends extern false False final finally fn for foreach from func function global if impl "
    "implements import in include instanceof interface is lambda let match mod mut namespace new nil None nonlocal "
    "not null or override package pass private protected pub public raise readonly required return self signal static "
    "struct super switch this throw throws trait true True try type typedef typeof union unsafe use using var "
    "virtual void volatile where while with yield property bool int float double string str"
)
_HASH = {"py", "python", "sh", "bash", "ps1", "powershell", "yaml", "yml", "toml", "rb", "ruby", "r", "ini", "cfg", "gitignore"}
_PLAIN = {"", "txt", "text", "md", "markdown", "log", "csv", "output"}


def _format(color, italic=False):
    result = QTextCharFormat()
    result.setForeground(QColor(color))
    result.setFontItalic(italic)
    return result


class Highlighter(QSyntaxHighlighter):
    """One simple highlighter for all languages: keywords, calls, numbers, strings, comments."""

    def __init__(self, document, language):
        super().__init__(document)
        self.set_language(language)

    def set_language(self, language):
        language = (language or "").lower()
        comment = r"#.*" if language in _HASH else r"--.*" if language in ("sql", "lua") else r"//.*|/\*.*?\*/"
        words = "|".join(_KEYWORDS.split())
        # One pattern, so a # inside a string is not taken for a comment.
        self._pattern = None if language in _PLAIN else QRegularExpression(
            r"(?<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`[^`]*`)"
            r"|(?<comment>" + comment + r")"
            r"|(?<number>\b(?:0[xX][0-9a-fA-F]+|\d[\d_]*(?:\.\d+)?)\b)"
            r"|(?<keyword>\b(?:" + words + r")\b)"
            r"|(?<call>\b[A-Za-z_]\w*(?=\())")
        self._formats = {"string": _format("#9CD28A"), "comment": _format("#7C8796", True),
                         "number": _format("#F2B36D"), "keyword": _format("#7FB4FF"), "call": _format("#D9B8FF")}
        self.rehighlight()

    def highlightBlock(self, text):
        if self._pattern is None or len(text) > 5000:
            return
        matches = self._pattern.globalMatch(text)
        while matches.hasNext():
            match = matches.next()
            for name, style in self._formats.items():
                if match.capturedLength(name) > 0:
                    self.setFormat(match.capturedStart(name), match.capturedLength(name), style)
                    break
