"""Get the programs that the installer can add: third_party/image and third_party/vbcable (uses the internet).

Fixed versions, checked with SHA-256. Run once before build_release.ps1.
"""
import hashlib
import io
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "third_party"
IMAGE = ("https://github.com/leejet/stable-diffusion.cpp/releases/download/master-1352-400a530/sd-master-400a530-bin-win-vulkan-x64.zip",
         "8deed846e8ca3d3aff009f64bbde37b23719b9484e8fd091382640bfecce694a")
BASE_CABLE = ROOT / "TDitbam-Streamer-Suite/third_party/vbcable"     # Streamer Suite has the official package already


def image():
    folder = TARGET / "image"
    if (folder / "sd-cli.exe").is_file():
        return print("third_party/image is there already")
    with urllib.request.urlopen(urllib.request.Request(IMAGE[0], headers={"User-Agent": "downloader"}), timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != IMAGE[1]:
        sys.exit("The download is not the expected file; nothing was unpacked.")
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for item in archive.infolist():
            # Flat: only plain files, and never outside the folder.
            name = Path(item.filename).name
            if not item.is_dir() and name:
                (folder / name).write_bytes(archive.read(item))
    print("third_party/image:", ", ".join(sorted(path.name for path in folder.iterdir())))


def cable():
    folder = TARGET / "vbcable"
    if folder.is_dir():
        return print("third_party/vbcable is there already")
    if not BASE_CABLE.is_dir():
        return print("VB-CABLE not found in Streamer Suite; the installer will be built without it")
    shutil.copytree(BASE_CABLE, folder)
    print("third_party/vbcable:", ", ".join(sorted(path.name for path in folder.iterdir())))


if __name__ == "__main__":
    image()
    cable()
