"""Small line icons (SF Symbols style), drawn once with Pillow at 4x and scaled down."""

from functools import lru_cache

import customtkinter as ctk
from PIL import Image, ImageDraw

S = 4                     # supersampling factor
_W = 1.6                  # line width (at 1x, in a 20 px box)


def _canvas(px):
    im = Image.new("RGBA", (px * S, px * S), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def _p(v, px):            # 0..20 design units -> pixels at S
    return v / 20 * px * S


def _draw(name, px, color):
    im, d = _canvas(px)
    w = max(2, int(px * S * _W / 20))

    def L(*pts):
        d.line([(_p(x, px), _p(y, px)) for x, y in pts], fill=color, width=w, joint="curve")

    def R(x1, y1, x2, y2, r=2, fill=None):
        d.rounded_rectangle([_p(x1, px), _p(y1, px), _p(x2, px), _p(y2, px)], radius=_p(r, px),
                            outline=color, width=w, fill=fill)

    def C(cx, cy, r, fill=None):
        d.ellipse([_p(cx - r, px), _p(cy - r, px), _p(cx + r, px), _p(cy + r, px)],
                  outline=color, width=w, fill=fill)

    def A(cx, cy, r, a0, a1):
        d.arc([_p(cx - r, px), _p(cy - r, px), _p(cx + r, px), _p(cy + r, px)], a0, a1,
              fill=color, width=w)

    def P(pts, fill=True):
        if fill:
            d.polygon([(_p(x, px), _p(y, px)) for x, y in pts], fill=color)
        else:
            L(*pts, pts[0])

    if name == "home":
        L((3, 10), (10, 3.5), (17, 10))
        L((5, 8.5), (5, 17), (15, 17), (15, 8.5))
        R(8.5, 12, 11.5, 17, 1)
    elif name == "book":
        L((10, 5), (10, 17))
        R(2.5, 4, 10, 16, 1.5)
        R(10, 4, 17.5, 16, 1.5)
    elif name == "chart":
        R(3, 3, 17, 17, 3)
        L((7, 13.5), (7, 10))
        L((10, 13.5), (10, 6.5))
        L((13, 13.5), (13, 8.5))
    elif name == "cloud":
        from PIL import ImageFilter
        m = Image.new("L", im.size, 0)
        md = ImageDraw.Draw(m)
        for cx, cy, r in ((6.5, 11.5, 3.5), (11, 8.5, 4.8), (14.5, 11.5, 3.3)):
            md.ellipse([_p(cx - r, px), _p(cy - r, px), _p(cx + r, px), _p(cy + r, px)], fill=255)
        md.rectangle([_p(6.5, px), _p(10, px), _p(14.5, px), _p(14.8, px)], fill=255)
        inner = m.filter(ImageFilter.MinFilter(2 * (w // 2) + 1))
        edge = Image.eval(Image.composite(Image.new("L", m.size, 0), m, inner), lambda v: v)
        im.paste(Image.new("RGBA", im.size, color), (0, 0), edge)
    elif name == "gear":
        C(10, 10, 2.6)
        import math
        for i in range(8):
            a = i * math.pi / 4
            L((10 + 5 * math.cos(a), 10 + 5 * math.sin(a)), (10 + 7.2 * math.cos(a), 10 + 7.2 * math.sin(a)))
        C(10, 10, 5)
    elif name == "bubble":
        R(2.5, 3.5, 17.5, 14, 4)
        L((6, 14), (5, 17.5), (9.5, 14))
    elif name == "info":
        C(10, 10, 7.5)
        L((10, 9), (10, 14))
        C(10, 6.3, 0.4, fill=color)
    elif name == "lock":
        R(4, 9, 16, 17.5, 2.5)
        A(10, 9, 4, 180, 360)
        L((6, 9), (6, 8.8))
        L((14, 9), (14, 8.8))
    elif name == "unlock":
        R(4, 9, 16, 17.5, 2.5)
        A(10, 7, 4, 180, 330)
        L((6, 9), (6, 7))
    elif name == "camera":
        R(2.5, 6, 14, 15, 2)
        P([(14, 9.5), (18, 7), (18, 14), (14, 11.5)], fill=False)
    elif name == "cctv":
        P([(2.5, 6), (14, 3.5), (15.5, 8.5), (4, 11)], fill=False)
        L((9, 9.8), (9, 13))
        L((4, 16.5), (9, 13), (12, 13))
        L((4, 13.5), (4, 18))
    elif name == "film":
        R(3, 3.5, 17, 16.5, 2.5)
        L((7, 3.5), (7, 16.5))
        L((13, 3.5), (13, 16.5))
        L((3, 10), (7, 10))
        L((13, 10), (17, 10))
    elif name == "play":
        P([(6, 4), (16, 10), (6, 16)])
    elif name == "pause":
        L((7, 4.5), (7, 15.5))
        L((13, 4.5), (13, 15.5))
    elif name == "stop":
        d.rounded_rectangle([_p(5, px), _p(5, px), _p(15, px), _p(15, px)], radius=_p(2, px), fill=color)
    elif name == "folder":
        L((2.5, 15.5), (2.5, 5), (8, 5), (9.5, 7), (17.5, 7), (17.5, 15.5), (2.5, 15.5))
    elif name == "search":
        C(8.5, 8.5, 5)
        L((12.3, 12.3), (17, 17))
    elif name == "plus":
        L((10, 4), (10, 16))
        L((4, 10), (16, 10))
    elif name == "person":
        C(10, 6, 3)
        A(10, 18, 6.5, 200, 340)
    elif name == "paw":
        C(10, 13, 3.3)
        C(5, 9, 1.4)
        C(8, 5.5, 1.4)
        C(12, 5.5, 1.4)
        C(15, 9, 1.4)
    elif name == "car":
        R(3, 9, 17, 15, 2)
        L((5, 9), (6.5, 5), (13.5, 5), (15, 9))
        C(6.5, 15.5, 1.2, fill=color)
        C(13.5, 15.5, 1.2, fill=color)
    elif name == "sparkle":
        P([(10, 2.5), (11.6, 8.4), (17.5, 10), (11.6, 11.6), (10, 17.5), (8.4, 11.6), (2.5, 10), (8.4, 8.4)])
    elif name == "check":
        L((4.5, 10.5), (8.5, 14.5), (15.5, 5.5))
    elif name == "refresh":
        A(10, 10, 6, 30, 320)
        P([(16.5, 3.5), (16.5, 8.5), (11.5, 8.5)])
    elif name == "upload":
        L((10, 15), (10, 4))
        L((6, 8), (10, 4), (14, 8))
        L((4, 16.5), (16, 16.5))
    elif name == "chevron":
        L((8, 5), (13, 10), (8, 15))
    else:
        C(10, 10, 6)
    return im.resize((px * 2, px * 2), Image.LANCZOS)    # 2x for sharp HiDPI


@lru_cache(maxsize=256)
def icon(name, size=18, color="#f5f5f7"):
    im = _draw(name, size, color)
    return ctk.CTkImage(light_image=im, dark_image=im, size=(size, size))
