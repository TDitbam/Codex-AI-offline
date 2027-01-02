"""Downloads one large file, only when the user pressed a button. Fixed address, checked with SHA-256."""
import hashlib
import os
import urllib.error
import urllib.request
from pathlib import Path

from .workspace import ToolError


def program_folder():
    """Beside Ollama's own folder: large files that are no settings."""
    return Path(os.environ.get("CODEX_IMAGE_MODELS") or Path.home() / "Codex-AI-models")


def fetch(entry, folder, progress, cancel):
    """``entry``: (name, address, size, SHA-256). Goes on where a stopped download ended. ``progress(bytes)`` counts new bytes."""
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
