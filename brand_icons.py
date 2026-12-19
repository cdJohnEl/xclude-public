"""Xclude's logo and tray icons, drawn with Pillow (no image files needed at runtime).

The logo is a soft X on a rounded ink square: one stroke in full amber, one at 45 %
("Dawn" palette, see the brand guidelines in the cdJohnEl/xclude repo).
"""
from PIL import Image, ImageDraw

INK = (20, 16, 13)          # #14100D
INK_2 = (26, 21, 17)        # #1A1511
SURFACE = (34, 27, 22)      # #221B16
CREAM = (247, 241, 232)     # #F7F1E8
MUTED = (181, 167, 151)     # #B5A797
AMBER = (245, 165, 36)      # #F5A524
AMBER_HOVER = (248, 184, 78)
ON_AMBER = (42, 23, 0)      # #2A1700
CORAL = (242, 139, 107)     # #F28B6B

# Tray states: (main stroke colour, second stroke colour, second stroke opacity)
_STATES = {
    "on": (AMBER, AMBER, 0.45),        # watching
    "loading": (AMBER, AMBER, 0.45),   # drawn dimmed below
    "paused": (MUTED, MUTED, 0.45),
    "error": (CORAL, CORAL, 0.45),
}


def logo(size: int = 64, state: str = "on", background=INK, rounded: bool = True) -> Image.Image:
    """The soft X on a rounded square, at any size, anti-aliased (drawn 4x, then shrunk)."""
    main, second, alpha = _STATES[state]
    k = 4
    big = size * k
    s = big / 64
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if background is not None:
        if rounded:
            d.rounded_rectangle([0, 0, big - 1, big - 1], radius=int(16 * s), fill=background)
        else:
            d.rectangle([0, 0, big - 1, big - 1], fill=background)

    # Small sizes (tray 16 px) get thicker strokes so the X stays readable.
    width = int((9 if size <= 24 else 7) * s)

    def stroke(p1, p2, colour, opacity):
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.line([p1, p2], fill=colour + (255,), width=width)
        r = width / 2
        for (x, y) in (p1, p2):  # round caps
            ld.ellipse([x - r, y - r, x + r, y + r], fill=colour + (255,))
        if opacity < 1:
            a = layer.getchannel("A").point(lambda v: int(v * opacity))
            layer.putalpha(a)
        img.alpha_composite(layer)

    dim = 0.55 if state == "loading" else 1.0
    stroke((21 * s, 21 * s), (43 * s, 43 * s), main, dim)
    stroke((43 * s, 21 * s), (21 * s, 43 * s), second, alpha * dim)
    return img.resize((size, size), Image.LANCZOS)


def tray_icon(state: str = "on", size: int = 64) -> Image.Image:
    return logo(size, state)
