"""The setup window's look: the colours and shapes of the game's menus, all drawn here from scratch.

Only shapes are pictures. Text is drawn by Windows on top, because names may be Arabic.
"""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

BLUE, NAVY, PURPLE, LILAC, CYAN = "#0d76ec", "#153a66", "#2b1a68", "#6d6a9c", "#3fc6f0"
WHITE, PAPER, INK, GREY, PALE = "#ffffff", "#f1f3f4", "#1c2326", "#7b868b", "#c9d3d8"
GREEN, RED, AMBER, BLACK = "#2ecc71", "#e0263c", "#f2b63c", "#0b0e10"
FINE = 3                          # everything is drawn larger and scaled down, for smooth edges


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def gradient(size, top, bottom, slant=0.0):
    """From one colour to another, downwards; slant tilts it to the right."""
    small = Image.new("RGB", (32, 32))
    a, b = rgb(top), rgb(bottom)
    for y in range(32):
        for x in range(32):
            t = min(1, max(0, (y + slant * (x - 16)) / 31))
            small.putpixel((x, y), tuple(round(p + (q - p) * t) for p, q in zip(a, b)))
    return small.resize(size, Image.BICUBIC)


def glow(image, x, y, radius, color, strength):
    """A soft light."""
    size = max(8, int(radius * 2))
    spot = Image.new("L", (64, 64))
    for j in range(64):
        for i in range(64):
            spot.putpixel((i, j), int(255 * strength * max(0, 1 - math.hypot(i - 31.5, j - 31.5) / 32) ** 2))
    image.paste(Image.new("RGB", (size, size), color), (int(x - radius), int(y - radius)), spot.resize((size, size), Image.BICUBIC))


def background(width, height):
    image = gradient((width, height), "#8aa3ae", "#2f3a3f", 0.35)
    glow(image, width * 0.12, height * 0.05, width * 0.5, "#b9d3de", 0.55)
    glow(image, width * 0.95, height * 0.9, width * 0.45, "#5d7680", 0.5)
    lights = random.Random(2019)
    for _ in range(26):
        r = int(lights.uniform(0.012, 0.075) * width)
        spot = Image.new("L", (4 * r, 4 * r))
        ImageDraw.Draw(spot).ellipse((r, r, 3 * r, 3 * r), fill=lights.randint(10, 26), outline=lights.randint(24, 42), width=max(1, r // 14))
        spot = spot.filter(ImageFilter.GaussianBlur(r / 9))
        image.paste(Image.new("RGB", spot.size, "#d6ebf4"), (int(lights.uniform(-0.05, 1) * width), int(lights.uniform(-0.05, 1) * height)), spot)
    return image


def rounded(size, radius, corners=(True, True, True, True)):
    """A mask with round corners."""
    big = Image.new("L", (size[0] * FINE, size[1] * FINE))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * FINE, fill=255, corners=corners)
    return big.resize(size, Image.LANCZOS)


def cut(image, radius, alpha=1.0, corners=(True, True, True, True)):
    mask = rounded(image.size, radius, corners)
    image = image.convert("RGBA")
    image.putalpha(mask if alpha >= 1 else mask.point(lambda v: int(v * alpha)))
    return image


def box(size, color, radius=0, alpha=1.0, corners=(True, True, True, True)):
    return cut(Image.new("RGB", size, color), radius, alpha, corners)


def shadow(image, spread):
    """The same picture lying a little above the background."""
    out = Image.new("RGBA", (image.width + 2 * spread, image.height + 2 * spread))
    dark = Image.new("L", out.size)
    dark.paste(image.getchannel("A").point(lambda v: v * 110 // 255), (spread, spread + spread // 3))
    out.putalpha(dark.filter(ImageFilter.GaussianBlur(spread / 2.2)))
    out.alpha_composite(image, (spread, spread))
    return out


# --- pictures on the cards ---------------------------------------------------

def _stadium(w, h):
    image = gradient((w, h), "#07122b", "#1d4a86")
    for x in (0.13, 0.37, 0.63, 0.87):
        glow(image, w * x, h * 0.2, w * 0.2, "#cfe8ff", 0.95)
    draw = ImageDraw.Draw(image, "RGBA")
    crowd = random.Random(7)
    for _ in range(1500):
        x, y = crowd.uniform(0, w), crowd.uniform(0.32, 0.56) * h
        draw.point((x, y), fill=(200, 220, 255, crowd.randint(40, 170)))
    top, green = h * 0.56, ["#1f8a3f", "#259a48"]
    for i in range(12):                                      # mown stripes that meet far away
        a, b = i / 12, (i + 1) / 12
        far = lambda t: w * (0.5 + (t - 0.5) * 1.1)
        near = lambda t: w * (0.5 + (t - 0.5) * 3.2)
        draw.polygon([(far(a), top), (far(b), top), (near(b), h), (near(a), h)], fill=green[i % 2])
    line = max(2, w // 130)
    draw.line([(0, top), (w, top)], fill="#e9f4ec", width=line)
    draw.line([(w * 0.5, top), (w * 0.5, h)], fill="#e9f4ec", width=line)
    draw.ellipse((w * 0.27, h * 0.68, w * 0.73, h * 0.96), outline="#e9f4ec", width=line)
    return image


def _ticket(w, h):
    image = gradient((w, h), "#2b1a68", "#0d76ec", 0.4)
    draw = ImageDraw.Draw(image, "RGBA")
    step = w / 26
    for j in range(int(h / step) + 1):                       # halftone, denser to the sides
        for i in range(27):
            r = step * 0.42 * abs(i - 13) / 13 * (0.6 + 0.4 * math.sin(i * 1.7 + j * 2.3))
            draw.ellipse((i * step - r, j * step - r, i * step + r, j * step + r), fill=(160, 205, 255, 120))
    left, top, right, bottom = w * 0.17, h * 0.27, w * 0.83, h * 0.66
    draw.rounded_rectangle((left, top, right, bottom), h * 0.05, fill="#f4f7f9")
    for y in (top, bottom):
        draw.ellipse((w * 0.62 - h * 0.05, y - h * 0.05, w * 0.62 + h * 0.05, y + h * 0.05), fill="#234fae")
    for k in range(6):
        draw.line([(w * 0.62, top + h * (0.075 + k * 0.045)), (w * 0.62, top + h * (0.095 + k * 0.045))], fill="#9db0bd", width=max(2, w // 140))
    bars, x = random.Random(4), left + w * 0.05
    while x < w * 0.57:
        width = bars.choice((1, 1, 2, 3)) * w / 170
        draw.rectangle((x, top + h * 0.075, x + width, bottom - h * 0.075), fill="#1c2326")
        x += width + bars.choice((1, 2)) * w / 130
    draw.rounded_rectangle((w * 0.665, top + h * 0.1, right - w * 0.04, top + h * 0.17), h * 0.02, fill="#0d76ec")
    draw.rounded_rectangle((w * 0.665, top + h * 0.22, right - w * 0.07, top + h * 0.27), h * 0.02, fill="#b8c6cf")
    return image


def _shirts(w, h):
    image = gradient((w, h), "#c22a16", "#5b0b0b")
    draw = ImageDraw.Draw(image, "RGBA")
    for i in range(7):                                       # lockers
        x = w * i / 6
        draw.line([(x, 0), (x, h * 0.62)], fill=(60, 8, 6, 200), width=max(2, w // 90))
    draw.rectangle((0, h * 0.62, w, h), fill=(70, 12, 10, 160))
    glow(image, w * 0.5, 0, w * 0.6, "#ffb59a", 0.55)
    draw = ImageDraw.Draw(image, "RGBA")
    for x, body, sleeve in ((0.3, "#f4f7f9", "#d5dee3"), (0.7, "#1558b8", "#0e4391")):
        u, cx, cy = h * 0.052, w * x, h * 0.12
        at = lambda *p: [(cx + a * u, cy + b * u) for a, b in p]
        draw.polygon(at((-2.2, 0), (-6.3, 2.6), (-5, 5.6), (-3.2, 4.8)), fill=sleeve)
        draw.polygon(at((2.2, 0), (6.3, 2.6), (5, 5.6), (3.2, 4.8)), fill=sleeve)
        draw.polygon(at((-2.2, 0), (-1.2, 0.9), (1.2, 0.9), (2.2, 0), (3.5, 1), (3.3, 10.6), (-3.3, 10.6), (-3.5, 1)), fill=body)
        stripe = "#0d76ec" if x < 0.5 else "#f4f7f9"
        draw.rectangle((*at((-0.55, 3.2))[0], *at((0.55, 8.2))[0]), fill=stripe)
        if x > 0.5:
            draw.rectangle((*at((-1.9, 3.2))[0], *at((-1.1, 8.2))[0]), fill=stripe)
    return image


def _icon(kind, size, color):
    """The round badge between picture and text."""
    n = size * 4
    image = Image.new("RGBA", (n, n))
    draw = ImageDraw.Draw(image)
    draw.ellipse((0, 0, n - 1, n - 1), fill=WHITE)
    line, c = n // 14, n / 2
    if kind == "play":
        draw.polygon([(n * 0.38, n * 0.28), (n * 0.38, n * 0.72), (n * 0.75, n * 0.5)], fill=color)
    elif kind == "code":
        draw.rounded_rectangle((n * 0.4, n * 0.26, n * 0.72, n * 0.62), n * 0.05, outline=color, width=line)
        draw.rounded_rectangle((n * 0.28, n * 0.38, n * 0.6, n * 0.74), n * 0.05, fill=WHITE, outline=color, width=line)
    elif kind == "add":
        draw.ellipse((n * 0.3, n * 0.24, n * 0.54, n * 0.48), fill=color)
        draw.chord((n * 0.2, n * 0.52, n * 0.64, n * 0.96), 180, 360, fill=color)
        draw.line([(n * 0.74, n * 0.36), (n * 0.74, n * 0.6)], fill=color, width=line)
        draw.line([(n * 0.62, n * 0.48), (n * 0.86, n * 0.48)], fill=color, width=line)
    elif kind == "done":
        draw.line([(n * 0.28, n * 0.52), (n * 0.44, n * 0.68), (n * 0.74, n * 0.34)], fill=color, width=int(line * 1.4), joint="curve")
    else:                                                    # "info"
        draw.ellipse((c - line, n * 0.24, c + line, n * 0.24 + 2 * line), fill=color)
        draw.rectangle((c - line * 0.8, n * 0.44, c + line * 0.8, n * 0.76), fill=color)
    return image.resize((size, size), Image.LANCZOS)


ART = {"play": _stadium, "code": _ticket, "add": _shirts}


def badge(kind, size, color=BLUE):
    return _icon(kind, size, color)


def card(kind, w, h, radius, chosen):
    """Picture above, white below; blue with fine dots when it is the chosen one."""
    split, art = int(h * 0.5), ART[kind](w * 2, int(h * 0.5) * 2).resize((w, int(h * 0.5)), Image.LANCZOS)
    image = Image.new("RGB", (w, h), BLUE if chosen else PAPER)
    if chosen:
        draw, step = ImageDraw.Draw(image), max(6, w // 26)
        for y in range(split, h, step):
            for x in range(0, w, step):
                r = step * 0.33 * max(0, (y - split) / (h - split) - 0.35 * abs(x - w * 0.8) / w)
                draw.ellipse((x - r, y - r, x + r, y + r), fill="#2f8ff5")
    image.paste(art, (0, 0))
    image = cut(image, radius)
    size = int(w * 0.17)
    ring = Image.new("RGBA", (size + 8, size + 8))
    ImageDraw.Draw(ring).ellipse((0, 0, size + 7, size + 7), fill=(0, 0, 0, 40))
    image.alpha_composite(ring, ((w - size) // 2 - 4, split - size // 2 - 2))
    image.alpha_composite(_icon(kind, size, BLUE if chosen else INK), ((w - size) // 2, split - size // 2))
    return image


def dots(w, h):
    """The black band with white dots behind a notice."""
    image = Image.new("RGB", (w * 2, h * 2), "#000000")
    draw, step = ImageDraw.Draw(image), h * 2 / 9
    for j in range(10):
        for i in range(int(w * 2 / step) + 1):
            side = abs(i * step / (w * 2) - 0.5) * 2
            r = step * 0.42 * max(0, min(1, side * 1.3 - 0.15 + 0.35 * math.sin(i * 0.9 + j * 1.3)))
            draw.ellipse((i * step - r, j * step - r, i * step + r, j * step + r), fill="#c6cdd1")
    return image.resize((w, h), Image.LANCZOS)


def over(back, front, x, y):
    """Lay a picture with see-through parts on another one."""
    back.paste(front, (int(x), int(y)), front if front.mode == "RGBA" else None)


def dim(image, amount=0.55):
    return ImageChops.multiply(image, Image.new("RGB", image.size, tuple(int(255 * (1 - amount)) for _ in range(3))))


def shield(size):
    """The mod's icon."""
    big = Image.new("RGBA", (1024, 1024))
    draw = ImageDraw.Draw(big)
    outline = [(512, 40), (930, 170), (930, 560), (860, 740), (720, 880), (512, 984),
               (304, 880), (164, 740), (94, 560), (94, 170)]
    draw.polygon(outline, fill=BLUE)
    draw.polygon([(512, 40), (930, 170), (930, 480), (512, 480)], fill=PURPLE)
    draw.polygon([(512, 480), (512, 984), (304, 880), (164, 740), (94, 560), (94, 480)], fill=PURPLE)
    draw.line(outline + outline[:2], fill="white", width=44, joint="curve")
    return big.resize((size, size), Image.LANCZOS)
