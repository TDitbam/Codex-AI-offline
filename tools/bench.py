"""How well does the agent really work with a model on this PC?

Gives the agent small jobs in throw-away folders and checks the files afterwards.
Commands of the AI are refused; the checks run the code it wrote.

    python tools/bench.py [--model qwen3.5:4b] [--repeat 1] [--only name,name]

One job at a time on purpose: they share one graphics card.
"""
import argparse
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from codex_offline.core.agent import Agent  # noqa: E402
from codex_offline.core.ollama import CancelToken, Cancelled, OllamaClient, OllamaError  # noqa: E402
from codex_offline.core.workspace import Workspace  # noqa: E402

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


def work(client, name, model, num_ctx, limit):
    """(passed or None when the time ran out, seconds, seconds the model wrote, problems, why it failed)"""
    files, question, check = JOBS[name]
    errors, writing, cancel = [], [0], CancelToken()

    def emit(kind, value):
        if kind == "stats":
            writing[0] += (value.get("eval_duration") or 0) / 1e9
        if kind == "tool" and not value["ok"]:
            errors.append("%s: %s" % (value["text"], value["detail"][:200]))

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, text in files.items():
            (root / path).write_text(text, encoding="utf-8", newline="\n")
        timer, started, why = threading.Timer(limit, cancel.set), time.monotonic(), ""
        timer.start()
        try:
            Agent(client, Workspace(root), emit, lambda request: False).run(
                [{"role": "user", "content": question}], model, num_ctx, cancel, client.think, auto_edit=True)
        except Cancelled:
            why = "stopped after %d s" % limit
        except OllamaError as error:
            why = str(error)
        finally:
            timer.cancel()
        seconds = time.monotonic() - started
        if cancel.is_set():
            return None, seconds, writing[0], errors, why
        if not why:
            try:
                done = subprocess.run([sys.executable, "-X", "utf8", "-c", "import sys; sys.path.insert(0, '.')\n" + check], cwd=root,
                                      capture_output=True, text=True, encoding="utf-8", timeout=20)
                why = "" if done.returncode == 0 else (done.stderr.strip().splitlines() or ["failed"])[-1]
            except subprocess.TimeoutExpired:
                why = "the check did not end"
    return not why, seconds, writing[0], errors, why


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--num-ctx", type=int, default=16384)
    parser.add_argument("--limit", type=float, default=60, help="seconds for one job")
    parser.add_argument("--only", default="")
    parser.add_argument("--json", default="", help="also write the results to this file")
    options = parser.parse_args()
    names = [name for name in options.only.split(",") if name] or list(JOBS)
    client = OllamaClient()
    found = {model["name"]: model for model in client.models()}
    if options.model not in found:
        parser.error("Ollama has: " + ", ".join(found))
    client.think = False if found[options.model]["thinking"] else None
    client.chat(options.model, [{"role": "user", "content": "hi"}], None, {"num_ctx": options.num_ctx, "num_predict": 1}, client.think)   # load it first
    results = []
    for _round in range(options.repeat):
        for name in names:
            passed, seconds, writing, errors, why = work(client, name, options.model, options.num_ctx, options.limit)
            results.append({"job": name, "passed": passed, "seconds": round(seconds, 1), "writing": round(writing, 1), "errors": errors, "why": why})
            print("%-5s %-8s %5.1f s (model %.1f s)  %d problems seen  %s" % (
                "TIME" if passed is None else "ok" if passed else "FAIL", name, seconds, writing, len(errors), why), flush=True)
            for error in errors:
                print("        " + error.replace("\n", " | ")[:220], flush=True)
    finished = [r for r in results if r["passed"] is not None]
    total, writing = sum(r["seconds"] for r in results), sum(r["writing"] for r in results)
    print("%s: %d / %d passed, %d not finished in time, %.0f s" % (
        options.model, sum(r["passed"] for r in finished), len(finished), len(results) - len(finished), total))
    if total > 2.5 * writing:
        print("The model wrote for only %.0f s. Another program may be using Ollama; the times say little." % writing)
    if options.json:
        Path(options.json).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
