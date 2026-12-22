"""Эскизы кораблей на выбор (только картинки, в игру не идут).

Три «семейства» (линкор / транспорт / добывающий у каждого), в стиле исходных спрайтов:
2.5D, один цвет, различие тонами. Детали собираются из частей: у каждой части фаска (тёмная
кромка внутри контура), пропилы-швы, мелкие детали («гриблы»), тёмный общий контур.
Готовые силуэты освещаются тем же шейдером, что и в демо (game/ships_gl.py), палитра «сталь».

Запуск:  py tools\\ship_concepts.py --out concepts.png [--palette steel|ice] [--flat flat.png]
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
import pygame  # noqa: E402

L, M, D = 0.93, 0.66, 0.16          # тона: светлый, средний, тёмный (яркость)
SS = 4


def tone_rgb(t):
    base = np.array([0.82, 0.93, 1.0])        # голубоватый — как исходники (шейдер берёт только яркость)
    return tuple(int(min(255, c * t * 255 / 0.93)) for c in base)


def bez(p0, p1, p2, n=12):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in (i / n for i in range(n + 1))]


class Ship:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.parts = []          # (тон, многоугольник, фаска, швы)
        self.engines = []

    def _sym(self, pts):     # правая половина у оси → весь многоугольник
        return list(pts) + [(-x, y) for x, y in reversed(pts) if x != 0]

    def axis(self, t, pts, cuts=(), bevel=True):
        self.parts.append((t, self._sym(pts), bevel, [c for s in cuts for c in (s, [(-x, y) for x, y in s])]))

    def pair(self, t, pts, cuts=(), bevel=True):
        mir = [(-x, y) for x, y in pts]
        self.parts.append((t, list(pts), bevel, list(cuts)))
        self.parts.append((t, mir, bevel, [[(-x, y) for x, y in s] for s in cuts]))

    def rect(self, t, x0, y0, x1, y1, pair=True, bevel=True):
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        if pair:
            self.pair(t, pts, bevel=bevel)
        else:
            self.parts.append((t, pts, bevel, []))

    def nozzle(self, x, y, w, h):
        self.rect(D, x - w / 2, y - h, x + w / 2, y, pair=x != 0, bevel=False)
        self.engines.append((x, y, w / 2))
        if x != 0:
            self.engines.append((-x, y, w / 2))

    # --- отрисовка -----------------------------------------------------------------------
    def render(self) -> np.ndarray:
        W, H = self.w * SS, self.h * SS
        cx = self.w / 2

        def scr(pts):
            return [((cx + x) * SS, y * SS) for x, y in pts]

        def mask_of(poly):
            s = pygame.Surface((W, H), pygame.SRCALPHA)
            pygame.draw.polygon(s, (255, 255, 255, 255), scr(poly))
            return pygame.surfarray.array_alpha(s).T > 127

        def erode(m, r):
            out = m.copy()
            for _ in range(r):
                n = out.copy()
                n[1:, :] &= out[:-1, :]
                n[:-1, :] &= out[1:, :]
                n[:, 1:] &= out[:, :-1]
                n[:, :-1] &= out[:, 1:]
                out = n
            return out

        img = np.zeros((H, W), np.float32)
        cover = np.zeros((H, W), bool)
        for t, poly, bevel, cuts in self.parts:
            m = mask_of(poly)
            img[m] = t
            if bevel and t > 0.3:
                inner = erode(m, int(2.2 * SS))
                band = m & ~inner
                # верхний-левый край светлее, нижний-правый темнее (фаска «под углом»)
                yy, xx = np.nonzero(band)
                if len(yy):
                    cy_, cx_ = np.mean(np.nonzero(m), axis=1)
                    k = np.where((yy - cy_) * 0.8 + (xx - cx_) * 0.3 < 0, 1.06, 0.78)
                    img[yy, xx] = np.clip(t * k, 0, 1)
            if cuts:
                s = pygame.Surface((W, H), pygame.SRCALPHA)
                for seg in cuts:
                    pygame.draw.lines(s, (255, 255, 255, 255), False, scr(seg), max(2, int(0.9 * SS)))
                cm = (pygame.surfarray.array_alpha(s).T > 127) & erode(m, SS)
                if getattr(self, "plates", False) and t > 0.3:
                    # плиты между швами — каждая чуть своего тона
                    from scipy import ndimage
                    lab, n = ndimage.label(m & ~cm)
                    jit = 1.0 + (np.random.default_rng(len(self.parts) * 7 + n).random(n + 1) - 0.5) * 0.14
                    sel = lab > 0
                    img[sel] = np.clip(img[sel] * jit[lab[sel]], 0, 1)
                img[cm] = t * 0.5
            cover |= m
        # общий тёмный контур
        grow = cover.copy()
        for _ in range(int(1.6 * SS)):
            n = grow.copy()
            n[1:, :] |= grow[:-1, :]
            n[:-1, :] |= grow[1:, :]
            n[:, 1:] |= grow[:, :-1]
            n[:, :-1] |= grow[:, 1:]
            grow = n
        outline = grow & ~cover
        rgb = np.zeros((H, W, 3), np.float32)
        base = np.array([0.82, 0.93, 1.0], np.float32) / 0.93
        rgb[cover] = img[cover, None] * base
        rgb[outline] = np.array([0.05, 0.09, 0.15])
        alpha = (cover | outline).astype(np.float32)
        # уменьшение с усреднением (сглаживание)
        rgba = np.dstack([rgb * alpha[..., None], alpha])
        rgba = rgba.reshape(self.h, SS, self.w, SS, 4).mean(axis=(1, 3))
        a = rgba[..., 3:4]
        rgba[..., :3] = np.where(a > 1e-4, rgba[..., :3] / np.maximum(a, 1e-4), 0)
        return np.clip(rgba * 255 + 0.5, 0, 255).astype(np.uint8)

    def engines_norm(self):
        return tuple((0.5 + x / self.w, y / self.h, r / self.w) for x, y, r in self.engines[:4])


# =============================================================================================
# Семейство A — «Клинок»: острые, военные, шевроны
# =============================================================================================
def a_battleship():
    s = Ship(192, 384)
    s.pair(M, [(28, 168), (58, 212), (86, 282), (94, 330), (88, 344), (70, 330), (52, 300), (36, 262), (26, 228)],
           cuts=[[(40, 222), (76, 318)]])
    s.pair(L, [(66, 280), (86, 284), (92, 330), (82, 336)])
    s.axis(M, [(0, 326), (28, 326), (34, 348), (30, 372), (0, 374)], cuts=[[(0, 346), (32, 346)]])
    s.axis(L, [(0, 0), (6, 24), (12, 64), (22, 104), (26, 150), (34, 196), (38, 250), (46, 296), (44, 326), (30, 334), (0, 336)],
           cuts=[[(0, 112), (22, 132)], [(0, 172), (30, 196)], [(0, 232), (36, 258)], [(0, 290), (42, 314)],
                 [(14, 122), (20, 300)]])
    s.pair(M, [(22, 118), (30, 150), (34, 194), (26, 198), (20, 150)])
    s.pair(M, [(36, 256), (44, 294), (38, 300), (30, 262)])
    s.axis(L, [(0, 34), (4, 56), (6, 150), (8, 240), (5, 298), (0, 304)])
    s.axis(D, [(0, 70), (2, 72), (2, 140), (0, 142)], bevel=False)
    s.pair(D, [(15, 208), (18, 210), (21, 248), (18, 250)], bevel=False)
    s.axis(M, [(0, 178), (10, 182), (12, 214), (0, 218)])
    s.axis(D, [(0, 187), (7, 189), (7, 194), (0, 195)], bevel=False)
    s.rect(M, 27, 268, 33, 284)
    s.rect(D, 24, 312, 30, 320, bevel=False)
    for x, w in ((8, 9), (22, 8)):
        s.nozzle(x, 380, w, 12)
    return s


def a_transport():
    s = Ship(128, 256)
    s.pair(M, [(29, 40), (40, 60), (42, 218), (34, 238), (28, 230)], cuts=[[(36, 90), (36, 200)]])
    s.axis(L, [(0, 0), (12, 10), (24, 34), (30, 58), (30, 226), (22, 244), (0, 248)],
           cuts=[[(0, 52), (30, 52)], [(0, 94), (30, 94)], [(0, 136), (30, 136)], [(0, 178), (30, 178)],
                 [(0, 220), (30, 220)]])
    s.axis(D, [(0, 14), (8, 18), (14, 32), (0, 35)], bevel=False)
    for y in (57, 99, 141, 183):
        s.pair(M, [(5, y + 3), (8, y), (25, y), (25, y + 31), (22, y + 34), (5, y + 34)])
        s.pair(D, [(10, y + 8), (21, y + 8), (21, y + 11), (10, y + 11)], bevel=False)
    s.rect(D, 33, 70, 37, 82, bevel=False)
    s.rect(D, 33, 150, 37, 162, bevel=False)
    s.axis(M, [(0, 226), (20, 226), (24, 246), (0, 250)])
    s.nozzle(8, 256, 8, 10)
    s.nozzle(18, 254, 6, 9)
    return s


def a_miner():
    s = Ship(160, 256)
    s.pair(M, [(22, 42), (34, 4), (43, 10), (49, 60), (46, 110), (36, 128), (27, 112)],
           cuts=[[(36, 22), (45, 100)]])
    s.pair(D, [(27, 52), (33, 26), (37, 30), (38, 92), (31, 100)], bevel=False)
    s.pair(M, [(30, 150), (52, 166), (58, 214), (48, 232), (32, 222)], cuts=[[(34, 170), (54, 200)]])
    s.axis(L, [(0, 58), (16, 62), (28, 90), (34, 140), (32, 196), (22, 228), (0, 234)],
           cuts=[[(0, 98), (28, 98)], [(0, 168), (32, 168)], [(0, 202), (30, 202)]])
    s.axis(D, [(0, 108), (15, 128), (0, 148)], bevel=False)
    s.axis(L, [(0, 117), (8, 128), (0, 139)])
    s.axis(M, [(0, 68), (10, 72), (10, 90), (0, 94)])
    s.axis(D, [(0, 75), (6, 77), (6, 81), (0, 82)], bevel=False)
    s.pair(M, [(28, 218), (46, 218), (48, 238), (30, 242)])
    s.nozzle(38, 248, 9, 10)
    return s


# =============================================================================================
# Семейство B — «Броня»: тяжёлые ступенчатые плиты, индустриальные
# =============================================================================================
def b_battleship():
    s = Ship(192, 384)
    s.pair(M, [(40, 88), (62, 98), (70, 176), (82, 186), (84, 300), (68, 332), (46, 332), (40, 300)],
           cuts=[[(48, 140), (66, 140)], [(46, 250), (82, 250)]])
    s.axis(L, [(0, 8), (18, 18), (30, 48), (36, 98), (44, 108), (46, 300), (40, 340), (0, 346)],
           cuts=[[(0, 140), (36, 140)], [(0, 190), (44, 190)], [(30, 100), (30, 330)], [(0, 300), (44, 300)]])
    s.pair(L, [(46, 118), (64, 124), (66, 176), (46, 180)])
    s.pair(L, [(48, 196), (76, 200), (78, 290), (48, 296)], cuts=[[(52, 230), (76, 230)], [(52, 260), (76, 260)]])
    s.axis(M, [(0, 58), (15, 62), (17, 250), (0, 256)])
    s.axis(L, [(0, 198), (12, 200), (12, 238), (0, 240)])
    s.axis(D, [(0, 204), (8, 205), (8, 209), (0, 210)], bevel=False)
    for y in (78, 118, 150):
        s.rect(M, 19, y, 31, y + 16)
        s.rect(D, 24, y - 16, 26, y, bevel=False)
    s.axis(M, [(0, 340), (34, 340), (38, 372), (0, 376)], cuts=[[(0, 356), (36, 356)]])
    for x in (6, 18, 30):
        s.nozzle(x, 382, 8, 10)
    return s


def b_transport():
    s = Ship(128, 256)
    s.axis(M, [(0, 2), (20, 4), (28, 18), (28, 44), (0, 46)], cuts=[[(0, 30), (28, 30)]])
    s.axis(D, [(0, 8), (16, 9), (20, 18), (0, 20)], bevel=False)
    s.axis(M, [(0, 44), (8, 44), (8, 236), (0, 236)])
    for row in range(4):
        y = 50 + row * 46
        s.pair(L, [(9, y), (40, y), (42, y + 4), (42, y + 38), (40, y + 42), (9, y + 42)],
               cuts=[[(14, y + 10), (38, y + 10)], [(14, y + 21), (38, y + 21)], [(14, y + 32), (38, y + 32)]])
    s.axis(L, [(0, 232), (30, 232), (34, 250), (0, 252)])
    s.nozzle(10, 256, 9, 8)
    s.nozzle(24, 256, 8, 8)
    return s


def b_miner():
    s = Ship(160, 256)
    s.axis(M, [(0, 6), (56, 10), (64, 26), (60, 52), (40, 62), (0, 64)],
           cuts=[[(10, 12), (10, 60)], [(22, 12), (22, 60)], [(34, 12), (34, 60)], [(46, 14), (46, 56)]])
    s.axis(D, [(0, 0), (52, 2), (54, 8), (0, 8)], bevel=False)
    s.pair(M, [(18, 62), (30, 62), (30, 80), (18, 80)])
    s.axis(L, [(0, 78), (30, 80), (36, 100), (36, 200), (28, 230), (0, 234)],
           cuts=[[(0, 120), (36, 120)], [(0, 170), (36, 170)], [(18, 82), (18, 228)]])
    s.pair(M, [(36, 110), (56, 114), (58, 196), (36, 200)], cuts=[[(38, 140), (56, 140)], [(38, 168), (56, 168)]])
    s.axis(M, [(0, 128), (12, 130), (12, 162), (0, 164)])
    s.axis(D, [(0, 136), (7, 137), (7, 155), (0, 156)], bevel=False)
    s.pair(M, [(14, 226), (34, 226), (36, 246), (16, 248)])
    s.nozzle(25, 254, 12, 9)
    return s


# =============================================================================================
# Семейство C — «Хищник»: изогнутые, стреловидные, ближе к исходникам
# =============================================================================================
def c_battleship():
    s = Ship(192, 384)
    wing = bez((24, 150), (96, 210), (88, 352)) + bez((88, 352), (60, 320), (30, 300))
    s.pair(M, wing, cuts=[bez((34, 190), (80, 236), (78, 330))])
    fork = bez((22, 120), (52, 60), (44, 20)) + [(50, 26)] + bez((56, 40), (58, 120), (34, 170))
    s.pair(M, fork, cuts=[bez((30, 120), (50, 80), (48, 40))])
    hull = bez((0, 6), (24, 80), (28, 180)) + bez((28, 180), (40, 280), (30, 356)) + [(0, 362)]
    s.axis(L, hull, cuts=[[(0, 150), (26, 168)], [(0, 230), (32, 252)], [(12, 60), (20, 320)]])
    s.axis(M, bez((0, 60), (12, 120), (10, 210)) + [(0, 214)])
    s.axis(D, [(0, 90), (3, 92), (4, 180), (0, 182)], bevel=False)
    s.pair(L, [(66, 292), (86, 300), (90, 348), (80, 352)])
    s.axis(M, [(0, 330), (26, 330), (28, 370), (0, 372)])
    s.nozzle(8, 378, 9, 10)
    s.nozzle(21, 376, 7, 9)
    return s


def c_transport():
    s = Ship(128, 256)
    rib = bez((26, 70), (50, 140), (28, 230)) + [(22, 230)] + bez((22, 230), (40, 140), (20, 74))
    s.pair(M, rib)
    s.axis(L, bez((0, 0), (30, 20), (28, 60)) + [(16, 70), (0, 72)], cuts=[[(0, 52), (26, 52)]])
    s.axis(D, bez((0, 12), (14, 18), (14, 36)) + [(0, 38)], bevel=False)
    s.axis(M, [(0, 70), (10, 70), (10, 236), (0, 236)])
    for y in (80, 124, 168):
        s.axis(L, bez((0, y), (30, y + 4), (30, y + 20)) + bez((30, y + 20), (30, y + 36), (0, y + 40)),
               cuts=[[(0, y + 20), (28, y + 20)]])
    s.axis(L, [(0, 214), (22, 216), (26, 246), (0, 250)])
    s.nozzle(9, 255, 9, 9)
    return s


def c_miner():
    s = Ship(160, 256)
    claw = bez((24, 124), (78, 112), (68, 30)) + [(56, 6)] + bez((48, 32), (50, 88), (20, 98))
    s.pair(M, claw, cuts=[bez((30, 114), (64, 102), (60, 40))])
    s.pair(D, [(40, 70), (52, 62), (54, 92), (44, 98)], bevel=False)
    s.pair(L, [(56, 6), (64, 22), (60, 34), (52, 26)])
    s.axis(L, bez((0, 84), (40, 100), (36, 170)) + bez((36, 170), (32, 220), (0, 236)),
           cuts=[[(0, 190), (34, 190)]])
    s.axis(D, bez((0, 112), (22, 116), (22, 140)) + bez((22, 140), (22, 164), (0, 168)), bevel=False)
    s.axis(M, bez((0, 120), (14, 124), (14, 140)) + bez((14, 140), (14, 156), (0, 160)))
    s.pair(M, [(30, 180), (48, 190), (46, 232), (32, 236)], cuts=[[(34, 200), (46, 206)]])
    s.pair(M, [(32, 130), (46, 140), (44, 170), (34, 172)])
    s.nozzle(39, 244, 9, 10)
    return s


FAMILIES = [("A «Клинок»", (a_battleship, a_transport, a_miner)),
            ("B «Броня»", (b_battleship, b_transport, b_miner)),
            ("C «Хищник»", (c_battleship, c_transport, c_miner))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--flat", help="ещё и плоские силуэты в отдельный PNG")
    ap.add_argument("--palette", default="steel")
    ap.add_argument("--size", default="1600x1000")
    args = ap.parse_args()
    from PIL import Image, ImageDraw, ImageFont
    from types import SimpleNamespace
    from game.gpu import GPUDisplay
    from game.render import Starfield
    from game.ships_gl import ShipRenderer
    pygame.display.init()
    display = GPUDisplay()
    w, h = (int(v) for v in args.size.lower().split("x"))
    size = display.open((w, h), False)
    w, h = size
    built = [[f() for f in fs] for _, fs in FAMILIES]
    display.clear()
    display.draw_starfield(Starfield(), SimpleNamespace(center_x=0.0, center_y=0.0, zoom=1.0))
    row_h = h / len(FAMILIES)
    star = (-w * 0.2, -h * 0.4)                          # звезда слева сверху, за кадром
    for ri, ships in enumerate(built):
        sprites = {f"k{i}": (s.render(), s.engines_norm()) for i, s in enumerate(ships)}
        sr = ShipRenderer(display.ctx, "", sprites, palette=args.palette)
        y = row_h * (ri + 0.5) + 10
        for i, s in enumerate(ships):
            x = w * (0.3 + 0.22 * i)
            length = row_h * 0.82 * (s.h / 384) ** 0.6
            la = math.atan2(star[1] - y, star[0] - x)
            sr.draw(f"k{i}", [(x, y, length, 0.0, la, 0.0, 0.0, 0.3)], size, 2.0)
    data = display.read_pixels()
    img = Image.frombytes("RGB", size, data).transpose(Image.FLIP_TOP_BOTTOM)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf"), 26)
        sm = ImageFont.truetype(os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf"), 17)
    except OSError:
        font = sm = ImageFont.load_default()
    for ri, (name, _) in enumerate(FAMILIES):
        y = row_h * ri
        d.text((40, y + row_h * 0.42), name, fill=(215, 225, 240), font=font)
        d.text((40, y + row_h * 0.42 + 36), "линкор · транспорт · добывающий", fill=(140, 150, 165), font=sm)
        if ri:
            d.line([(30, y), (w - 30, y)], fill=(40, 48, 64), width=1)
    img.save(args.out)
    print("эскизы:", args.out)
    if args.flat:
        tiles = [[Image.fromarray(s.render()) for s in ships] for ships in built]
        W = 3 * 220 + 40
        H = sum(max(t.height for t in row) + 30 for row in tiles) + 20
        sheet = Image.new("RGBA", (W, H), (26, 30, 42, 255))
        y = 15
        for row in tiles:
            x = 20
            for t in row:
                sheet.alpha_composite(t, (x + (200 - t.width) // 2, y))
                x += 220
            y += max(t.height for t in row) + 30
        sheet.convert("RGB").save(args.flat)
        print("плоские:", args.flat)


if __name__ == "__main__":
    main()
