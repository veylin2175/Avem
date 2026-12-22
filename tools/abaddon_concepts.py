"""Эскизы кораблей Abaddon (тёмная сила) — только картинки, в игру пока не идут.

Абаддон — «ангел бездны», царь саранчи из Откровения. Шесть вариантов силуэта, тот же 2.5D-стиль,
что и у кораблей игрока (части с фасками, швы, тёмный контур, освещение шейдером game/ships_gl.py),
но палитра «abyss» — обсидиан и пепел, а красное свечение (глаза, прорези, ядро орудия) кладётся
поверх, как эмиссия.

Запуск:  py tools\\abaddon_concepts.py --out abaddon.png [--single папка]   (--single — каждый
вариант отдельным PNG крупно)
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import numpy as np  # noqa: E402
import pygame  # noqa: E402

from ship_concepts import D, L, M, Ship, bez  # noqa: E402
from ship_gen import octagon, vents  # noqa: E402

GLOW = (255, 50, 28)          # красное свечение
HALO = ((2.5, 1.0), (7, 0.9), (18, 0.55))   # ореол эмиссии: (радиус размытия, сила)
PALETTE = "abyss"
TITLE = "ABADDON — варианты"
EYE = (255, 120, 60)          # ядро глаза — теплее и ярче


class Dark(Ship):
    """Ship + эмиссия: точки и линии свечения (в координатах корабля)."""

    def __init__(self, w, h):
        super().__init__(w, h)
        self.plates = True
        self.glows = []           # ("dot", x, y, r, цвет) / ("line", [(x, y)…], ширина, цвет)

    def dot(self, x, y, r, col=GLOW, pair=None):
        self.glows.append(("dot", x, y, r, col))
        if pair if pair is not None else x != 0:
            self.glows.append(("dot", -x, y, r, col))

    def line(self, pts, w=1.6, col=GLOW, pair=True):
        self.glows.append(("line", list(pts), w, col))
        if pair:
            self.glows.append(("line", [(-x, y) for x, y in pts], w, col))

    def slit(self, pts, w=2.2, pair=True):
        """Тёмная прорезь в корпусе со свечением внутри."""
        poly = [(x, y - w / 2) for x, y in pts] + [(x, y + w / 2) for x, y in reversed(pts)]
        if pair:
            self.pair(D, poly, bevel=False)
        else:
            self.parts.append((D, poly, False, []))
        self.line(pts, w * 0.55, pair=pair)


def arc(cx, cy, rx, ry, a0, a1, n=24):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def gun(s, x, y, r, barrel=1.0, back=False):
    """Башня: восьмигранник, спаренные стволы вперёд (back — назад), красный индикатор."""
    pair = x != 0
    bl = r * 2.0 * barrel
    for dx in (-r * 0.35, r * 0.35):
        y0, y1 = (y, y + bl) if back else (y - bl, y)
        s.rect(D, x + dx - 1.0, y0, x + dx + 1.0, y1, pair=pair, bevel=False)
    pts = octagon(x, y, r)
    if pair:
        s.pair(M, pts)
        s.pair(L, octagon(x, y, r * 0.55), bevel=False)
    else:
        s.parts.append((M, pts, True, []))
        s.parts.append((L, octagon(x, y, r * 0.55), False, []))
    s.dot(x, y + (r * 0.6 if back else -r * 0.6), 1.4)


def plate(s, t, pts, slit=None, cuts=()):
    """Бронеплита (пара) с красной прорезью вдоль."""
    s.pair(t, pts, cuts=list(cuts))
    if slit:
        s.slit(slit, 1.8)


# =============================================================================================
# 1. Разлом — нос раздвоен, между зубцами — канал главного орудия
# =============================================================================================
def rift():
    s = Dark(256, 384)
    # боковые бронеплиты с шипами вперёд
    plate(s, M, [(54, 176), (92, 150), (100, 160), (88, 262), (58, 270)],
          slit=[(70, 184), (84, 250)], cuts=[[(60, 210), (92, 200)], [(60, 240), (88, 232)]])
    plate(s, M, [(66, 270), (98, 268), (104, 300), (70, 318)], cuts=[[(72, 290), (100, 286)]])
    # зубцы носа
    s.pair(L, [(9, 52), (14, 6), (30, 30), (42, 110), (40, 150), (12, 150)],
           cuts=[[(16, 40), (32, 140)], [(12, 100), (40, 100)]])
    s.pair(M, [(22, 60), (30, 40), (36, 110), (26, 120)])
    vents(s, 22, 124, 3, 10)
    # канал орудия между зубцами
    s.axis(D, [(0, 40), (9, 52), (12, 150), (0, 154)], bevel=False)
    s.line([(0, 46), (0, 152)], 3.2, pair=False)
    s.dot(0, 150, 9, EYE, pair=False)
    # корпус
    s.axis(L, [(0, 140), (34, 136), (58, 168), (62, 246), (74, 274), (72, 318), (48, 346), (0, 350)],
           cuts=[[(0, 190), (60, 190)], [(0, 280), (72, 280)], [(30, 150), (34, 340)]])
    s.axis(M, [(0, 160), (18, 166), (22, 300), (0, 312)], cuts=[[(0, 230), (22, 230)]])
    s.slit([(0, 172), (0, 300)], 2.4, pair=False)
    s.axis(D, [(0, 318), (16, 320), (16, 326), (0, 328)], bevel=False)
    s.line([(0, 323), (14, 323)], 1.6)
    for (x, y, r) in ((42, 204, 8), (46, 252, 8)):
        gun(s, x, y, r)
    gun(s, 0, 280, 9)
    for x in (14, 40):
        s.nozzle(x, 362, 12, 14)
    s.axis(M, [(0, 344), (56, 340), (60, 360), (0, 362)])
    return s


# =============================================================================================
# 2. Наконечник — широкая дельта, спинальное орудие, светящиеся кромки
# =============================================================================================
def arrowhead():
    s = Dark(256, 384)
    # дельта-крыло
    s.axis(M, [(0, 30), (30, 90), (70, 190), (118, 296), (112, 318), (80, 312), (60, 330), (0, 334)],
           cuts=[[(26, 110), (104, 300)], [(40, 200), (90, 300)], [(0, 250), (70, 290)]])
    # передние кромки — светлая окантовка и прорезь
    s.pair(L, [(30, 88), (36, 90), (118, 290), (112, 296)])
    s.slit([(34, 108), (102, 276)], 1.8)
    # ступенчатая надстройка
    s.axis(L, [(0, 50), (16, 92), (34, 170), (40, 260), (30, 300), (0, 306)],
           cuts=[[(0, 140), (28, 140)], [(0, 210), (38, 210)], [(0, 270), (36, 270)]])
    s.axis(M, [(0, 150), (14, 156), (18, 250), (0, 258)])
    # спинальное орудие
    s.axis(D, [(0, 2), (3, 6), (3, 60), (0, 64)], bevel=False)
    s.line([(0, 6), (0, 56)], 1.6, pair=False)
    s.dot(0, 6, 5, EYE, pair=False)
    s.axis(M, [(0, 56), (8, 62), (10, 96), (0, 100)])
    # смотровая щель
    s.axis(D, [(0, 196), (14, 194), (16, 200), (0, 204)], bevel=False)
    s.line([(0, 199), (13, 198)], 1.6)
    for (x, y) in ((56, 224), (84, 270)):
        gun(s, x, y, 7)
    vents(s, 42, 280, 4, 12)
    for x in (12, 34, 56):
        s.nozzle(x, 342, 10, 12)
    s.axis(M, [(0, 324), (70, 320), (72, 340), (0, 342)])
    return s


# =============================================================================================
# 3. Молот — широкая носовая плита с батареей орудий, узкая шея, тяжёлая корма
# =============================================================================================
def hammer():
    s = Dark(256, 384)
    # носовая плита
    s.axis(M, [(0, 30), (96, 30), (116, 50), (112, 84), (90, 98), (0, 98)],
           cuts=[[(0, 64), (110, 64)], [(40, 30), (40, 98)], [(80, 30), (80, 98)]])
    s.axis(L, [(0, 40), (88, 40), (102, 54), (98, 76), (84, 86), (0, 86)])
    for x in (12, 36, 60, 84):                                 # батарея орудий
        s.axis(D, [(x - 4, 22), (x + 4, 22), (x + 4, 40), (x - 4, 40)], bevel=False) if False else None
        s.rect(D, x - 3.5, 20, x + 3.5, 36, bevel=False)
        s.dot(x, 24, 3.2)
    s.slit([(10, 74), (92, 74)], 2.0)
    # шея
    s.axis(L, [(0, 96), (20, 96), (24, 180), (0, 184)], cuts=[[(0, 130), (22, 130)]])
    s.slit([(0, 104), (0, 176)], 2.2, pair=False)
    # корма
    s.axis(M, [(0, 170), (40, 176), (72, 220), (76, 300), (54, 340), (0, 344)],
           cuts=[[(0, 240), (74, 240)], [(36, 180), (40, 336)], [(0, 300), (70, 300)]])
    s.axis(L, [(0, 196), (26, 200), (44, 236), (44, 296), (28, 320), (0, 322)],
           cuts=[[(0, 260), (44, 260)]])
    plate(s, M, [(72, 228), (104, 212), (108, 222), (96, 296), (76, 300)], slit=[(84, 232), (96, 284)])
    gun(s, 30, 226, 8)
    gun(s, 0, 286, 9, back=True)
    vents(s, 50, 300, 3, 10)
    for x in (12, 38):
        s.nozzle(x, 356, 12, 14)
    s.axis(M, [(0, 338), (54, 336), (56, 354), (0, 356)])
    return s


# =============================================================================================
# 4. Дредноут — длинный ступенчатый линкор, бортовые спонсоны с шипами, много башен
# =============================================================================================
def dreadnought():
    s = Dark(192, 384)
    for y0 in (110, 200):                                      # спонсоны
        plate(s, M, [(40, y0), (70, y0 - 16), (76, y0 - 6), (76, y0 + 50), (44, y0 + 62)],
              slit=[(54, y0 + 6), (68, y0 + 44)], cuts=[[(44, y0 + 30), (76, y0 + 24)]])
        s.pair(L, [(70, y0 - 16), (82, y0 - 40), (78, y0 - 8)])        # шип вперёд
    s.axis(L, [(0, 10), (12, 40), (26, 90), (40, 100), (42, 290), (36, 330), (20, 350), (0, 352)],
           cuts=[[(0, 100), (40, 100)], [(0, 170), (42, 170)], [(0, 240), (42, 240)], [(0, 310), (40, 310)],
                 [(24, 60), (28, 340)]])
    s.axis(M, [(0, 60), (10, 80), (18, 130), (20, 300), (0, 312)], cuts=[[(0, 200), (20, 200)]])
    s.slit([(0, 24), (0, 300)], 2.4, pair=False)
    for y in (90, 150, 220):
        gun(s, 0, y, 9)
    for y in (130, 260):
        gun(s, 30, y, 7)
    s.axis(D, [(0, 318), (14, 318), (14, 324), (0, 324)], bevel=False)
    s.line([(0, 321), (12, 321)], 1.6)
    vents(s, 30, 290, 4, 8)
    for x in (0, 16, 30):
        s.nozzle(x, 364, 9, 12)
    s.axis(M, [(0, 346), (40, 344), (42, 362), (0, 364)])
    return s


# =============================================================================================
# 5. Шеврон — крылья стреловидностью вперёд, орудийные гондолы на концах
# =============================================================================================
def chevron():
    s = Dark(256, 384)
    # крылья вперёд: корень сзади, кончик впереди
    s.pair(M, [(20, 250), (106, 70), (118, 76), (40, 290)],
           cuts=[[(30, 252), (108, 84)], [(60, 190), (80, 200)]])
    s.pair(L, [(104, 74), (110, 64), (122, 70), (118, 82)])
    s.slit([(34, 262), (104, 98)], 1.8)
    # гондолы на концах крыльев
    s.pair(M, [(104, 28), (114, 24), (122, 34), (122, 96), (106, 96)], cuts=[[(104, 60), (122, 60)]])
    s.rect(D, 111, 8, 115, 28, bevel=False)
    s.dot(113, 12, 3.4)
    # фюзеляж
    s.axis(L, [(0, 30), (12, 70), (22, 150), (26, 250), (18, 320), (0, 330)],
           cuts=[[(0, 120), (20, 120)], [(0, 200), (24, 200)], [(0, 280), (24, 280)]])
    s.axis(M, [(0, 80), (8, 96), (10, 250), (0, 260)])
    s.slit([(0, 92), (0, 250)], 2.2, pair=False)
    s.axis(D, [(0, 56), (8, 60), (9, 68), (0, 70)], bevel=False)
    s.line([(0, 63), (7, 63)], 1.6)
    gun(s, 0, 160, 8)
    plate(s, M, [(24, 270), (52, 286), (50, 310), (22, 316)])
    for x in (10, 32):
        s.nozzle(x, 344, 10, 14)
    s.axis(M, [(0, 318), (42, 318), (44, 342), (0, 344)])
    return s


# =============================================================================================
# 6. Каратель — шестигранное ядро, три клинка вперёд с горящими кромками
# =============================================================================================
def punisher():
    s = Dark(256, 384)
    # боковые клинки
    s.pair(M, [(36, 150), (70, 30), (80, 26), (78, 60), (60, 170)], cuts=[[(48, 146), (74, 50)]])
    s.slit([(52, 150), (74, 54)], 1.8)
    # центральный клинок
    s.axis(L, [(0, 6), (10, 40), (14, 150), (0, 156)], cuts=[[(0, 80), (12, 80)]])
    s.slit([(0, 20), (0, 148)], 2.0, pair=False)
    # ядро — шестигранник
    s.axis(M, [(0, 130), (60, 160), (72, 230), (60, 300), (0, 330)],
           cuts=[[(0, 230), (72, 230)], [(30, 146), (34, 316)]])
    s.axis(L, [(0, 156), (40, 176), (48, 230), (40, 284), (0, 304)], cuts=[[(0, 230), (48, 230)]])
    s.axis(D, [(0, 206), (20, 216), (20, 244), (0, 254)], bevel=False)
    s.dot(0, 230, 14, GLOW, pair=False)
    s.dot(0, 230, 6, EYE, pair=False)
    plate(s, M, [(66, 200), (96, 190), (100, 200), (92, 262), (68, 264)], slit=[(78, 206), (90, 252)])
    gun(s, 34, 176, 7)
    gun(s, 34, 284, 7, back=True)
    vents(s, 50, 240, 3, 10)
    for x in (12, 36):
        s.nozzle(x, 346, 11, 14)
    s.axis(M, [(0, 322), (50, 320), (52, 344), (0, 346)])
    return s


VARIANTS = [
    ("Разлом", "раздвоенный нос, канал главного орудия", rift),
    ("Наконечник", "дельта, спинальное орудие", arrowhead),
    ("Молот", "носовая плита с батареей орудий", hammer),
    ("Дредноут", "ступенчатый линкор, спонсоны с шипами", dreadnought),
    ("Шеврон", "крылья вперёд, орудийные гондолы", chevron),
    ("Каратель", "ядро и три клинка вперёд", punisher),
]


def _emissive(size, items):
    """Слой свечения (RGB float, аддитивно): ядро + мягкий ореол."""
    from PIL import Image, ImageDraw, ImageFilter
    w, h = size
    core = Image.new("RGB", (w, h))
    dc = ImageDraw.Draw(core)
    for kind, data, scale in items:
        if kind == "dot":
            (x, y, r, col) = data
            rr = max(1.0, r * scale * 0.45)
            dc.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col)
        else:
            (pts, wd, col) = data
            dc.line(pts, fill=col, width=max(1, round(wd * scale)))
    out = np.asarray(core, np.float32) / 255.0 * 0.9
    for rad, k in HALO:
        out += np.asarray(core.filter(ImageFilter.GaussianBlur(rad)), np.float32) / 255.0 * k
    return out


def render_sheet(out_path: str, single_dir: str | None = None) -> None:
    from PIL import Image, ImageDraw, ImageFont
    from types import SimpleNamespace
    from game.gpu import GPUDisplay
    from game.render import Starfield
    from game.ships_gl import ShipRenderer
    pygame.display.init()
    display = GPUDisplay()
    size = display.open((1800, 1100), False)
    w, h = size
    ships = [(name, sub, make()) for name, sub, make in VARIANTS]
    sprites = {f"v{i}": (s.render(), s.engines_norm()) for i, (_, _, s) in enumerate(ships)}
    sr = ShipRenderer(display.ctx, "", sprites, palette=PALETTE)
    try:
        font = ImageFont.truetype(os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf"), 30)
        sm = ImageFont.truetype(os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf"), 21)
    except OSError:
        font = sm = ImageFont.load_default()

    def frame(layout):
        display.clear()
        display.draw_starfield(Starfield(), SimpleNamespace(center_x=0.0, center_y=0.0, zoom=1.0))
        glows = []
        star = (-w * 0.3, -h * 0.5)
        for i, x, y, length in layout:
            s = ships[i][2]
            la = math.atan2(star[1] - y, star[0] - x)
            sr.draw(f"v{i}", [(x, y, length, 0.0, la, 0.35, 0.0, 0.3)], size, 2.0)
            k = length / s.h

            def sp(px, py):
                return (x + px * k, y + (py / s.h - 0.5) * length)
            for g in s.glows:
                if g[0] == "dot":
                    _, gx, gy, r, col = g
                    glows.append(("dot", (*sp(gx, gy), r, col), k))
                else:
                    _, pts, wd, col = g
                    glows.append(("line", ([sp(*p) for p in pts], wd, col), k))
        img = np.asarray(Image.frombytes("RGB", size, display.read_pixels()).transpose(Image.FLIP_TOP_BOTTOM),
                         np.float32) / 255.0
        img = np.clip(img + _emissive(size, glows), 0, 1)
        return Image.fromarray((img * 255 + 0.5).astype(np.uint8))

    cols, rows = 3, 2
    cw, ch = w / cols, (h - 70) / rows
    layout = [(i, cw * (i % cols + 0.5), 70 + ch * (i // cols + 0.5) + 10, ch * 0.80) for i in range(len(ships))]
    img = frame([(i, x, y, ln) for i, x, y, ln in layout])
    d = ImageDraw.Draw(img)
    d.text((34, 20), TITLE, fill=(235, 200, 196), font=font)
    for i, (name, sub, _) in enumerate(ships):
        x = cw * (i % cols) + 30
        y = 70 + ch * (i // cols) + 6
        d.text((x, y), f"A{i + 1}  {name}", fill=(255, 120, 100), font=sm)
        d.text((x, y + 26), sub, fill=(170, 150, 150), font=sm)
    img.save(out_path)
    print("лист:", out_path)
    if single_dir:
        os.makedirs(single_dir, exist_ok=True)
        for i, (name, _, _) in enumerate(ships):
            big = frame([(i, w / 2, h / 2, h * 0.9)])
            big = big.crop((round(w / 2 - h * 0.42), 0, round(w / 2 + h * 0.42), h))
            big.save(os.path.join(single_dir, f"abaddon_A{i + 1}.png"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="abaddon.png")
    ap.add_argument("--single", help="папка: каждый вариант отдельным PNG")
    args = ap.parse_args()
    render_sheet(args.out, args.single)


if __name__ == "__main__":
    main()
