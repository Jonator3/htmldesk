"""Draws the pictures in views/img (needs Pillow; the example itself does not).

    python make_assets.py
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "views" / "img"
OUT.mkdir(parents=True, exist_ok=True)
W, H = 480, 300


def gradient(top, bottom):
    image = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(image)
    for y in range(H):
        t = y / (H - 1)
        draw.line([(0, y), (W, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return image


def hills(draw, colors, base):
    for i, color in enumerate(colors):
        points = [(0, H)]
        for x in range(0, W + 8, 8):
            points.append((x, base + i * 34 + 22 * math.sin(x / (70 + 25 * i) + i * 2)))
        points.append((W, H))
        draw.polygon(points, fill=color)


def scene(name, top, bottom, sun, sun_color, colors, stars=False):
    image = gradient(top, bottom)
    draw = ImageDraw.Draw(image)
    if stars:
        for i in range(60):
            x, y = (i * 97) % W, (i * 53) % 150
            draw.ellipse([x, y, x + 2, y + 2], fill=(255, 255, 255))
    draw.ellipse([sun[0] - sun[2], sun[1] - sun[2], sun[0] + sun[2], sun[1] + sun[2]], fill=sun_color)
    hills(draw, colors, 170)
    image.save(OUT / f"{name}.png")


scene("dawn", (255, 183, 120), (255, 236, 200), (340, 150, 34), (255, 244, 214),
      [(214, 120, 96), (158, 92, 98), (96, 70, 96)])
scene("forest", (120, 190, 235), (214, 240, 250), (90, 70, 30), (255, 247, 190),
      [(120, 180, 110), (70, 140, 90), (36, 94, 70)])
scene("night", (16, 20, 60), (60, 70, 130), (380, 70, 26), (240, 240, 220),
      [(40, 50, 100), (28, 36, 80), (16, 22, 56)], stars=True)

# a coin turning around: four SVG frames
for i, (rx, shade) in enumerate([(34, "#f5c542"), (22, "#e6b530"), (8, "#c99a1e"), (22, "#e6b530")], start=1):
    (OUT / f"coin-{i}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80" viewBox="0 0 80 80">'
        f'<ellipse cx="40" cy="40" rx="{rx}" ry="34" fill="{shade}" stroke="#a97c10" stroke-width="3"/>'
        f'<ellipse cx="40" cy="40" rx="{max(rx - 9, 1)}" ry="25" fill="none" stroke="#a97c10" stroke-width="2"/>'
        f"</svg>\n"
    )

(OUT / "ball.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">'
    '<circle cx="24" cy="24" r="22" fill="#d1242f"/><circle cx="17" cy="16" r="6" fill="#ff8a8f" opacity=".7"/></svg>\n'
)
(OUT / "gear.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">'
    '<g fill="#4493f8"><circle cx="48" cy="48" r="30"/>'
    + "".join(f'<rect x="42" y="4" width="12" height="18" rx="3" transform="rotate({a} 48 48)"/>' for a in range(0, 360, 45))
    + '</g><circle cx="48" cy="48" r="12" fill="#ffffff"/></svg>\n'
)
print("wrote", sorted(p.name for p in OUT.iterdir()))
