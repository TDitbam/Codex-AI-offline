"""Making pictures on this PC with stable-diffusion.cpp and the Z-Image-Turbo model.

The program and the model files are downloaded once, only when the user presses
the button; after that nothing here uses the internet.
"""
import io
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path

from .download import fetch, program_folder
from .process import NO_WINDOW, popen
from .workspace import ToolError

HUB = "https://huggingface.co/%s/resolve/%s/%s"
# Fixed versions: (file name, address, size, SHA-256). The program is MIT, the models are Apache 2.0.
ENGINE = ("sd-master-400a530-bin-win-vulkan-x64.zip", "https://github.com/leejet/stable-diffusion.cpp/releases/download/master-1352-400a530/sd-master-400a530-bin-win-vulkan-x64.zip",
          23999917, "8deed846e8ca3d3aff009f64bbde37b23719b9484e8fd091382640bfecce694a")
MODELS = (
    ("z_image_turbo-Q4_0.gguf", HUB % ("leejet/Z-Image-Turbo-GGUF", "c61c0e422dc8b541b7548cf33a4ef8302b0f8085", "z_image_turbo-Q4_0.gguf"),
     3683370944, "2bc57986874c84f7ec6d02d9d7070a53b0029954a0e38a6e1342eb91095572f5"),
    ("Qwen3-4B-Instruct-2507-Q4_K_M.gguf", HUB % ("unsloth/Qwen3-4B-Instruct-2507-GGUF", "a06e946bb6b655725eafa393f4a9745d460374c9",
                                                  "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"),
     2497281120, "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"),
    ("ae.safetensors", HUB % ("Comfy-Org/z_image_turbo", "6fc90a3b1b653e935a0d175e260736de25b84df5", "split_files/vae/ae.safetensors"),
     335304388, "afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38"),
)
SHAPES = {"square": (768, 768), "wide": (1024, 576), "tall": (576, 1024)}
STEPS = 8
TIMEOUT = 900


def engine_folder():
    return program_folder() / "stable-diffusion-1352"


def engine():
    """The program that draws, or None."""
    places = [engine_folder()] + ([] if getattr(sys, "frozen", False) else [Path(__file__).resolve().parents[2] / "third_party/image"])
    return next((place / "sd-cli.exe" for place in places if (place / "sd-cli.exe").is_file()), None)


def missing(folder):
    """Models that are not there. Full size means complete: a download gets its name only after the check."""
    return [entry for entry in MODELS if not (folder / entry[0]).is_file() or (folder / entry[0]).stat().st_size != entry[2]]


def ready():
    return engine() is not None and not missing(program_folder())


def need():
    """Bytes that still have to be downloaded."""
    return sum(entry[2] for entry in missing(program_folder())) + (ENGINE[2] if engine() is None else 0)


def _unpack(archive, place):
    """Flat: only plain files, and never outside the folder. The program comes last, so that half an archive does not count."""
    try:
        with zipfile.ZipFile(archive) as source:
            items = {Path(item.filename).name: item for item in source.infolist() if not item.is_dir() and Path(item.filename).name}
            for name in sorted(items, key=lambda name: name == "sd-cli.exe"):
                if name == "sd-server.exe" or name.startswith("start-server."):
                    continue
                with source.open(items[name]) as packed, open(place / (name + ".part"), "wb") as target:
                    shutil.copyfileobj(packed, target, 1 << 20)
                os.replace(place / (name + ".part"), place / name)
    except (OSError, zipfile.BadZipFile) as error:
        raise ToolError("แตกไฟล์ตัวสร้างภาพไม่ได้: %s" % error) from error
    archive.unlink()


def download(show, cancel):
    """Get what is missing. ``show(percent)`` is called when the number changes."""
    folder, models, total = program_folder(), missing(program_folder()), need()
    folder.mkdir(parents=True, exist_ok=True)
    have = sum((folder / (entry[0] + ".part")).stat().st_size for entry in models if (folder / (entry[0] + ".part")).is_file())
    if shutil.disk_usage(folder).free < total - have + (1 << 30):
        raise ToolError("พื้นที่ว่างไม่พอ ต้องมีอย่างน้อย %.0f GB" % ((total - have) / 1e9 + 1))
    done, last = 0, None

    def progress(count):
        nonlocal done, last
        done += count
        if last != done * 100 // total:
            last = done * 100 // total
            show(last)
    if engine() is None:
        place = engine_folder()
        fetch(ENGINE, place, progress, cancel)
        _unpack(place / ENGINE[0], place)
    for entry in models:
        fetch(entry, folder, progress, cancel)


def draw(prompt, shape, target, cancel, show=lambda step: None, program=None, folder=None):
    """Make one picture and save it as the PNG ``target``. ``show(step)`` reports 1..STEPS."""
    program, folder = program or engine(), folder or program_folder()
    if program is None or missing(folder):
        raise ToolError("ยังไม่ได้ดาวน์โหลดตัวสร้างภาพ")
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
        raise ToolError("สร้างภาพไม่สำเร็จ (exit %s)\n%s" % (code, "\n".join(tail)))


def new_name(folder, now=None):
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    return next(path for number in range(1000) if not (path := folder / (stamp + ("_%d" % number if number else "") + ".png")).exists())
