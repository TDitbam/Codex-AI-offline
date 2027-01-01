"""Which commands are still asked about when the user lets the AI run commands without asking.

A net for accidents, not a wall: a program that the AI wrote itself can do anything when it runs.
When in doubt it asks.
"""
import re

# A name that stands alone, so "model" or "--rm-dist" do not count.
_WORD = r"(?<![\w.\-])(?:%s)(?![\w\-])"
# The first word of a command.
_START = r"(?:^|[;|&({\n])\s*&?\s*[\"']?(?:%s)(?:\.exe|\.com)?(?![\w\-])"
RISKS = [(reason, re.compile(pattern, re.I)) for reason, pattern in (
    ("ลบไฟล์", _WORD % "remove-item|ri|rm|rmdir|rd|del|erase|unlink|clear-content|clear-recyclebin|format-volume|clear-disk|diskpart"),
    ("ลบไฟล์", _START % "format|cipher"),
    ("ลบไฟล์", r"rmtree|os\.(?:remove|unlink|rmdir)|\.unlink\(|\]::delete|\.delete\(|unlinkSync|rmSync"),
    ("ทิ้งงานใน Git", r"\bgit\b[^;|\n]*\s(?:clean|reset|restore|checkout|switch|stash|rebase|filter-branch|gc|branch\s+(?:-\w*d|--delete)|tag\s+(?:-d|--delete))(?![\w\-])"),
    ("ส่งข้อมูลออกนอกเครื่อง", r"\bgit\b[^;|\n]*\s(?:push|remote|send-email)(?![\w\-])"),
    ("ส่งข้อมูลออกนอกเครื่อง", _START % "gh"),
    ("ส่งข้อมูลออกนอกเครื่อง", r"\b(?:npm|yarn|pnpm|cargo|poetry|uv|twine|dotnet\s+nuget|docker)\s+(?:publish|upload|push)\b"),
    ("ใช้อินเทอร์เน็ต", _WORD % "invoke-webrequest|iwr|invoke-restmethod|irm|start-bitstransfer|curl|wget|ssh|scp|sftp|ftp|telnet|send-mailmessage"),
    ("ใช้อินเทอร์เน็ต", r"net\.webclient|net\.http|net\.sockets|https?://(?!(?:localhost|127\.0\.0\.1)(?![\w.]))"),
    ("ติดตั้งหรือถอนโปรแกรม", _WORD % "winget|choco|scoop|msiexec|install-module|install-package|uninstall-package|add-appxpackage|remove-appxpackage"),
    ("เปลี่ยนค่าของ Windows", _WORD % "reg|regedit|schtasks|sc|bcdedit|vssadmin|icacls|takeown|netsh|setx|set-executionpolicy|new-service|set-service|stop-service|"
                               "register-scheduledtask|set-mppreference|add-mppreference|new-localuser|set-acl"),
    ("เปลี่ยนค่าของ Windows", r"\bhk(?:lm|cu|cr|u):|\bhkey_|registry::|\bnet\s+(?:user|localgroup|share|stop)\b"),
    ("ปิดโปรแกรมหรือเครื่อง", _WORD % "shutdown|restart-computer|stop-computer|logoff|stop-process|spps|kill|taskkill"),
    ("ขอสิทธิ์ admin", r"\brunas\b|(?<![\w\-])sudo(?![\w\-])"),
    ("อ่านไม่ออกว่าจะทำอะไร", r"(?<![\w\-])-e(?:c|nc\w*)\b|frombase64string|(?<![\w\-])(?:iex|invoke-expression)(?![\w\-])|`\w|\^\w"),
    ("ยุ่งกับที่นอกโปรเจกต์", r"\.\.(?:[\\/]|\s|$)|\$env:|\$\{env:|\$home\b|\$profile\b|%\w+%|(?<![\w])~(?:[\\/]|\s|$)|\\\\[\w.]|getfolderpath"),
)]
_DRIVE = re.compile(r"(?<![a-z])[a-z]:(?!:)", re.I)


def risk(command, root):
    """Why ``command`` must be asked about, or ""."""
    for reason, pattern in RISKS:
        if pattern.search(command):
            return reason
    text, inside = command.replace("/", "\\").lower(), str(root).replace("/", "\\").rstrip("\\").lower()
    for found in _DRIVE.finditer(text):
        rest = text[found.start():]
        if not rest.startswith(inside) or rest[len(inside):len(inside) + 1] not in ("", "\\", '"', "'", " ", ";", ")"):
            return "ยุ่งกับที่นอกโปรเจกต์"
    return ""
