"""Abaddon — «ближе к реальности»: эскизы вражеских кораблей в духе твёрдой НФ (только картинки).

Функциональные формы вместо фэнтези: бронеплиты, рельсы орудий, радиаторы, фермы, баки,
башни и точечная ПРО, ряды иллюминаторов (дают масштаб), антенны. Красного — мало: ходовые огни,
сопла, заряд главного калибра. Рендер — тот же, что в tools/abaddon_concepts.py.

Запуск:  py tools\\abaddon_real.py --out abaddon_real.png [--single папка]
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import abaddon_concepts as ac  # noqa: E402
from abaddon_concepts import Dark  # noqa: E402
from ship_concepts import D, L, M  # noqa: E402
from ship_gen import octagon  # noqa: E402

RED = (255, 60, 34)
WARM = (230, 168, 120)        # иллюминаторы
WIN = 0.7                     # размер точки иллюминатора

M2 = 0.52                     # промежуточный тон (темнее среднего)


# --- детали ---------------------------------------------------------------------------------
def poly_rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def panels(s, t, x0, y0, x1, y1, nx, ny, pair=True):
    """Прямоугольник с сеткой швов (бронепанели)."""
    cuts = [[(x0 + (x1 - x0) * i / nx, y0), (x0 + (x1 - x0) * i / nx, y1)] for i in range(1, nx)]
    cuts += [[(x0, y0 + (y1 - y0) * j / ny), (x1, y0 + (y1 - y0) * j / ny)] for j in range(1, ny)]
    if pair:
        s.pair(t, poly_rect(x0, y0, x1, y1), cuts=cuts)
    else:
        s.parts.append((t, poly_rect(x0, y0, x1, y1), True, cuts))


def greebles(s, rng, x0, y0, x1, y1, n, a=(2.0, 5.0), pair=True):
    """Мелкие технические детали: коробки, люки, патрубки."""
    for _ in range(n):
        w, h = rng.uniform(*a), rng.uniform(*a)
        x, y = rng.uniform(x0, x1 - w), rng.uniform(y0, y1 - h)
        t = rng.choices((L, M, M2, D), weights=(4, 4, 2, 1))[0]
        s.rect(t, x, y, x + w, y + h, pair=pair and x > 0.5, bevel=t != D and min(w, h) > 3)


def radiator(s, x0, y0, x1, y1, n=10, pair=True, horizontal=True):
    """Панель радиатора: тонкие рёбра поперёк."""
    if horizontal:
        cuts = [[(x0 + (x1 - x0) * i / n, y0 + 1), (x0 + (x1 - x0) * i / n, y1 - 1)] for i in range(1, n)]
    else:
        cuts = [[(x0 + 1, y0 + (y1 - y0) * i / n), (x1 - 1, y0 + (y1 - y0) * i / n)] for i in range(1, n)]
    pts = poly_rect(x0, y0, x1, y1)
    if pair:
        s.pair(M, pts, cuts=cuts)
    else:
        s.parts.append((M, pts, True, cuts))
    s.rect(D, x0 - 1, y0, x0, y1, pair=pair, bevel=False)


def truss(s, x, y0, y1, w, n):
    """Ферма вдоль оси: два пояса и раскосы."""
    for sx in (-1, 1):
        xx = x + sx * w
        s.parts.append((M, poly_rect(xx - 1.4, y0, xx + 1.4, y1), False, []))
    step = (y1 - y0) / n
    for i in range(n):
        ya, yb = y0 + i * step, y0 + (i + 1) * step
        a, b = (x - w, ya), (x + w, yb)
        if i % 2:
            a, b = (x + w, ya), (x - w, yb)
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        nx, ny = -dy / ln * 0.9, dx / ln * 0.9
        s.parts.append((M2, [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny),
                             (a[0] - nx, a[1] - ny)], False, []))
        s.parts.append((M, poly_rect(x - w, yb - 1, x + w, yb + 1), False, []))


def tank(s, cx, cy, r, pair=True):
    ring = [(cx + r * math.cos(i * math.pi / 10), cy + r * math.sin(i * math.pi / 10)) for i in range(20)]
    hi = [(cx - r * 0.25 + r * 0.45 * math.cos(i * math.pi / 8), cy - r * 0.25 + r * 0.45 * math.sin(i * math.pi / 8))
          for i in range(16)]
    if pair:
        s.pair(M, ring, cuts=[[(cx - r, cy), (cx + r, cy)]])
        s.pair(L, hi, bevel=False)
    else:
        s.parts.append((M, ring, True, [[(cx - r, cy), (cx + r, cy)]]))
        s.parts.append((L, hi, False, []))


def turret(s, x, y, r, barrel=2.4, n=2, back=False):
    """Башня главного калибра: основание, рубка, стволы."""
    pair = x != 0
    bl = r * barrel
    for i in range(n):
        dx = (i - (n - 1) / 2) * r * 0.42
        y0, y1 = (y, y + bl) if back else (y - bl, y)
        s.rect(D, x + dx - 0.8, y0, x + dx + 0.8, y1, pair=pair, bevel=False)
        s.rect(M2, x + dx - 1.3, (y1 - 3) if back else y0, x + dx + 1.3, (y1) if back else y0 + 3, pair=pair,
               bevel=False)
    base = octagon(x, y, r)
    top = [(x - r * 0.62, y - r * (0.2 if back else 0.75)), (x + r * 0.62, y - r * (0.2 if back else 0.75)),
           (x + r * 0.7, y + r * (0.75 if back else 0.2)), (x - r * 0.7, y + r * (0.75 if back else 0.2))]
    if pair:
        s.pair(M, base)
        s.pair(L, top)
    else:
        s.parts.append((M, base, True, []))
        s.parts.append((L, top, True, []))


def pdc(s, x, y, back=False):
    """Точечная ПРО: маленькая турель со стволом."""
    s.pair(M, octagon(x, y, 2.6)) if x else s.parts.append((M, octagon(x, y, 2.6), False, []))
    s.rect(D, x - 0.5, y + (0 if back else -6), x + 0.5, y + (6 if back else 0), pair=x != 0, bevel=False)


def windows(s, x0, x1, y, n, pair=True):
    for i in range(n):
        s.dot(x0 + (x1 - x0) * i / max(1, n - 1), y, WIN, WARM, pair=pair)


def nav(s, x, y):
    s.dot(x, y, 1.6, RED)


def armor(s, rng, half, rows, t=L):
    """Корпус из бронеплит: half — правая половина силуэта; rows — y швов между поясами."""
    cuts = [[(0, y), (200, y)] for y in rows]
    s.axis(t, half, cuts=cuts)


# =============================================================================================
# R1. Копьё — фрегат с рельсотроном по всей длине
# =============================================================================================
def lance():
    rng = random.Random(11)
    s = Dark(256, 448)
    # радиаторы (под корпусом)
    for y in (226, 262):
        radiator(s, 34, y, 112, y + 26, 12)
    # баки
    tank(s, 40, 318, 15)
    # рельсы орудия
    for x in (5,):
        s.rect(L, x - 2.5, 4, x + 2.5, 250, pair=True)
    s.axis(D, [(0, 6), (2.5, 6), (2.5, 248), (0, 248)], bevel=False)
    s.line([(0, 12), (0, 120)], 0.9, RED, pair=False)
    # носовой бронеблок вокруг рельс
    s.axis(L, [(0, 44), (14, 52), (22, 90), (24, 130), (0, 134)], cuts=[[(0, 78), (20, 78)], [(0, 108), (24, 108)]])
    s.axis(M2, [(0, 56), (6, 58), (7, 128), (0, 130)])
    # командный модуль
    s.axis(L, [(0, 128), (30, 132), (40, 160), (40, 206), (30, 214), (0, 216)],
           cuts=[[(0, 150), (40, 150)], [(0, 184), (40, 184)], [(20, 132), (20, 214)]])
    windows(s, 8, 32, 143, 6)
    windows(s, 8, 32, 176, 6)
    greebles(s, rng, 4, 188, 36, 210, 10)
    # реакторная секция
    s.axis(M, [(0, 214), (26, 216), (30, 300), (22, 312), (0, 314)],
           cuts=[[(0, 240), (28, 240)], [(0, 270), (30, 270)], [(0, 296), (30, 296)]])
    greebles(s, rng, 4, 218, 26, 308, 18)
    for y in (232, 284):
        pdc(s, 34, y)
    # двигательная секция
    s.axis(L, [(0, 312), (40, 316), (48, 344), (46, 380), (0, 384)], cuts=[[(0, 340), (48, 340)], [(24, 316), (24, 384)]])
    greebles(s, rng, 4, 346, 44, 378, 12)
    for x in (0, 26):
        s.nozzle(x, 404, 18, 22)
    nav(s, 24, 48)
    nav(s, 112, 240)
    return s


# =============================================================================================
# R2. Эсминец — клиновидный бронекорпус, две башни, ПРО по кромкам
# =============================================================================================
def destroyer():
    rng = random.Random(22)
    s = Dark(256, 448)
    radiator(s, 52, 300, 96, 360, 8, horizontal=False)
    half = [(0, 20), (16, 60), (40, 150), (60, 250), (66, 330), (58, 380), (0, 386)]
    s.axis(M, half, cuts=[[(0, y), (80, y)] for y in (90, 150, 210, 270, 330)])
    # верхний пояс брони
    s.axis(L, [(0, 40), (12, 72), (30, 150), (44, 240), (46, 320), (38, 352), (0, 356)],
           cuts=[[(0, y), (60, y)] for y in (110, 180, 250, 320)] + [[(22, 120), (30, 350)]])
    # надстройка
    s.axis(M2, [(0, 196), (16, 200), (20, 262), (12, 276), (0, 278)], cuts=[[(0, 236), (20, 236)]])
    s.axis(L, [(0, 206), (10, 208), (12, 240), (0, 242)])
    windows(s, 3, 10, 214, 3)
    windows(s, 3, 15, 252, 4)
    s.rect(D, -0.5, 170, 0.5, 200, pair=False, bevel=False)            # мачта
    s.rect(D, -6, 182, 6, 183, pair=False, bevel=False)
    turret(s, 0, 132, 13)
    turret(s, 0, 300, 12, back=True)
    for (x, y) in ((24, 90), (40, 170), (52, 240), (56, 310)):
        pdc(s, x, y)
    greebles(s, rng, 4, 150, 40, 196, 14)
    greebles(s, rng, 4, 330, 50, 352, 10)
    for x in (14, 38):
        s.nozzle(x, 404, 16, 20)
    s.axis(M, [(0, 380), (54, 380), (56, 402), (0, 404)])
    nav(s, 64, 300)
    nav(s, 0, 24)
    return s


# =============================================================================================
# R3. Авианосец — ангарная секция с двумя створами, шея, ходовая секция
# =============================================================================================
def carrier():
    rng = random.Random(33)
    s = Dark(256, 448)
    for y in (276, 306):
        radiator(s, 46, y, 116, y + 22, 12)
    # ангарная секция
    s.axis(M, [(0, 30), (70, 34), (92, 60), (94, 190), (80, 212), (0, 214)],
           cuts=[[(0, 80), (94, 80)], [(0, 140), (94, 140)], [(46, 34), (46, 212)]])
    s.axis(L, [(0, 44), (62, 48), (78, 66), (80, 180), (70, 198), (0, 200)],
           cuts=[[(0, 120), (80, 120)], [(38, 48), (38, 198)]])
    # створы ангаров — тёмные проёмы с огнями по краю
    for x0 in (12, 50):
        s.rect(D, x0, 22, x0 + 22, 110, bevel=False)
        for k in range(3):
            s.dot(x0 + 2, 34 + k * 30, 0.8, RED)
            s.dot(x0 + 20, 34 + k * 30, 0.8, RED)
    windows(s, 6, 70, 160, 12)
    windows(s, 6, 70, 170, 12)
    greebles(s, rng, 4, 176, 76, 196, 16)
    for (x, y) in ((86, 120), (86, 180), (60, 204)):
        pdc(s, x, y)
    # шея
    s.axis(M2, [(0, 210), (18, 212), (20, 270), (0, 272)], cuts=[[(0, 240), (20, 240)]])
    greebles(s, rng, 2, 214, 18, 268, 8)
    # ходовая секция
    s.axis(L, [(0, 266), (40, 270), (46, 360), (36, 380), (0, 382)],
           cuts=[[(0, 300), (46, 300)], [(0, 340), (46, 340)], [(22, 270), (22, 380)]])
    greebles(s, rng, 4, 304, 42, 376, 16)
    turret(s, 0, 286, 9)
    for x in (12, 34):
        s.nozzle(x, 402, 14, 20)
    s.axis(M, [(0, 378), (46, 378), (48, 400), (0, 402)])
    nav(s, 94, 64)
    nav(s, 94, 186)
    return s


# =============================================================================================
# R4. Дредноут — длинный бронированный линкор, три башни главного калибра
# =============================================================================================
def dreadnought():
    rng = random.Random(44)
    s = Dark(192, 448)
    # бортовые спонсоны со вторичными башнями
    for y0 in (150, 250):
        s.pair(M, [(36, y0), (58, y0 + 8), (60, y0 + 54), (36, y0 + 62)], cuts=[[(36, y0 + 30), (60, y0 + 30)]])
        turret(s, 48, y0 + 30, 7, barrel=2.0)
    s.axis(M, [(0, 8), (14, 40), (30, 110), (40, 130), (42, 380), (32, 400), (0, 402)],
           cuts=[[(0, y), (44, y)] for y in (70, 130, 190, 250, 310, 370)])
    s.axis(L, [(0, 26), (10, 52), (22, 110), (28, 140), (28, 360), (20, 380), (0, 382)],
           cuts=[[(0, y), (30, y)] for y in (100, 160, 220, 280, 340)] + [[(14, 60), (16, 376)]])
    for y in (96, 160):
        turret(s, 0, y, 12)
    turret(s, 0, 330, 12, back=True)
    # мостик
    s.axis(M2, [(0, 214), (16, 218), (18, 272), (0, 276)], cuts=[[(0, 244), (18, 244)]])
    windows(s, 3, 14, 226, 4)
    windows(s, 3, 14, 262, 4)
    s.rect(D, -0.5, 196, 0.5, 216, pair=False, bevel=False)
    for (x, y) in ((22, 66), (40, 136), (42, 230), (42, 372)):
        pdc(s, x, y)
    greebles(s, rng, 4, 284, 26, 312, 10)
    greebles(s, rng, 4, 180, 26, 210, 8)
    for x in (0, 18, 32):
        s.nozzle(x, 422, 12, 18)
    s.axis(M, [(0, 400), (42, 400), (44, 420), (0, 422)])
    nav(s, 42, 140)
    nav(s, 0, 12)
    return s


# =============================================================================================
# R5. Ракетный крейсер — бронекорпус, поля пусковых шахт, бортовые ракетные блоки
# =============================================================================================
def missile_cruiser():
    rng = random.Random(55)
    s = Dark(256, 448)
    for y in (290, 318):
        radiator(s, 64, y, 104, y + 22, 7)
    # бортовые ракетные блоки
    s.pair(M, [(56, 90), (80, 96), (84, 260), (60, 270)], cuts=[[(56, 140), (84, 140)], [(56, 200), (84, 200)]])
    for row in range(10):
        for col in range(2):
            x, y = 62 + col * 9, 104 + row * 15
            s.rect(D, x, y, x + 6, y + 9, bevel=False)
    s.axis(L, [(0, 30), (24, 50), (46, 90), (54, 140), (54, 300), (44, 350), (0, 356)],
           cuts=[[(0, y), (56, y)] for y in (90, 150, 220, 300)] + [[(28, 60), (30, 350)]])
    # вертикальные шахты по центру
    for row in range(6):
        for col in range(2):
            x, y = 4 + col * 10, 160 + row * 9
            s.rect(D, x, y, x + 7, y + 6, bevel=False)
    s.axis(M2, [(0, 236), (20, 240), (22, 290), (0, 294)], cuts=[[(0, 266), (22, 266)]])
    windows(s, 3, 18, 248, 5)
    windows(s, 3, 18, 282, 5)
    turret(s, 0, 110, 11)
    for (x, y) in ((30, 62), (48, 300), (40, 336)):
        pdc(s, x, y)
    greebles(s, rng, 4, 300, 40, 346, 14)
    for x in (12, 36):
        s.nozzle(x, 380, 16, 20)
    s.axis(M, [(0, 354), (48, 354), (50, 378), (0, 380)])
    nav(s, 84, 100)
    nav(s, 84, 256)
    return s


# =============================================================================================
# R6. Тяжёлый крейсер на ферме — бронированная головная часть, ферма с баками, двигатели
# =============================================================================================
def truss_cruiser():
    rng = random.Random(66)
    s = Dark(256, 448)
    # ферма с баками
    truss(s, 0, 150, 300, 14, 8)
    for y in (180, 230):
        tank(s, 26, y, 13)
    for y in (180, 230):
        s.rect(M2, 14, y - 2, 18, y + 2)
    # радиаторы у ходовой секции
    radiator(s, 40, 300, 118, 324, 12)
    # головная бронечасть
    s.axis(M, [(0, 16), (26, 34), (44, 80), (46, 140), (34, 156), (0, 158)],
           cuts=[[(0, 60), (40, 60)], [(0, 100), (46, 100)], [(0, 130), (46, 130)]])
    s.axis(L, [(0, 30), (18, 44), (30, 80), (32, 128), (0, 132)], cuts=[[(0, 90), (32, 90)], [(16, 44), (18, 130)]])
    turret(s, 0, 70, 10)
    windows(s, 4, 26, 112, 5)
    windows(s, 4, 26, 120, 5)
    greebles(s, rng, 4, 134, 32, 152, 8)
    for (x, y) in ((40, 92), (40, 140)):
        pdc(s, x, y)
    # ходовая секция
    s.axis(L, [(0, 296), (30, 298), (38, 330), (36, 370), (0, 374)],
           cuts=[[(0, 320), (38, 320)], [(0, 350), (38, 350)]])
    greebles(s, rng, 4, 324, 34, 368, 12)
    for x in (0, 22):
        s.nozzle(x, 396, 16, 22)
    s.axis(M, [(0, 370), (34, 370), (36, 394), (0, 396)])
    nav(s, 46, 100)
    nav(s, 118, 312)
    return s


VARIANTS = [
    ("Копьё", "фрегат: рельсотрон по всей длине, радиаторы", lance),
    ("Эсминец", "клин брони, две башни, ПРО по кромкам", destroyer),
    ("Авианосец", "ангары со створами, шея, ходовая секция", carrier),
    ("Дредноут", "три башни главного калибра, спонсоны", dreadnought),
    ("Ракетный крейсер", "поля пусковых шахт, бортовые блоки", missile_cruiser),
    ("Крейсер на ферме", "бронеголова, ферма с баками, двигатели", truss_cruiser),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="abaddon_real.png")
    ap.add_argument("--single", help="папка: каждый вариант отдельным PNG")
    args = ap.parse_args()
    ac.VARIANTS = VARIANTS
    ac.PALETTE = "gunmetal"
    ac.HALO = ((1.5, 0.9), (4, 0.6), (10, 0.25))
    ac.TITLE = "ABADDON — ближе к реальности"
    ac.render_sheet(args.out, args.single)


if __name__ == "__main__":
    main()
