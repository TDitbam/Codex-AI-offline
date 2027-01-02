"""How well does opencode work with a model of Ollama on this PC? Small jobs in throw-away folders, checked afterwards.

    python tools/bench_opencode.py --exe path/to/opencode.exe [--model qwen3.5:4b] [--only bug,rename] [--limit 90]

Ollama must not use its full context: qwen3.5:4b then needs 14 GB and runs on the processor. Start one with
OLLAMA_CONTEXT_LENGTH=32768 and OLLAMA_HOST=127.0.0.1:11500 and give --url http://127.0.0.1:11500/v1.

Settings and sessions of opencode go to a throw-away folder. Only Ollama may be used.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LONG = "\n\n".join("def rule_%d(value):\n    if value > %d:\n        return value - %d\n    return value" % (n, n, n) for n in range(1, 91)) + "\n"

# name: (files, question, Python that fails when the job is not done)
JOBS = {
    "bug": ({"pages.py": "def page_count(items, size):\n    return items // size\n"},
            "page_count ใน pages.py นับหน้าสุดท้ายที่ไม่เต็มไม่ครบ แก้ให้ถูก",
            "from pages import page_count as p\nassert [p(0, 5), p(5, 5), p(6, 5), p(11, 5)] == [0, 1, 2, 3]"),
    "nested": ({"cart.py": "class Cart:\n    def __init__(self):\n        self.items = []\n\n    def add(self, price, count):\n"
                           "        for _ in range(count):\n            if price > 0:\n                self.items.append(price)\n\n"
                           "    def total(self):\n        result = 0\n        for price in self.items:\n            if price > 100:\n"
                           "                result += price\n            else:\n                result += price\n        return result\n"},
               "ใน cart.py ให้ total ลดราคา 10% เฉพาะสินค้าที่ราคาเกิน 100 ต่อชิ้น",
               "from cart import Cart\nc = Cart(); c.add(200, 2); c.add(100, 1)\nassert abs(c.total() - 460) < 1e-6"),
    "thai": ({"hello.py": "def greet(name):\n    return 'สวัสดี ' + name\n\n\ndef bye(name):\n    return 'ลาก่อน ' + name\n"},
             "แก้ hello.py ให้ greet ลงท้ายด้วย ' ครับ' แต่ bye เหมือนเดิม",
             "from hello import greet, bye\nassert greet('เอ') == 'สวัสดี เอ ครับ' and bye('เอ') == 'ลาก่อน เอ'"),
    "rename": ({"tax.py": "def calc(x):\n    return x * 0.07\n", "bill.py": "from tax import calc\n\n\ndef bill(x):\n    return x + calc(x)\n",
                "report.py": "import tax\n\n\ndef line(x):\n    return 'VAT %.2f' % tax.calc(x)\n"},
               "เปลี่ยนชื่อฟังก์ชัน calc ใน tax.py เป็น vat และแก้ทุกไฟล์ที่เรียกใช้",
               "import tax, bill, report\nassert not hasattr(tax, 'calc') and bill.bill(100) == 107 and report.line(100) == 'VAT 7.00'"),
    "create": ({"README.md": "# tools\n"},
               "สร้างไฟล์ slug.py มีฟังก์ชัน slugify(text) แปลงเป็นตัวพิมพ์เล็ก ให้ทุกอย่างที่ไม่ใช่ a-z 0-9 กลายเป็น - ตัวเดียว และไม่มี - ที่หัวหรือท้าย",
               "from slug import slugify as s\nassert s('  Hello,  World! ') == 'hello-world' and s('A--b_9') == 'a-b-9'"),
    "json": ({"config.json": '{\n  "name": "demo",\n  "server": {\n    "port": 8000,\n    "debug": true\n  }\n}\n'},
             "ใน config.json เปลี่ยน port เป็น 9000 ปิด debug และเพิ่ม host เป็น 127.0.0.1 ใน server",
             "import json\nd = json.load(open('config.json', encoding='utf-8'))\n"
             "assert d == {'name': 'demo', 'server': {'port': 9000, 'debug': False, 'host': '127.0.0.1'}}"),
    "long": ({"rules.py": LONG},
             "ใน rules.py ให้ rule_57 คืนค่า 0 เมื่อ value ติดลบ ฟังก์ชันอื่นห้ามเปลี่ยน",
             "import rules\nassert rules.rule_57(-5) == 0 and rules.rule_57(60) == 3 and rules.rule_57(10) == 10\n"
             "assert all(getattr(rules, 'rule_%d' % n)(-5) == -5 for n in range(1, 91) if n != 57)"),
}

# The start of a night: a project without tests must not be a reason to stop.
JOBS = {**JOBS, "tests": (
    {"calc.py": "def add(a, b):\n    return a + b\n\n\ndef divide(a, b):\n    return a / b\n\n\ndef average(values):\n    return sum(values) / (len(values) - 1)\n"},
    "โปรเจกต์นี้ยังไม่มีเทสต์ เขียน test_calc.py ด้วย unittest ให้ครบทุกฟังก์ชัน รัน python -m unittest แล้วแก้บั๊กที่เจอในโค้ดจนผ่าน",
    "import unittest, calc\nassert calc.average([2, 4, 6]) == 4\nfound = unittest.defaultTestLoader.discover('.')\nassert found.countTestCases() >= 3\n"
    "assert unittest.TextTestRunner(stream=sys.stderr).run(found).wasSuccessful()")}
CONFIG = {
    "$schema": "https://opencode.ai/config.json", "update": "disable", "formatter": False, "automations": False, "snapshots": False,
    "policies": [{"action": "provider.use", "resource": "*", "effect": "deny"}, {"action": "provider.use", "resource": "ollama", "effect": "allow"}],
    "permissions": [{"action": action, "resource": resource, "effect": effect} for action, resource, effect in (
        ("*", "*", "allow"), ("external_directory", "*", "deny"), ("shell", "git push *", "deny"), ("webfetch", "*", "deny"), ("websearch", "*", "deny"),
        ("question", "*", "deny"), ("execute", "*", "deny"), ("opencode_api", "*", "deny"))],
}


def environment(home):
    env = {**os.environ, "PYTHONUTF8": "1"}
    for name in ("CONFIG", "DATA", "CACHE", "STATE"):
        env["XDG_%s_HOME" % name] = str(home / name.lower())
    return env


def kill(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        process.kill()


def work(exe, name, model, home, limit, log):
    """(passed or None when the time ran out, seconds, why, events)"""
    files, question, check = JOBS[name]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root = Path(folder)
        for path, text in files.items():
            (root / path).write_text(text, encoding="utf-8", newline="\n")
        started, late = time.monotonic(), False
        with open(log, "wb") as output:
            process = subprocess.Popen([exe, "run", "--standalone", "--auto", "--format", "json", "--model", "ollama/" + model, question], cwd=root,
                                       env=environment(home), stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
            try:
                code = process.wait(limit)
            except subprocess.TimeoutExpired:
                code, late = None, True
                kill(process)
                process.wait(10)
        seconds = time.monotonic() - started
        done = subprocess.run([sys.executable, "-X", "utf8", "-c", "import sys; sys.path.insert(0, '.')\n" + check], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", timeout=20)
        why = "" if done.returncode == 0 else (done.stderr.strip().splitlines() or ["failed"])[-1]
        if late:
            return None, seconds, "stopped after %d s; the files are %s" % (limit, "right" if not why else "not right"), 0
        return not why, seconds, why or ("exit code %s" % code if code else ""), sum(1 for _line in open(log, "rb"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True)
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--only", default="")
    parser.add_argument("--limit", type=float, default=90)
    parser.add_argument("--url", default="http://127.0.0.1:11434/v1", help="an Ollama whose OLLAMA_CONTEXT_LENGTH fits the graphics card")
    parser.add_argument("--num-ctx", type=int, default=32768)
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--logs", default="", help="keep what opencode said in this folder")
    options = parser.parse_args()
    names = [name for name in options.only.split(",") if name] or list(JOBS)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        home, logs = Path(folder), Path(options.logs or folder)
        (home / "config/opencode").mkdir(parents=True)
        (home / "config/opencode/opencode.json").write_text(json.dumps({**CONFIG, "providers": {"ollama": {
            "settings": {"baseURL": options.url}, "models": {options.model: {
                "limit": {"context": options.num_ctx, "output": 8192}, "body": {} if options.think else {"reasoning_effort": "none"}}}}}}), encoding="utf-8")
        results = []
        for name in names:
            passed, seconds, why, events = work(options.exe, name, options.model, home, options.limit, logs / ("opencode-%s.log" % name))
            results.append(passed)
            print("%-5s %-8s %5.1f s  %d events  %s" % ("TIME" if passed is None else "ok" if passed else "FAIL", name, seconds, events, why), flush=True)
        print("opencode with %s: %d / %d passed" % (options.model, sum(map(bool, results)), len(results)))


if __name__ == "__main__":
    main()
