"""Making pictures on this PC with stable-diffusion.cpp and the Z-Image-Turbo model.

The program comes with the installer. The model files are downloaded once, only
when the user presses the button; after that nothing here uses the internet.
"""
import hashlib
import io
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path

from .process import NO_WINDOW, popen
from .workspace import ToolError

HUB = "https://huggingface.co/%s/resolve/%s/%s"
# Fixed versions: (file name, address, size, SHA-256). All three are Apache 2.0.
MODELS = (
    ("z_image_turbo-Q4_0.gguf", HUB % ("leejet/Z-Image-Turbo-GGUF", "c61c0e422dc8b541b7548cf33a4ef8302b0f8085", "z_image_turbo-Q4_0.gguf"),
     3683370944, "2bc57986874c84f7ec6d02d9d7070a53b0029954a0e38a6e1342eb91095572f5"),
    ("Qwen3-4B-Instruct-2507-Q4_K_M.gguf", HUB % ("unsloth/Qwen3-4B-Instruct-2507-GGUF", "a06e946bb6b655725eafa393f4a9745d460374c9",
                                                  "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"),
     2497281120, "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"),
    ("ae.safetensors", HUB % ("Comfy-Org/z_image_turbo", "6fc90a3b1b653e935a0d175e260736de25b84df5", "split_files/vae/ae.safetensors"),
     335304388, "afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38"),
)
TOTAL = sum(size for _name, _url, size, _digest in MODELS)
SHAPES = {"square": (768, 768), "wide": (1024, 576), "tall": (576, 1024)}
STEPS = 8
TIMEOUT = 900


def engine():
    """The program that draws, or None."""
    root = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    program = root / "third_party/image/sd-cli.exe"
    return program if program.is_file() else None


def model_folder():
    """Beside Ollama's own folder: large files that are no settings."""
    return Path(os.environ.get("CODEX_IMAGE_MODELS") or Path.home() / "Codex-AI-models")


def missing(folder):
    """Models that are not there. Full size means complete: a download gets its name only after the check."""
    return [entry for entry in MODELS if not (folder / entry[0]).is_file() or (folder / entry[0]).stat().st_size != entry[2]]


def fetch(entry, folder, progress, cancel):
    """Download one file; goes on where a stopped download ended. ``progress(bytes)`` counts new bytes."""
    name, url, size, digest = entry
    folder.mkdir(parents=True, exist_ok=True)
    part, check = folder / (name + ".part"), hashlib.sha256()
    if part.is_file() and part.stat().st_size > size:
        part.unlink()
    done = 0
    if part.is_file():
        with open(part, "rb") as file:
            while block := file.read(1 << 22):
                cancel.check()
                check.update(block)
                done += len(block)
        progress(done)
    if done < size:
        request = urllib.request.Request(url, headers={"User-Agent": "downloader", **({"Range": "bytes=%d-" % done} if done else {})})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                if done and response.status != 206:     # the server starts over
                    progress(-done)
                    done, check = 0, hashlib.sha256()
                with open(part, "ab" if done else "wb") as file:
                    while block := response.read(1 << 20):
                        cancel.check()
                        file.write(block)
                        check.update(block)
                        done += len(block)
                        progress(len(block))
        except (urllib.error.URLError, OSError) as error:
            raise ToolError("ดาวน์โหลด %s ไม่สำเร็จ กดใหม่เพื่อโหลดต่อจากเดิม (%s)" % (name, error)) from error
    if done != size:
        raise ToolError("ดาวน์โหลด %s ยังไม่ครบ กดใหม่เพื่อโหลดต่อจากเดิม" % name)
    if check.hexdigest() != digest:
        part.unlink()
        raise ToolError("ไฟล์ %s ไม่ตรงกับต้นฉบับ จึงลบทิ้ง ลองดาวน์โหลดใหม่" % name)
    os.replace(part, folder / name)


def download(folder, show, cancel):
    """Get every missing model. ``show(percent)`` is called when the number changes."""
    wanted = missing(folder)
    need = sum(size for name, _url, size, _digest in wanted)
    folder.mkdir(parents=True, exist_ok=True)
    have = sum((folder / (entry[0] + ".part")).stat().st_size for entry in wanted if (folder / (entry[0] + ".part")).is_file())
    if shutil.disk_usage(folder).free < need - have + (1 << 30):
        raise ToolError("พื้นที่ว่างไม่พอ ต้องมีอย่างน้อย %.0f GB" % ((need - have) / 1e9 + 1))
    done, last = TOTAL - need, None

    def progress(count):
        nonlocal done, last
        done += count
        if last != done * 100 // TOTAL:
            last = done * 100 // TOTAL
            show(last)
    for entry in wanted:
        fetch(entry, folder, progress, cancel)


def draw(prompt, shape, target, cancel, show=lambda step: None, program=None, folder=None):
    """Make one picture and save it as the PNG ``target``. ``show(step)`` reports 1..STEPS."""
    program, folder = program or engine(), folder or model_folder()
    if program is None or missing(folder):
        raise ToolError("ยังไม่ได้ลงระบบสร้างรูป")
    width, height = SHAPES.get(shape, SHAPES["square"])
    target.parent.mkdir(parents=True, exist_ok=True)
    process = popen(
        [str(program), "--diffusion-model", str(folder / MODELS[0][0]), "--llm", str(folder / MODELS[1][0]), "--vae", str(folder / MODELS[2][0]),
         "-p", prompt, "--cfg-scale", "1.0", "--steps", str(STEPS), "-W", str(width), "-H", str(height),
         "--seed", str(random.randrange(1 << 31)), "--offload-to-cpu", "--diffusion-fa", "-o", str(target)],
        cwd=program.parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **NO_WINDOW)
    cancel.on_cancel(process.kill)
    timer = threading.Timer(TIMEOUT, process.kill)
    timer.start()
    tail = deque(maxlen=12)
    try:
        # Progress is drawn with \r, which universal newlines turns into lines.
        with io.TextIOWrapper(process.stdout, encoding="utf-8", errors="replace") as output:
            for line in output:
                if line.strip():
                    tail.append(line.strip()[:300])
                step = re.search(r"\|\s*(\d+)/%d\b" % STEPS, line)
                if step:
                    show(int(step.group(1)))
        code = process.wait()
    finally:
        timer.cancel()
        cancel.forget(process.kill)
        if process.poll() is None:
            process.kill()
    cancel.check()
    if code or not target.is_file():
        target.unlink(missing_ok=True)
        raise ToolError("สร้างรูปไม่สำเร็จ (exit %s)\n%s" % (code, "\n".join(tail)))


def new_name(folder, now=None):
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    return next(path for number in range(1000) if not (path := folder / (stamp + ("_%d" % number if number else "") + ".png")).exists())
