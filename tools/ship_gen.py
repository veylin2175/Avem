"""Генератор эскизов кораблей: много вариантов на выбор (только картинки).

Каждый вариант — из зерна: корпус по «профилю» (ряды с шириной, уступы и скосы), внутренний
корпус и хребет, крылья/наплывы/гондолы, оружие или грузовые модули или инструмент добычи,
двигатели; плюс плиты обшивки (швы, у каждой плиты свой тон), вентиляционные прорези и люки.
Стиль — как у исходных спрайтов: 2.5D, один цвет, различие тонами.

Запуск:  py tools\\ship_gen.py --out-dir эскизы  (листы battleship.png, transport.png, miner.png)
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import pygame  # noqa: E402

from ship_concepts import D, L, M, Ship  # noqa: E402


def lerp(a, b, t):
    return a + (b - a) * t


# --- общие детали --------------------------------------------------------------------------
def vents(s, x, y, n, w, gap=4, pair=True):
    """Ряд коротких тёмных прорезей (вентиляция)."""
    for i in range(n):
        s.rect(D, x, y + i * gap, x + w, y + i * gap + 1.6, pair=pair, bevel=False)


def hatch(s, x, y, a, pair=True):
    s.rect(M, x - a, y - a, x + a, y + a, pair=pair)
    s.rect(L, x - a * 0.5, y - a * 0.5, x + a * 0.5, y + a * 0.5, pair=pair, bevel=False)


def octagon(cx, cy, r):
    return [(cx + r * math.cos(math.pi / 8 + i * math.pi / 4), cy + r * math.sin(math.pi / 8 + i * math.pi / 4))
            for i in range(8)]


def turret(s, x, y, r, rng, dir_=-1):
    """Башня: восьмигранник + спаренные стволы (dir_ -1 — стволы вперёд/вверх)."""
    pair = x != 0
    bl = r * rng.uniform(1.6, 2.4)
    for dx in (-r * 0.35, r * 0.35):
        s.rect(D, x + dx - 0.9, y + dir_ * bl, x + dx + 0.9, y, pair=pair, bevel=False) if dir_ < 0 else \
            s.rect(D, x + dx - 0.9, y, x + dx + 0.9, y + bl, pair=pair, bevel=False)
    pts = octagon(x, y, r)
    if pair:
        s.pair(M, pts)
    else:
        s.parts.append((M, pts, True, []))
    inner = octagon(x, y, r * 0.5)
    if pair:
        s.pair(L, inner, bevel=False)
    else:
        s.parts.append((L, inner, False, []))


def stepped_profile(rng, rows, widths, chamfer=0.4, steps=0.35):
    """Правая половина корпуса по рядам: между рядами — скос или уступ."""
    pts = [(0, rows[0])]
    for i in range(1, len(rows)):
        y0, y1 = rows[i - 1], rows[i]
        w0, w1 = widths[i - 1], widths[i]
        if rng.random() < steps and abs(w1 - w0) > 4:
            pts.append((w0, y0 + (y1 - y0) * 0.15))          # уступ: сначала вниз, потом вбок
            pts.append((w1, y0 + (y1 - y0) * 0.28))
        else:
            pts.append((w1, y0 + (y1 - y0) * chamfer))         # скос
        pts.append((w1, y1))
    pts.append((0, rows[-1]))
    return pts


def scale_x(pts, k, dy=0.0):
    return [(x * k, y + dy) for x, y in pts]


def row_cuts(rows, widths, k=0.9, every=1):
    return [[(0, y), (w * k, y)] for i, (y, w) in enumerate(zip(rows, widths)) if 0 < i < len(rows) - 1 and i % every == 0]


# --- линкор --------------------------------------------------------------------------------
def battleship(seed, nose_cut=0.0, nose_w=None):
    """nose_cut — с какой высоты начинается корпус (короче нос), nose_w — ширина кончика носа."""
    rng = random.Random(seed)
    s = Ship(192, 384)
    s.plates = True
    n = rng.randint(7, 10)
    rows = sorted([0] + [rng.uniform(20, 340) for _ in range(n - 2)] + [352])
    wmax = rng.uniform(34, 52)
    widths = []
    for y in rows:
        t = y / 352
        base = wmax * min(1.0, (t / rng.uniform(0.45, 0.7)) ** rng.uniform(0.6, 1.1))
        widths.append(max(3.0, base * rng.uniform(0.85, 1.1)))
    widths[0] = rng.uniform(1, 4)
    widths[-1] = wmax * rng.uniform(0.6, 0.85)
    if nose_cut > 0:                                   # укоротить нос (без лишних случайностей)
        tip = nose_w if nose_w is not None else widths[0]
        for i, y in enumerate(rows):
            if y <= nose_cut:
                rows[i] = nose_cut
                widths[i] = tip if i == 0 else max(widths[i], tip)
        if len(rows) > 1 and rows[1] <= nose_cut + 1:
            rows[1] = nose_cut + 18
            widths[1] = max(widths[1], tip * 1.4)
    style = rng.choice(["swept", "forward", "double", "sponson", "delta"])
    # крылья (под корпусом)
    if style in ("swept", "double"):
        y0 = rng.uniform(170, 230)
        span = rng.uniform(80, 92)
        s.pair(M, [(wmax * 0.6, y0), (span * 0.8, y0 + 60), (span, y0 + 110), (span - 6, y0 + 126),
                   (span - 26, y0 + 112), (wmax * 0.7, y0 + 90)],
               cuts=[[(wmax * 0.8, y0 + 30), (span * 0.85, y0 + 100)], [(span - 20, y0 + 90), (span - 4, y0 + 118)]])
        s.pair(L, [(span * 0.72, y0 + 64), (span - 4, y0 + 104), (span - 8, y0 + 114), (span * 0.7, y0 + 80)])
        vents(s, span * 0.55, y0 + 70, 3, 8)
    if style in ("forward", "double"):
        y0 = rng.uniform(80, 140)
        span = rng.uniform(56, 74)
        s.pair(M, [(wmax * 0.6, y0 + 70), (span, y0 + 10), (span + 6, y0 + 20), (span - 4, y0 + 76),
                   (wmax * 0.8, y0 + 110)], cuts=[[(wmax * 0.8, y0 + 80), (span - 2, y0 + 30)]])
    if style == "sponson":
        for y0 in (rng.uniform(110, 160), rng.uniform(230, 280)):
            s.pair(M, [(wmax * 0.8, y0), (wmax + 26, y0 + 8), (wmax + 30, y0 + 46), (wmax + 20, y0 + 58),
                       (wmax * 0.8, y0 + 56)], cuts=[[(wmax + 6, y0 + 14), (wmax + 6, y0 + 50)]])
            turret(s, wmax + 14, y0 + 30, 7, rng)
    if style == "delta":
        y0 = rng.uniform(140, 190)
        s.pair(M, [(wmax * 0.5, y0), (94, 330), (90, 346), (wmax * 0.8, 340)],
               cuts=[[(wmax * 0.9, y0 + 60), (84, 334)], [(wmax, 300), (88, 336)]])
        s.pair(L, [(70, 300), (90, 334), (86, 344), (66, 326)])
    # двигательный блок
    eb = rng.uniform(26, 38)
    s.axis(M, [(0, 334), (eb, 334), (eb + 4, 354), (eb, 372), (0, 374)], cuts=[[(0, 350), (eb + 2, 350)]])
    # корпус
    hull = stepped_profile(rng, rows, widths, steps=rng.uniform(0.2, 0.6))
    s.axis(L if rng.random() < 0.6 else M, hull, cuts=row_cuts(rows, widths, every=rng.choice((1, 2))))
    # внутренний корпус (надстройка)
    k = rng.uniform(0.45, 0.62)
    inner = stepped_profile(rng, rows[1:-1], [w * k for w in widths[1:-1]], steps=0.5)
    s.axis(L, inner, cuts=[[(w * k * 0.5, rows[1] + 20), (w * k * 0.6, rows[-2] - 20)] for w in (wmax,)])
    # хребет и прорези
    ys, ye = rng.uniform(30, 80), rng.uniform(250, 320)
    ys = max(ys, nose_cut + 14)
    s.axis(M, [(0, ys), (3.5, ys + 8), (4, ye - 8), (0, ye)])
    s.axis(D, [(0, ys + 14), (1.6, ys + 16), (1.6, ys + 60), (0, ys + 62)], bevel=False)
    # рубка
    by = rng.uniform(170, 240)
    s.axis(M, [(0, by), (12, by + 6), (14, by + 34), (8, by + 42), (0, by + 44)])
    s.axis(D, [(0, by + 8), (8, by + 11), (8, by + 15), (0, by + 16)], bevel=False)
    # орудия на палубе
    for i in range(rng.randint(1, 3)):
        ty = rng.uniform(70, by - 30) if i < 2 else rng.uniform(by + 60, 320)
        turret(s, 0, ty, rng.uniform(7, 10), rng, -1 if ty < by else 1)
    # мелочи
    for _ in range(rng.randint(2, 4)):
        y = rng.uniform(100, 320)
        i = min(range(len(rows)), key=lambda j: abs(rows[j] - y))
        x = widths[i] * rng.uniform(0.55, 0.75)
        if rng.random() < 0.5:
            vents(s, x - 4, y, rng.randint(2, 4), 6)
        else:
            hatch(s, x, y, 3)
    nn = rng.choice((2, 3, 4))
    xs = {2: (eb * 0.45,), 3: (0, eb * 0.62), 4: (eb * 0.3, eb * 0.75)}[nn]
    for x in xs:
        s.nozzle(x, 382, rng.uniform(7, 10), 12)
    return s


# --- транспорт -----------------------------------------------------------------------------
def transport(seed):
    rng = random.Random(seed)
    s = Ship(128, 256)
    s.plates = True
    cabw = rng.uniform(18, 28)
    cab = rng.choice(["wedge", "blunt", "hex"])
    cl = rng.uniform(46, 64)
    if cab == "wedge":
        nose = [(0, 0), (cabw * 0.5, 12), (cabw, cl * 0.6), (cabw, cl), (0, cl + 2)]
    elif cab == "blunt":
        nose = [(0, 6), (cabw * 0.7, 6), (cabw, 18), (cabw, cl), (0, cl + 2)]
    else:
        nose = [(0, 2), (cabw * 0.6, 8), (cabw, 26), (cabw * 0.8, cl), (0, cl + 2)]
    s.axis(L, nose, cuts=[[(0, cl * 0.7), (cabw * 0.95, cl * 0.7)]])
    s.axis(D, [(0, 12), (cabw * 0.45, 15), (cabw * 0.55, cl * 0.45), (0, cl * 0.5)], bevel=False)
    sw = rng.uniform(5, 10)
    s.axis(M, [(0, cl), (sw, cl), (sw, 236), (0, 236)])
    rows = rng.randint(2, 5)
    cols = rng.choice((1, 2))
    if rng.random() < 0.35:
        rows = rng.randint(1, 2)                      # длинные модули/баки
    y0, y1 = cl + 6, 222
    rh = (y1 - y0) / rows
    shape = rng.choice(["rect", "chamfer", "hex", "tank", "tank"])
    rail = rng.random() < 0.6
    mw = rng.uniform(30, 42) if cols == 1 else rng.uniform(18, 22)
    for r in range(rows):
        ya, yb = y0 + r * rh + 2, y0 + (r + 1) * rh - 2
        for c in range(cols):
            xa = sw + 1 + c * (mw + 2)
            xb = xa + mw
            if shape == "rect":
                pts = [(xa, ya), (xb, ya), (xb, yb), (xa, yb)]
            elif shape == "chamfer":
                k = 4
                pts = [(xa, ya + k), (xa + k, ya), (xb - k, ya), (xb, ya + k), (xb, yb - k), (xb - k, yb), (xa + k, yb), (xa, yb - k)]
            elif shape == "hex":
                pts = [(xa, ya + rh * 0.2), ((xa + xb) / 2, ya), (xb, ya + rh * 0.2), (xb, yb - rh * 0.2), ((xa + xb) / 2, yb), (xa, yb - rh * 0.2)]
            else:                                         # продольный бак со скруглёнными гранёными концами
                k = (xb - xa) * 0.35
                pts = [(xa, ya + k), (xa + k * 0.4, ya + k * 0.3), (xa + k, ya), (xb - k, ya), (xb - k * 0.4, ya + k * 0.3), (xb, ya + k),
                       (xb, yb - k), (xb - k * 0.4, yb - k * 0.3), (xb - k, yb), (xa + k, yb), (xa + k * 0.4, yb - k * 0.3), (xa, yb - k)]
            if shape == "tank":
                ribs = [[((xa + xb) / 2, ya + 4), ((xa + xb) / 2, yb - 4)]] + [[(xa + 2, ya + (yb - ya) * f), (xb - 2, ya + (yb - ya) * f)] for f in (0.2, 0.8)]
            else:
                ribs = [[(xa + 3, ya + (yb - ya) * f), (xb - 3, ya + (yb - ya) * f)] for f in (0.3, 0.5, 0.7)]
            s.pair(L if (r + c) % 2 == 0 or rng.random() < 0.5 else M, pts, cuts=ribs)
    if rail:
        rx = sw + 2 + cols * (mw + 2)
        s.pair(M, [(rx, y0 - 6), (rx + 5, y0 - 2), (rx + 5, y1 + 4), (rx, y1 + 8)],
               cuts=[[(rx + 1, y0 + i * 12), (rx + 4, y0 + i * 12 + 8)] for i in range(int((y1 - y0) / 12))])
    eb = rng.uniform(18, 30)
    s.axis(M, [(0, 228), (eb, 228), (eb + 4, 246), (0, 250)])
    if rng.random() < 0.6:
        px = sw + cols * (mw + 2) * rng.uniform(0.7, 1.0)
        s.pair(L, [(px, 196), (px + 10, 204), (px + 11, 244), (px + 2, 250)], cuts=[[(px + 2, 220), (px + 9, 220)]])
        s.nozzle(px + 6, 254, 6, 8)
    s.nozzle(eb * 0.45, 256, rng.uniform(7, 10), 9)
    return s


# --- добывающий ----------------------------------------------------------------------------
def miner(seed):
    rng = random.Random(seed)
    s = Ship(160, 256)
    s.plates = True
    tool = rng.choice(["arms", "scoop", "drill", "ring"])
    bw = rng.uniform(26, 36)
    by0 = rng.uniform(70, 100)
    if tool == "arms":
        ax = rng.uniform(34, 50)
        s.pair(M, [(bw * 0.6, by0 + 30), (ax, by0 - 20), (ax + 2, 18), (ax + 10, 6), (ax + 14, 24), (ax + 12, by0 - 10),
                   (bw + 6, by0 + 50)], cuts=[[(ax + 6, 30), (ax + 6, by0 - 14)], [(bw, by0 + 30), (ax + 4, by0 - 10)]])
        s.pair(L, [(ax + 10, 6), (ax + 16, 10), (ax + 15, 26), (ax + 12, 24)])
        s.pair(D, [(ax - 6, 30), (ax - 2, 26), (ax - 1, by0 - 24), (ax - 6, by0 - 20)], bevel=False)
    elif tool == "scoop":
        sw_ = rng.uniform(54, 66)
        s.axis(M, [(0, 8), (sw_ * 0.8, 10), (sw_, 22), (sw_ - 4, 46), (sw_ * 0.6, 56), (bw * 0.6, by0 + 8), (0, by0 + 8)],
               cuts=[[(x, 14), (x * 0.9, 50)] for x in (10, 22, 34, 46)])
        s.axis(D, [(0, 2), (sw_ * 0.75, 4), (sw_ * 0.8, 9), (0, 9)], bevel=False)
    elif tool == "drill":
        s.axis(M, [(0, 0), (6, 20), (14, 60), (18, by0 + 10), (0, by0 + 10)],
               cuts=[[(0, y), (lerp(6, 16, y / by0), y + 6)] for y in range(24, int(by0), 10)])
        for side in (1,):
            s.pair(M, [(bw * 0.7, by0 - 10), (bw + 14, by0 - 40), (bw + 20, by0 - 34), (bw + 8, by0 + 20)],
                   cuts=[[(bw + 4, by0 - 20), (bw + 14, by0 - 34)]])
    else:
        r0 = rng.uniform(46, 58)
        cy = by0 + 6
        th = rng.uniform(9, 13)
        a_end = rng.uniform(10, 30)
        outer = [(r0 * math.cos(math.radians(a)), cy + r0 * math.sin(math.radians(a))) for a in range(-90, int(a_end) + 1, 6)]
        inner = [((r0 - th) * math.cos(math.radians(a)), cy + (r0 - th) * math.sin(math.radians(a)))
                 for a in range(int(a_end), -91, -6)]
        cuts = [[((r0 - th + 2) * math.cos(math.radians(a)), cy + (r0 - th + 2) * math.sin(math.radians(a))),
                 ((r0 - 2) * math.cos(math.radians(a)), cy + (r0 - 2) * math.sin(math.radians(a)))] for a in range(-75, int(a_end), 18)]
        s.axis(L, outer + inner, cuts=cuts)
        ca, sa = math.cos(math.radians(a_end)), math.sin(math.radians(a_end))
        s.pair(M, [(r0 * ca + 2, cy + r0 * sa - 4), (r0 * ca + 6, cy + r0 * sa + 8), ((r0 - th) * ca - 2, cy + (r0 - th) * sa + 10),
                   ((r0 - th) * ca - 4, cy + (r0 - th) * sa)])
        s.pair(M, [(bw * 0.6, by0 + 14), (r0 * 0.55, cy + 6), (r0 * 0.62, cy + 14), (bw + 4, by0 + 30)])
    # корпус
    body = rng.choice(["box", "tear", "wide"])
    if body == "box":
        rows = [by0, by0 + 20, by0 + 70, by0 + 110, 228]
        widths = [bw * 0.5, bw, bw * rng.uniform(1.0, 1.15), bw * rng.uniform(0.8, 1.0), bw * 0.6]
    elif body == "tear":
        rows = [by0 - 6, by0 + 14, by0 + 50, by0 + 96, by0 + 130, 228]
        widths = [bw * 0.3, bw * 0.75, bw * 1.15, bw * 1.2, bw * 0.85, bw * 0.45]
    else:
        rows = [by0, by0 + 10, by0 + 40, by0 + 60, by0 + 120, 228]
        widths = [bw * 0.8, bw * 1.35, bw * 1.4, bw * 0.9, bw * 0.85, bw * 0.55]
    hull = stepped_profile(rng, rows, widths, steps=0.5)
    s.axis(L, hull, cuts=row_cuts(rows, widths))
    inner = stepped_profile(rng, rows[1:-1], [w * 0.55 for w in widths[1:-1]], steps=0.3)
    s.axis(M, inner)
    # бак/реактор
    ty = by0 + rng.uniform(40, 70)
    tr = rng.uniform(10, 15)
    shape = rng.choice(["hex", "diamond", "oct"])
    if shape == "hex":
        pts = [(0, ty - tr), (tr * 0.87, ty - tr * 0.5), (tr * 0.87, ty + tr * 0.5), (0, ty + tr)]
    elif shape == "diamond":
        pts = [(0, ty - tr * 1.3), (tr, ty), (0, ty + tr * 1.3)]
    else:
        pts = [(0, ty - tr), (tr * 0.42, ty - tr), (tr, ty - tr * 0.42), (tr, ty + tr * 0.42), (tr * 0.42, ty + tr), (0, ty + tr)]
    s.axis(D, pts, bevel=False)
    s.axis(L, [(x * 0.5, ty + (y - ty) * 0.5) for x, y in pts])
    # боковые баки / кили
    if rng.random() < 0.7:
        py = by0 + rng.uniform(60, 90)
        s.pair(M, [(bw + 2, py), (bw + 18, py + 10), (bw + 20, py + 56), (bw + 8, py + 66), (bw, py + 60)],
               cuts=[[(bw + 6, py + 20), (bw + 16, py + 22)], [(bw + 6, py + 40), (bw + 17, py + 42)]])
    vents(s, bw * 0.35, by0 + 100, 3, 7)
    ex = rng.uniform(14, 26)
    s.pair(M, [(ex - 8, 220), (ex + 8, 220), (ex + 9, 242), (ex - 8, 244)])
    s.nozzle(ex, 250, rng.uniform(8, 11), 9)
    return s


# --- линкор «шаттл»: по мотивам Space Shuttle (вид сверху) -----------------------------------
def shuttle():
    s = Ship(192, 384)
    s.plates = True
    # крылья: двойная дельта — пологий наплыв, потом основное крыло
    wing = [(24, 140), (36, 196), (50, 226), (82, 296), (86, 303), (89, 311), (90.5, 320), (90, 327),
            (88, 332), (24, 334)]
    s.pair(L, wing, cuts=[[(30, 320), (88, 320)], [(58, 320), (58, 332)], [(40, 240), (76, 304)]])
    s.pair(M, [(24, 140), (36, 196), (50, 226), (82, 296), (86, 303), (89, 311), (86.5, 312), (83, 305),
               (46, 232), (31, 198), (22, 150)])                                          # передняя кромка
    s.pair(M, [(30, 322), (89.5, 322), (89, 328), (87, 331), (30, 332)])                   # элевоны
    # фюзеляж
    n0 = 52                                                                              # где начинается нос
    body = [(0, n0), (7, n0 + 2), (13, n0 + 7), (18, n0 + 15), (22, n0 + 27), (25, n0 + 44), (26, n0 + 66),
            (26, 336), (20, 346), (0, 348)]
    s.axis(L, body, cuts=[[(0, n0 + 50), (25, n0 + 50)], [(0, 300), (26, 300)]])
    s.axis(M, [(0, n0), (7, n0 + 2), (11, n0 + 6), (0, n0 + 8)])                         # кончик носа
    # гондолы манёвровых двигателей у хвоста (выступают за фюзеляж)
    s.pair(L, [(14, 290), (26, 296), (32, 314), (32, 344), (26, 352), (16, 350)], cuts=[[(18, 306), (30, 318)]])
    # кабина: окна
    s.axis(D, [(0, n0 + 22), (8, n0 + 23), (12, n0 + 28), (10, n0 + 32), (0, n0 + 32)], bevel=False)
    s.pair(D, [(13, n0 + 30), (17, n0 + 32), (17, n0 + 36), (13, n0 + 35)], bevel=False)
    # створки грузового отсека
    b0 = n0 + 58
    s.axis(L, [(0, b0), (18, b0), (19, 290), (0, 290)],
           cuts=[[(0, y), (18, y)] for y in range(b0 + 24, 290, 24)] + [[(0, b0 + 2), (0, 288)], [(17, b0 + 2), (17, 288)]])
    s.pair(D, [(19.5, b0), (20.5, b0), (20.5, 290), (19.5, 290)], bevel=False)           # петли створок
    # киль (сверху — узкая полоса) и щиток
    s.axis(M, [(0, 292), (3, 296), (3.5, 352), (0, 354)])
    s.axis(D, [(0, 320), (1.2, 321), (1.2, 350), (0, 351)], bevel=False)
    s.axis(M, [(0, 346), (20, 346), (18, 358), (0, 358)])
    # двигатели — прорези в корме (как у транспорта): три маршевых + два манёвровых
    for x, w, y in ((0, 9, 357), (11, 8, 357), (24, 6, 350)):
        s.rect(D, x - w / 2, y - 7, x + w / 2, y, pair=x != 0, bevel=False)
        s.engines.append((x, y, w / 2))
        if x:
            s.engines.append((-x, y, w / 2))
    return s


# --- транспорт 2: один монолитный грузовой корпус посередине ----------------------------------
def transport2(seed, cab_on=True, narrow=1.0, short_engines=False):
    """cab_on=False — без кабины-«головки» сверху (только грузовой корпус); narrow — множитель ширины."""
    rng = random.Random(seed)
    s = Ship(128, 256)
    s.plates = True
    cabw = rng.uniform(16, 24)
    cl = rng.uniform(44, 58)
    cab = rng.choice(["wedge", "hex", "blunt"])
    if cab == "wedge":
        nose = [(0, 0), (cabw * 0.45, 10), (cabw, cl * 0.6), (cabw, cl), (0, cl + 2)]
    elif cab == "hex":
        nose = [(0, 2), (cabw * 0.6, 8), (cabw, 24), (cabw * 0.85, cl), (0, cl + 2)]
    else:
        nose = [(0, 6), (cabw * 0.7, 6), (cabw, 18), (cabw, cl), (0, cl + 2)]
    # грузовой корпус
    gw = rng.uniform(34, 46) * narrow
    g0, g1 = cl - 4, rng.uniform(206, 222)
    form = rng.choice(["chamfer", "hex", "taper", "waist"])
    if form == "chamfer":
        k = rng.uniform(8, 14)
        body = [(0, g0), (gw - k, g0), (gw, g0 + k), (gw, g1 - k), (gw - k, g1), (0, g1)]
    elif form == "hex":
        body = [(0, g0 - 8), (gw * 0.7, g0), (gw, g0 + 28), (gw, g1 - 28), (gw * 0.7, g1), (0, g1 + 6)]
    elif form == "taper":
        body = [(0, g0), (gw * 0.7, g0), (gw, g0 + 30), (gw * 0.92, g1 - 10), (gw * 0.75, g1), (0, g1)]
    else:
        body = [(0, g0), (gw * 0.85, g0), (gw, g0 + 16), (gw, g0 + 60), (gw * 0.85, (g0 + g1) / 2), (gw, g1 - 60),
                (gw, g1 - 16), (gw * 0.85, g1), (0, g1)]
    # броне-«обшивка» по бокам (средний тон), корпус сверху — светлый
    s.axis(M, [(x * 1.0 + (3 if x > 0 else 0), y) for x, y in body])
    long_cuts = [[(gw * f, g0 + 14), (gw * f, g1 - 14)] for f in rng.sample((0.35, 0.55, 0.75), rng.randint(1, 2))]
    cross = [[(0, y), (gw * 0.95, y)] for y in (g0 + (g1 - g0) * rng.uniform(0.2, 0.3), g0 + (g1 - g0) * rng.uniform(0.7, 0.8))]
    s.axis(L, [(x * 0.88, y + (2 if y < (g0 + g1) / 2 else -2)) for x, y in body], cuts=long_cuts + cross)
    # хребет-гребень сверху
    rw = rng.uniform(5, 8)
    s.axis(M, [(0, g0 + 10), (rw, g0 + 16), (rw, g1 - 16), (0, g1 - 10)])
    s.axis(D, [(0, g0 + 22), (1.4, g0 + 23), (1.4, g1 - 40), (0, g1 - 39)], bevel=False)
    # угловые бронеплиты и люки
    for y in (g0 + 8, g1 - 30):
        s.pair(M, [(gw * 0.62, y), (gw * 0.86, y), (gw * 0.86, y + 22), (gw * 0.62, y + 22)])
    for _ in range(rng.randint(1, 3)):
        hatch(s, gw * rng.uniform(0.3, 0.6), rng.uniform(g0 + 40, g1 - 40), 3)
    vents(s, gw * 0.62, (g0 + g1) / 2 - 8, rng.randint(3, 5), gw * 0.22)
    # кабина поверх
    if cab_on:
        s.axis(L, nose, cuts=[[(0, cl * 0.7), (cabw * 0.95, cl * 0.7)]])
        s.axis(D, [(0, 12), (cabw * 0.45, 15), (cabw * 0.55, cl * 0.45), (0, cl * 0.5)], bevel=False)
    else:
        # без кабины — на её месте полукруглая «ямка» в переднем крае корпуса
        top = min(y for _, y in body)
        rx = gw * 0.6                                  # широкая и неглубокая (полуэллипс)
        ry = rx * 0.32
        arc = [(rx * math.cos(math.radians(a)), top + ry * math.sin(math.radians(a))) for a in range(0, 91, 10)]
        s.axis(M, [(0, top - 1), (rx + 3, top - 1)] + [(x * (rx + 3) / rx, top + (y - top) * (ry + 2.5) / ry) for x, y in arc])
        s.axis(D, [(0, top - 1), (rx, top - 1)] + arc, bevel=False)
    # корма: двигатели утоплены в блок (или — прямо в корме корпуса)
    eb = rng.uniform(22, 32)
    nn = rng.choice((1, 2))
    if short_engines:
        ey = max(y for _, y in body) - 1
        for x in ((eb * 0.45,) if nn == 1 else (eb * 0.28, eb * 0.7)):
            s.rect(D, x - 4, ey - 7, x + 4, ey, pair=True, bevel=False)
            s.engines.append((x, ey, 4))
            s.engines.append((-x, ey, 4))
        return s
    s.axis(M, [(0, g1 - 4), (eb, g1 - 4), (eb + 4, 236), (eb, 250), (0, 252)], cuts=[[(0, 240), (eb + 2, 240)]])
    for x in ((eb * 0.45,) if nn == 1 else (eb * 0.28, eb * 0.7)):
        s.rect(D, x - 4, 243, x + 4, 251, pair=True, bevel=False)
        s.engines.append((x, 251, 4))
        s.engines.append((-x, 251, 4))
    return s


# --- добывающий 2: кольцо-захват спереди, двигатели утоплены в корпус --------------------------
def miner2(seed, fit_ring=False, side_tanks=True, ring_r=None):
    """fit_ring — кольцо по ширине корпуса и тоньше; side_tanks=False — без отдельных боковых баков."""
    rng = random.Random(seed)
    s = Ship(160, 256)
    s.plates = True
    bw = rng.uniform(26, 34)
    by0 = rng.uniform(82, 100)
    # кольцо
    r0 = rng.uniform(46, 60)
    cy = by0 + rng.uniform(0, 10)
    th = rng.uniform(9, 14)
    gap = -90.0                                       # кольцо замкнуто сверху (как Д7), концы — по бокам
    a_end = rng.uniform(5, 35)
    seg = rng.random() < 0.5
    ring_from = len(s.parts)
    if fit_ring:
        # корпус выбирается ниже, но ширина известна заранее: по самому широкому месту
        r0 = ring_r if ring_r is not None else bw * 1.2 + 1
        th = 7.0
        a_end = 4.0
    def ring_pts(a0, a1, ro, ri):
        A = [a0 + (a1 - a0) * i / 12 for i in range(13)]
        return ([(ro * math.cos(math.radians(a)), cy + ro * math.sin(math.radians(a))) for a in A] +
                [(ri * math.cos(math.radians(a)), cy + ri * math.sin(math.radians(a))) for a in reversed(A)])
    if seg:
        n = rng.randint(3, 5)
        step = (a_end - gap) / n
        for i in range(n):
            s.pair(L if i % 2 == 0 else M, ring_pts(gap + i * step + 1.2, gap + (i + 1) * step - 1.2, r0, r0 - th))
    else:
        cuts = [[((r0 - th + 2) * math.cos(math.radians(a)), cy + (r0 - th + 2) * math.sin(math.radians(a))),
                 ((r0 - 2) * math.cos(math.radians(a)), cy + (r0 - 2) * math.sin(math.radians(a)))]
                for a in range(int(gap) + 14, int(a_end), 16)]
        s.pair(L, ring_pts(gap, a_end, r0, r0 - th), cuts=cuts)
    # внутренняя тонкая дуга (средний тон)
    s.pair(M, ring_pts(gap, a_end - 2, r0 - th - 2, r0 - th - 6), bevel=False)
    # излучатель сверху кольца (по оси)
    if rng.random() < 0.6 and not fit_ring:
        ey = cy - r0 - 2
        s.axis(M, [(0, ey - 4), (7, ey), (7, ey + th + 4), (0, ey + th + 8)])
        s.axis(D, [(0, ey + 2), (3, ey + 4), (3, ey + th), (0, ey + th + 2)], bevel=False)
    # наконечники на концах кольца
    ce0, se0 = math.cos(math.radians(a_end)), math.sin(math.radians(a_end))
    tip = (r0 - th / 2) * ce0, cy + (r0 - th / 2) * se0
    tw = th / 2 + (0 if fit_ring else 4.5)            # при fit_ring — не шире кольца
    s.pair(M, [(tip[0] - tw, tip[1] - 3), (tip[0] + tw, tip[1] - 3), (tip[0] + tw - 1, tip[1] + 7), (tip[0] - tw + 1, tip[1] + 7)])
    s.pair(D, [(tip[0] - 3, tip[1] + 1), (tip[0] + 3, tip[1] + 1), (tip[0] + 3, tip[1] + 4), (tip[0] - 3, tip[1] + 4)], bevel=False)
    # опоры кольца
    ce, se = math.cos(math.radians(a_end)), math.sin(math.radians(a_end))
    s.pair(M, [(bw * 0.7, by0 + 24), ((r0 - th) * ce - 4, cy + (r0 - th) * se - 6), ((r0 - th) * ce + 2, cy + (r0 - th) * se + 6),
               (bw + 2, by0 + 44)], cuts=[[(bw, by0 + 32), ((r0 - th) * ce - 2, cy + (r0 - th) * se)]])
    if fit_ring:                                      # кольцо — под корпусом
        ring_parts = s.parts[ring_from:]
        del s.parts[ring_from:]
    # корпус
    body = rng.choice(["tear", "oct", "wide"])
    end = 238
    if body == "tear":
        rows = [by0 - 8, by0 + 12, by0 + 50, by0 + 100, end - 20, end]
        widths = [bw * 0.35, bw * 0.8, bw * 1.15, bw * 1.15, bw * 0.95, bw * 0.75]
    elif body == "oct":
        rows = [by0, by0 + 18, by0 + 110, end - 14, end]
        widths = [bw * 0.55, bw * 1.05, bw * 1.05, bw * 0.85, bw * 0.75]
    else:
        rows = [by0, by0 + 14, by0 + 46, by0 + 70, end - 16, end]
        widths = [bw * 0.7, bw * 1.25, bw * 1.3, bw * 0.95, bw * 0.95, bw * 0.8]
    if fit_ring:
        W = bw * 1.1
        widths = [W * 0.86] + [W] * (len(widths) - 2) + [W * 0.9]
    hull = stepped_profile(rng, rows, widths, steps=0.4)
    s.body_half = max(widths)
    s.axis(M, hull, cuts=row_cuts(rows, widths))
    inner = stepped_profile(rng, rows[1:-1], [w * 0.72 for w in widths[1:-1]], steps=0.3)
    s.axis(L, inner, cuts=[[(widths[2] * 0.35, rows[1] + 10), (widths[2] * 0.35, rows[-2] - 8)]])
    # реактор
    ty = by0 + rng.uniform(46, 70)
    tr = rng.uniform(10, 13)
    pts = [(0, ty - tr), (tr * 0.42, ty - tr), (tr, ty - tr * 0.42), (tr, ty + tr * 0.42), (tr * 0.42, ty + tr), (0, ty + tr)]
    s.axis(D, pts, bevel=False)
    s.axis(M, [(x * 0.62, ty + (y - ty) * 0.62) for x, y in pts], bevel=False)
    s.axis(L, [(x * 0.32, ty + (y - ty) * 0.32) for x, y in pts], bevel=False)
    if fit_ring:
        s.parts[ring_from:ring_from] = ring_parts
    # боковые баки вровень с корпусом
    if rng.random() < 0.7 and side_tanks:
        py = by0 + rng.uniform(70, 96)
        bwx = max(widths) * 0.92
        s.pair(L, [(bwx, py), (bwx + 12, py + 8), (bwx + 13, py + 52), (bwx + 4, py + 62), (bwx, py + 60)],
               cuts=[[(bwx + 3, py + 22), (bwx + 11, py + 24)], [(bwx + 3, py + 42), (bwx + 12, py + 44)]])
    vents(s, bw * 0.4, end - 46, 3, bw * 0.3)
    # двигатели — прорези в корме, ничего не торчит
    nx = rng.uniform(8, 14)
    for x in (nx,):
        s.rect(D, x - 4.5, end - 9, x + 4.5, end - 1, pair=True, bevel=False)
        s.engines.append((x, end - 1, 4.5))
        s.engines.append((-x, end - 1, 4.5))
    return s


MAKERS = {"battleship": battleship, "transport": transport, "miner": miner}
SHEETS = {
    # Л4 из прошлого листа (зерно 351) с разной длиной носа
    "battleship_l4": ("Линкор Л4 — длина носа", "Л4",
                      [lambda c=c, w=w: battleship(351, c, w) for c, w in ((0, None), (28, 3), (48, 5), (66, 8))]),
    "transport_mono": ("Транспорт — монолитный грузовой корпус", "Т",
                       [lambda i=i: transport2(500 + i * 13) for i in range(8)]),
    "miner_ring": ("Добывающий — кольцо-захват, сопла утоплены", "Д",
                   [lambda i=i: miner2(700 + i * 11) for i in range(8)]),
    # выбранные: Л6 (зерно 385) с укороченным носом, Т6 без кабины, Д6
    "chosen": ("Выбранные: Л6 (нос короче), Т6 без кабины, Д6", ["Л6 · нос −", "Л6 · нос −−", "Л6 · нос −−−",
                                                                 "Т6", "Д6"],
               [lambda: battleship(385, 30, 4), lambda: battleship(385, 50, 6), lambda: battleship(385, 68, 9),
                lambda: transport2(565, cab_on=False), lambda: miner2(755)]),
    "final": ("Линкор «шаттл», транспорт, добывающий", ["Линкор", "Транспорт", "Добывающий"],
              [lambda: shuttle(), lambda: final_transport(), lambda: final_miner()]),
}


def final_transport():
    return transport2(565, cab_on=False, narrow=0.8, short_engines=True)


def final_miner():
    probe = miner2(755, fit_ring=True, side_tanks=False)          # узнать ширину корпуса
    return miner2(755, fit_ring=True, side_tanks=False, ring_r=probe.body_half)


TITLES = {"battleship": "Линкор", "transport": "Транспорт", "miner": "Добывающий"}
FINAL = {"battleship": shuttle, "transport": final_transport, "miner": final_miner}


def export(out_dir: str) -> None:
    """Сохранить итоговые корабли как спрайты игры (PNG, обрезаны по силуэту) и напечатать сопла
    для game/ships_gl.ENGINES."""
    import numpy as np
    from PIL import Image
    for kind, make in FINAL.items():
        s = make()
        rgba = s.render()
        ys, xs = np.nonzero(rgba[..., 3] > 0)
        y0, y1 = max(0, ys.min() - 2), min(rgba.shape[0], ys.max() + 3)
        x0, x1 = max(0, xs.min() - 2), min(rgba.shape[1], xs.max() + 3)
        cut = Image.fromarray(rgba[y0:y1, x0:x1])
        w, h = x1 - x0, y1 - y0
        H = {"battleship": 384, "transport": 256, "miner": 256}[kind]   # длина — как у прежних спрайтов
        W = round(w * H / h)
        cut.resize((W, H), Image.LANCZOS).save(os.path.join(out_dir, f"{kind}2.png"))
        eng = tuple((round(float((s.w / 2 + x - x0) / w), 4), round(float((y - y0) / h), 4), round(float(r / w), 4))
                    for x, y, r in s.engines)
        print(f'    "{kind}2.png": {eng},   # {W}x{H}')


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--palette", default="ice")
    ap.add_argument("--count", type=int, default=8)
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--sheets", help="листы через запятую: " + ", ".join(SHEETS))
    ap.add_argument("--export", help="сохранить итоговые спрайты в эту папку и выйти")
    args = ap.parse_args()
    if args.export:
        pygame.init()
        export(args.export)
        return
    from PIL import Image, ImageDraw, ImageFont
    from types import SimpleNamespace
    from game.gpu import GPUDisplay
    from game.render import Starfield
    from game.ships_gl import ShipRenderer
    os.makedirs(args.out_dir, exist_ok=True)
    pygame.display.init()
    display = GPUDisplay()
    size = display.open((1600, 1000), False)
    w, h = size
    try:
        font = ImageFont.truetype(os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf"), 24)
        sm = ImageFont.truetype(os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf"), 20)
    except OSError:
        font = sm = ImageFont.load_default()
    jobs = []
    if args.sheets:
        for name in args.sheets.split(","):
            title, letter, makers = SHEETS[name]
            jobs.append((name, title, letter, [m() for m in makers]))
    else:
        for kind, make in MAKERS.items():
            letter = {"battleship": "Л", "transport": "Т", "miner": "Д"}[kind]
            jobs.append((kind, f"{TITLES[kind]} — варианты", letter, [make(args.seed + i * 17) for i in range(args.count)]))
    for kind, title, letter, ships in jobs:
        sprites = {f"v{i}": (s.render(), s.engines_norm()) for i, s in enumerate(ships)}
        sr = ShipRenderer(display.ctx, "", sprites, palette=args.palette)
        display.clear()
        display.draw_starfield(Starfield(), SimpleNamespace(center_x=0.0, center_y=0.0, zoom=1.0))
        cols = 4
        rows = math.ceil(len(ships) / cols)
        cw, ch = w / cols, (h - 60) / rows
        star = (-w * 0.3, -h * 0.5)
        for i, s in enumerate(ships):
            x = cw * (i % cols + 0.5)
            y = 60 + ch * (i // cols + 0.5)
            length = ch * 0.86 * (s.h / 384) ** 0.5
            la = math.atan2(star[1] - y, star[0] - x)
            sr.draw(f"v{i}", [(x, y, length, 0.0, la, 0.0, 0.0, 0.3)], size, 2.0)
        img = Image.frombytes("RGB", size, display.read_pixels()).transpose(Image.FLIP_TOP_BOTTOM)
        d = ImageDraw.Draw(img)
        d.text((30, 18), title, fill=(215, 225, 240), font=font)
        for i in range(len(ships)):
            x = cw * (i % cols) + 20
            y = 60 + ch * (i // cols) + 10
            if isinstance(letter, list):
                label = letter[i]
            else:
                label = f"{letter}{'АБВГ'[i]}" if kind == "battleship_l4" else f"{letter}{i + 1}"
            d.text((x, y), label, fill=(159, 229, 255), font=sm)
        path = os.path.join(args.out_dir, f"{kind}.png")
        img.save(path)
        print("лист:", path)


if __name__ == "__main__":
    main()
