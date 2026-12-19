"""Writes the Xclude build images into windows/brand/out/:

* xclude.ico            exe, installer and shortcut icon (16 to 256 px)
* wizard-*.bmp          the tall image on the installer's Welcome and Finish pages
* wizard-small-*.bmp    the small logo at the top right of the other installer pages

Several sizes of each wizard image are written so the installer stays sharp at
125 %, 150 %, 200 % and 250 % display scaling.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from brand_icons import AMBER, CREAM, INK, INK_2, MUTED, logo  # noqa: E402

BRAND = os.path.join(HERE, "brand")
OUT = os.path.join(BRAND, "out")
os.makedirs(OUT, exist_ok=True)


def fraunces(size, weight=600):
    f = ImageFont.truetype(os.path.join(BRAND, "Fraunces.ttf"), size)
    f.set_variation_by_axes([min(144, max(9, size)), weight, 50, 0])  # opsz, wght, SOFT, WONK
    return f


def manrope(size, weight=500):
    f = ImageFont.truetype(os.path.join(BRAND, "Manrope.ttf"), size)
    f.set_variation_by_axes([weight])
    return f


def wizard_image(scale: float) -> Image.Image:
    w, h = round(164 * scale), round(314 * scale)
    img = Image.new("RGB", (w, h), INK)
    # Dawn: a soft amber glow rising from the bottom edge.
    glow = Image.new("RGB", (w, h), INK)
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-w * 0.6, h * 0.72, w * 1.6, h * 1.5], fill=(92, 58, 16))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=40 * scale))
    img = Image.blend(img, glow, 0.85)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, round(2 * scale)], fill=INK_2)

    mark = logo(round(72 * scale), "on", background=(34, 27, 22))
    img.paste(mark, ((w - mark.width) // 2, round(78 * scale)), mark)

    title = fraunces(round(30 * scale), 600)
    tw = d.textlength("Xclude", font=title)
    d.text(((w - tw) / 2, round(166 * scale)), "Xclude", font=title, fill=CREAM)

    tag = manrope(round(10.5 * scale), 500)
    for i, line in enumerate(("Free. Private.", "On your side.")):
        lw = d.textlength(line, font=tag)
        d.text(((w - lw) / 2, round((212 + i * 15) * scale)), line, font=tag, fill=MUTED)
    d.rounded_rectangle([w / 2 - 14 * scale, 256 * scale, w / 2 + 14 * scale, 259 * scale],
                        radius=2 * scale, fill=AMBER)
    return img


def wizard_small(scale: float) -> Image.Image:
    w, h = round(55 * scale), round(58 * scale)
    img = Image.new("RGB", (w, h), (255, 255, 255))  # matches the white page header
    mark = logo(round(46 * scale), "on")
    img.paste(mark, ((w - mark.width) // 2, (h - mark.height) // 2), mark)
    return img


def main():
    ico = os.path.join(OUT, "xclude.ico")
    logo(256, "on").save(ico, sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    print("wrote", ico)
    for pct in (100, 125, 150, 200, 250):
        s = pct / 100
        wizard_image(s).save(os.path.join(OUT, f"wizard-{pct}.bmp"))
        wizard_small(s).save(os.path.join(OUT, f"wizard-small-{pct}.bmp"))
    print("wrote wizard images to", OUT)


if __name__ == "__main__":
    main()
