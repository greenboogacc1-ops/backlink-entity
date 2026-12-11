"""Tạo app/icon.ico (chạy 1 lần)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out = Path(__file__).resolve().parent.parent / "app" / "icon.ico"
S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, S - 8, S - 8), radius=56, fill=(30, 64, 175))
# hai mắt xích (link)
for cx in (100, 156):
    d.rounded_rectangle((cx - 52, 92, cx + 52, 164), radius=36, outline=(255, 255, 255), width=18)
try:
    f = ImageFont.truetype("arialbd.ttf", 40)
    d.text((S / 2, 214), "BACKLINK", font=f, fill=(255, 255, 255), anchor="mm")
except OSError:
    pass
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(out)
