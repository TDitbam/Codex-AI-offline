"""Draws codex_offline/ui/icon.ico (needs Pillow). Run again only to change the icon."""
from pathlib import Path

from PIL import Image, ImageDraw

image = Image.new("RGBA", (1024, 1024))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((32, 32, 992, 992), 220, fill="#171A21", outline="#3B82F6", width=48)
draw.line([(290, 320), (500, 512), (290, 704)], fill="#F2F5F9", width=100, joint="curve")
for x, y in ((290, 320), (290, 704)):
    draw.ellipse((x - 50, y - 50, x + 50, y + 50), fill="#F2F5F9")
draw.rounded_rectangle((540, 654, 780, 754), 50, fill="#3B82F6")
target = Path(__file__).parent.parent / "codex_offline" / "ui" / "icon.ico"
image.resize((256, 256), Image.Resampling.LANCZOS).save(target, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
