# Fuyō's icon, Ryūgin's frame with one element changed (Granet's three stanzas): a frosted
# violet sleeve (Falkon's purple) with a pale globe peeking out behind it, a white falcon rising
# on two lines of wind (扶揺, the whirlwind that carries the great bird up).
# The falcon: "Rising Falcon HRM.svg", Wikimedia Commons, CC BY-SA 4.0 (rising-falcon.svg).
# Run from this folder (needs rsvg-convert): python3 icon.py ->
#   icon.png (1024 px) and ../icons/{86,108,128,172}.png (the sleeve alone, filling a Sailfish
#   OS launcher shape).
import io
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

S, A = 1024, 3  # size, supersampling
VIOLET = (112, 84, 196)  # Falkon's purple
FALCON = "rising-falcon.svg"


def supersampled(draw):
    m = Image.new("L", (S * A, S * A))
    draw(ImageDraw.Draw(m))
    return m.resize((S, S), Image.LANCZOS)


def white(alpha):
    return Image.merge("RGBA", [Image.new("L", (S, S), 255)] * 3 + [alpha])


def clip(im, mask):
    im = im.copy()
    im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    return im


def falcon(width):
    """The falcon in white, its drawn lines cut out; the far half a light grey (Deepin)."""
    png = subprocess.run(["rsvg-convert", "-w", str(width), FALCON], capture_output=True, check=True).stdout
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"), float) / 255
    dark = np.clip(((1 - a[..., :3].mean(2)) - 0.45) / 0.25, 0, 1)  # the drawing's lines
    body = a[..., 3] * (1 - dark)
    h, w = body.shape
    yy, xx = np.mgrid[:h, :w]
    tone = np.where(xx / w + yy / h > 1.15, 232, 255).astype(float)
    return Image.fromarray(np.dstack([tone, tone, tone + 2, body * 255]).clip(0, 255).astype("uint8"), "RGBA")


def curve(p, n=100):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append(tuple(A * (u**3 * p[0][k] + 3 * u * u * t * p[1][k] + 3 * u * t * t * p[2][k] + t**3 * p[3][k]) for k in (0, 1)))
    return out


def glow(color):
    """The colour with a soft light in its middle."""
    yy, xx = np.mgrid[:S, :S]
    k = np.clip(1 - np.hypot(xx - S / 2, yy - S / 2) / (S / 2), 0, 1) ** 1.6 * 0.35
    rgb = np.array(color, float) + (255 - np.array(color, float)) * k[..., None]
    return Image.fromarray(np.dstack([rgb, np.full((S, S), 255.0)]).astype("uint8"), "RGBA")


# The globe behind, peeking out to the right: a pale disc, its meridians and parallels.
globe = Image.new("RGBA", (S, S))
d = ImageDraw.Draw(globe)
cx, cy, r = 650, 512, 340
d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(238, 236, 244, 255))
for k in (0.35, 0.75):
    d.ellipse((cx - r * k, cy - r, cx + r * k, cy + r), outline=(220, 216, 232, 255), width=10)
for y in (-0.5, 0, 0.5):
    half = r * (1 - y * y) ** 0.5
    d.line((cx - half, cy + y * r, cx + half, cy + y * r), fill=(220, 216, 232, 255), width=10)

# The sleeve: frosted glass, the globe blurred behind it, violet over that, the wind's lines.
sleeve = supersampled(lambda d: d.rounded_rectangle([v * A for v in (70, 150, 800, 880)], 56 * A, fill=255))
frost = Image.new("RGBA", (S, S), VIOLET + (255,))
frost.alpha_composite(globe.filter(ImageFilter.GaussianBlur(34)))
tint = glow(VIOLET)
tint.putalpha(int(255 * 0.82))
frost.alpha_composite(tint)
wind = supersampled(lambda d: [d.line(curve(p), fill=80, width=7 * A, joint="curve") for p in (
    [(40, 760), (300, 600), (560, 940), (990, 640)], [(40, 840), (320, 680), (600, 1020), (990, 720)])])
frost.alpha_composite(white(wind))
back = frost.copy()
bird = falcon(700)
frost.alpha_composite(bird, ((870 - bird.width) // 2, 470 - bird.height // 2))

icon = Image.new("RGBA", (S, S))
icon.alpha_composite(globe)
icon.alpha_composite(clip(frost, sleeve))
icon.save("icon.png")

# Sailfish OS: no padding, the art fills a base shape of its launcher (Jolla's "Apps icon
# story"): round but for a square top-right corner (r 1.423 of 86, as Jolla's; the sleeve's
# own round corner left out), as Ryūgin's.
# The falcon a little smaller, right and lower: the shape's round corner cut its left wingtip
# (now 4.25 px of 86 clear of the edge): scaled by s around c, then moved by (dx, dy).
s, c, dx, dy = 0.85, (440.0, 399.7), 17.1, 11.4
bird = falcon(round(700 * s))
x, y = c[0] + s * (435 - c[0]) + dx, c[1] + s * (470 - c[1]) + dy
back.alpha_composite(bird, (round(x - bird.width / 2), round(y - bird.height / 2)))
shape = supersampled(lambda d: (d.rounded_rectangle([0, 0, S * A - 1, S * A - 1], S * A // 2, fill=255),
                                d.rounded_rectangle([S * A // 2, 0, S * A - 1, S * A // 2], round(1.423 / 86 * S * A), fill=255)))
sailfish = clip(back.crop((70, 150, 800, 880)).resize((S, S), Image.LANCZOS), shape)
os.makedirs("../icons", exist_ok=True)
for n in (86, 108, 128, 172):
    sailfish.resize((n, n), Image.LANCZOS).save(f"../icons/{n}.png")
