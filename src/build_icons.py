"""Génère les icônes PWA/Android (192, 512, maskable) du planificateur.

Usage : python build_icons.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
os.makedirs(OUT, exist_ok=True)

TOP = (7, 24, 43)      # #07182b
BOTTOM = (16, 74, 116)  # dégradé bleu profond
CYAN = (64, 190, 230)
WHITE = (235, 245, 252)


def _font(size):
    for path in (r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def draw_icon(size, maskable=False):
    img = Image.new("RGB", (size, size), TOP)
    d = ImageDraw.Draw(img, "RGBA")
    # dégradé vertical
    for y in range(size):
        t = y / max(size - 1, 1)
        d.line([(0, y), (size, y)], fill=tuple(int(TOP[i] + (BOTTOM[i] - TOP[i]) * t) for i in range(3)))
    pad = 0.14 if maskable else 0.06  # zone sûre maskable
    m = int(size * pad)
    cx, cy = size // 2, int(size * 0.44)
    r = int(size * 0.30)
    # anneau "ordinateur de plongée"
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=CYAN, width=max(4, size // 64))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(10, 45, 75, 160))
    # bulles de remontée
    bubbles = [(0.30, 0.62, 0.055), (0.42, 0.50, 0.042), (0.52, 0.38, 0.032), (0.60, 0.28, 0.024)]
    for bx, by, br in bubbles:
        x0, y0, rr = int(size * bx), int(size * by), int(size * br)
        d.ellipse([x0 - rr, y0 - rr, x0 + rr, y0 + rr], outline=WHITE, width=max(2, size // 160))
    # vagues en bas
    for k, yy in enumerate((0.78, 0.84, 0.90)):
        y = int(size * yy)
        pts = [(x, y + int((size * 0.012) * ((x // max(size // 12, 1)) % 2 * 2 - 1))) for x in range(m, size - m, max(size // 48, 1))]
        d.line(pts, fill=CYAN if k == 0 else (90, 150, 190), width=max(3, size // 90))
    # texte
    font = _font(int(size * 0.11))
    label = "ZH-16"
    bbox = d.textbbox((0, 0), label, font=font)
    tw = bbox[2] - bbox[0]
    d.text(((size - tw) // 2, int(size * 0.635)), label, font=font, fill=WHITE)
    return img


if __name__ == "__main__":
    draw_icon(192).save(os.path.join(OUT, "icon-192.png"))
    draw_icon(512).save(os.path.join(OUT, "icon-512.png"))
    draw_icon(512, maskable=True).save(os.path.join(OUT, "icon-maskable-512.png"))
    draw_icon(180).save(os.path.join(OUT, "apple-touch-icon.png"))
    print("Icônes générées dans", OUT)
