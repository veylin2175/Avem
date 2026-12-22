"""Abaddon — корпуса в духе референса (купол корпуса, плиты-крылья, швы панелей) в раскраске
второго листа: пепел/обсидиан, тёмные швы-канавки, красные светящиеся прорези, огни и сопла.

Запуск:  py tools\\abaddon_abyss.py --out-dir папка
(лист abaddon_abyss.png и прозрачные спрайты abaddon_A*.png носом вверх)
"""
from __future__ import annotations

import argparse
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from abaddon_textured import H, W, Part, ellipse, finish, mirror, render, sym  # noqa: E402


def rrect(cx, cy, w, h, r, n=8):
    pts = []
    for (qx, qy, a0) in ((cx + w / 2 - r, cy - h / 2 + r, -90), (cx + w / 2 - r, cy + h / 2 - r, 0),
                         (cx - w / 2 + r, cy + h / 2 - r, 90), (cx - w / 2 + r, cy - h / 2 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((qx + r * math.cos(a), qy + r * math.sin(a)))
    return pts


def band(cx, cy, r0, r1, a0, a1, n=40):
    outer = [(cx + r1 * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
              cy + r1 * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    inner = [(cx + r0 * math.cos(math.radians(a1 - (a1 - a0) * i / n)),
              cy + r0 * math.sin(math.radians(a1 - (a1 - a0) * i / n))) for i in range(n + 1)]
    return outer + inner


def circle_line(cx, cy, r, n=48):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]


def nozzle(x, y, w, h=26):
    """Сопло: тёмный скруглённый блок (пара, если x != 0)."""
    out = []
    for sx in ((1, -1) if x else (1,)):
        out.append(Part(rrect(sx * x, y - h / 2, w, h, 6), 6, 10, 40, (), 0.35, brick=None))
    return out


# --- варианты (корабли носом вверх) ----------------------------------------------------------
def a1():
    """Капсула с плитами-крыльями."""
    wing = mirror([(0, 200), (150, 250), (178, 300), (178, 520), (150, 560), (0, 600)])
    body = ellipse(0, 400, 112, 236)
    nose = ellipse(0, 166, 30, 26)
    parts = [Part(wing, 9, 10, 0, sym([[(126, 240), (126, 576)]]), 0.9),
             Part(body, 120, 105, 8, sym([[(0, 180), (0, 620)]])),
             Part(nose, 28, 26, 108, sym([[(-1, 166), (24, 166)]]), 0.8, brick=None)]
    parts += nozzle(40, 650, 34) + nozzle(0, 660, 30)
    glow = sym([[(0, 230), (0, 330)], [(140, 300), (140, 500)], [(60, 560), (80, 520)]])
    return parts, [(132, 236, 12, 70)], glow, [(0, 166, 7), (176, 520, 4)], [(40, 662, 22), (0, 672, 20)]


def a2():
    """Диск, дельта-крылья, кольцо реактора, четыре ствола."""
    wing = mirror([(0, 260), (130, 330), (210, 520), (196, 560), (90, 560), (0, 590)])
    body = ellipse(0, 400, 150, 170)
    core = ellipse(0, 400, 58, 66)
    nose = mirror([(0, 196), (26, 210), (34, 250), (0, 252)])
    parts = [Part(wing, 9, 10, 0, sym([[(40, 300), (150, 548)]]), 0.9),
             Part(body, 150, 100, 6, sym([[(0, 230), (0, 570)]])),
             Part(core, 60, 24, 104, (), 0.7, brick=None), Part(nose, 12, 14, 30, (), 0.9, brick=None)]
    parts += nozzle(60, 600, 30) + nozzle(0, 606, 30)
    glow = [circle_line(0, 400, 76)] + sym([[(150, 420), (196, 540)]])
    return parts, [(96, 250, 11, 64), (176, 470, 9, 60)], glow, [(0, 400, 10), (205, 530, 4)], \
        [(60, 612, 20), (0, 618, 20)]


def a3():
    """Веретено с хребтом, крылья стреловидностью вперёд."""
    wing = mirror([(0, 330), (170, 210), (196, 230), (190, 300), (60, 540), (0, 560)])
    body = mirror([(0, 90), (40, 150), (82, 280), (92, 420), (80, 600), (50, 690), (0, 710)])
    spine = mirror([(0, 200), (16, 220), (18, 600), (0, 620)])
    parts = [Part(wing, 8, 10, 0, sym([[(30, 360), (176, 236)]]), 0.9), Part(body, 90, 92, 6, ()),
             Part(spine, 16, 14, 96, sym([[(-1, 300), (16, 300)], [(-1, 420), (16, 420)], [(-1, 520), (16, 520)]]),
                  0.75, brick=None)]
    parts += nozzle(30, 730, 30)
    glow = sym([[(60, 380), (170, 250)], [(0, 230), (0, 290)], [(0, 440), (0, 500)]])
    return parts, [(176, 210, 10, 64)], glow, [(0, 120, 5), (192, 240, 4)], [(30, 742, 20)]


def a4():
    """Двойной корпус, перемычка с куполом, кормовые плиты."""
    plate = mirror([(0, 440), (120, 450), (200, 560), (200, 640), (0, 660)])
    bridge = mirror([(0, 300), (110, 300), (110, 380), (0, 380)])
    parts = [Part(plate, 9, 10, 0, sym([[(100, 456), (110, 652)]]), 0.9),
             Part(bridge, 14, 14, 10, sym([[(0, 300), (0, 380)]]), 0.95)]
    for sx in (1, -1):
        parts.append(Part(ellipse(sx * 104, 380, 62, 250), 64, 96, 8, [[(sx * 104, 140), (sx * 104, 620)]]))
    parts.append(Part(ellipse(0, 340, 44, 54), 46, 22, 30, (), 0.7, brick=None))
    parts += nozzle(104, 668, 40)
    glow = sym([[(104, 200), (104, 300)], [(60, 340), (100, 340)], [(130, 600), (190, 600)]]) + \
        [circle_line(0, 340, 26)]
    return parts, [(104, 132, 12, 70)], glow, [(198, 560, 4)], [(104, 680, 26)]


def a5():
    """Манта: широкий купол, крылья назад, бортовые гондолы с орудиями и соплами."""
    wing = mirror([(0, 300), (150, 340), (270, 560), (262, 600), (180, 590), (0, 560)])
    body = ellipse(0, 400, 150, 190)
    parts = [Part(wing, 9, 10, 0, sym([[(80, 340), (230, 580)]]), 0.9),
             Part(body, 150, 100, 6, sym([[(0, 210), (0, 590)]]))]
    for sx in (1, -1):
        parts.append(Part(ellipse(sx * 186, 470, 34, 110), 34, 40, 60, [[(sx * 186, 370), (sx * 186, 570)]], 0.95,
                          brick=None))
    nose = ellipse(0, 236, 40, 30)
    parts.append(Part(nose, 36, 22, 104, (), 0.75, brick=None))
    parts += nozzle(186, 600, 30) + nozzle(50, 600, 30)
    glow = sym([[(160, 360), (250, 540)], [(0, 280), (0, 360)], [(186, 430), (186, 500)]])
    return parts, [(186, 370, 10, 60)], glow, [(0, 236, 8), (266, 590, 4)], [(186, 612, 20), (50, 612, 20)]


def a6():
    """Подкова: капсула и крыло-дуга вокруг носа, орудия на концах дуги."""
    arc = band(0, 330, 150, 200, 150, 390)
    arc = band(0, 330, 150, 200, -210, 30)
    body = ellipse(0, 420, 100, 220)
    parts = [Part(arc, 12, 14, 0, (), 0.9, brick=(70, 110)), Part(body, 110, 100, 8, sym([[(0, 210), (0, 630)]]))]
    nose = ellipse(0, 196, 26, 24)
    parts.append(Part(nose, 24, 22, 108, (), 0.75, brick=None))
    parts += nozzle(36, 660, 32)
    a_pts = [(175 * math.cos(math.radians(a)), 330 + 175 * math.sin(math.radians(a))) for a in range(-200, 21, 10)]
    glow = [a_pts] + sym([[(0, 260), (0, 340)], [(60, 540), (80, 600)]])
    tips = (175 * math.cos(math.radians(30)), 330 + 175 * math.sin(math.radians(30)))
    return parts, [(tips[0], tips[1] - 10, 12, 70)], glow, [(0, 196, 7)], [(36, 672, 22)]


def a7():
    """Бастион: скруглённый бронекорпус, четыре купола-спонсона с орудиями."""
    hull = rrect(0, 400, 230, 420, 80)
    parts = [Part(hull, 90, 90, 6, sym([[(0, 190), (0, 610)]]))]
    for (x, y) in ((126, 270), (126, 520)):
        for sx in (1, -1):
            parts.append(Part(ellipse(sx * x, y, 52, 52), 52, 50, 50, (), 0.9, brick=None))
    parts.append(Part(rrect(0, 400, 90, 160, 30), 30, 24, 96, sym([[(-1, 400), (45, 400)]]), 0.8, brick=None))
    parts += nozzle(70, 640, 34) + nozzle(0, 646, 34)
    glow = sym([[(0, 330), (0, 470)], [(70, 230), (90, 230)], [(70, 570), (90, 570)]]) + \
        [circle_line(126, 270, 30), circle_line(-126, 270, 30), circle_line(126, 520, 30), circle_line(-126, 520, 30)]
    return parts, [(126, 236, 12, 60), (126, 486, 10, 50)], glow, [], [(70, 656, 22), (0, 662, 22)]


def a8():
    """Стрела: узкий купол, длинные крылья-лезвия назад, хвостовой киль."""
    wing = mirror([(0, 300), (60, 300), (250, 640), (240, 690), (200, 680), (0, 520)])
    body = ellipse(0, 380, 82, 280)
    fin = mirror([(0, 520), (14, 540), (16, 740), (0, 760)])
    parts = [Part(wing, 8, 10, 0, sym([[(60, 320), (230, 660)]]), 0.9),
             Part(body, 84, 96, 8, sym([[(0, 110), (0, 650)]])),
             Part(fin, 14, 16, 80, (), 0.8, brick=None)]
    parts.append(Part(ellipse(0, 160, 24, 30), 24, 20, 104, (), 0.75, brick=None))
    parts += nozzle(40, 690, 30)
    glow = sym([[(90, 380), (226, 640)], [(0, 230), (0, 300)], [(0, 560), (0, 720)]])
    return parts, [(70, 300, 10, 70)], glow, [(0, 160, 7), (244, 680, 4)], [(40, 702, 20)]


VARIANTS = [("A1", "капсула и плиты-крылья", a1), ("A2", "диск, кольцо реактора", a2),
            ("A3", "веретено, крылья вперёд", a3), ("A4", "двойной корпус", a4),
            ("A5", "манта с гондолами", a5), ("A6", "подкова вокруг носа", a6),
            ("A7", "бастион, 4 купола", a7), ("A8", "стрела, крылья-лезвия", a8)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=".")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        font = ImageFont.truetype(os.path.join(root, "assets", "fonts", "Onest-Light.ttf"), 26)
        sm = ImageFont.truetype(os.path.join(root, "assets", "fonts", "Onest-Light.ttf"), 19)
    except OSError:
        font = sm = ImageFont.load_default()
    bg = np.array([0.035, 0.045, 0.085], np.float32)
    tiles = []
    for i, (code, title, make) in enumerate(VARIANTS):
        parts, guns, glow, lights, engines = make()
        rgb, a, emit = render(parts, seed=51 + i, seam_mode="abyss", guns=guns, glow_lines=glow, lights=lights,
                              engines=engines)
        finish(rgb, a, emit).save(os.path.join(args.out_dir, f"abaddon_{code}.png"))
        tiles.append((code, title, finish(rgb, a, emit, np.broadcast_to(bg, rgb.shape))))
        print(code, "ok")
    tw, th = W // 2, H // 2
    cols = 4
    sheet = Image.new("RGB", (tw * cols + 40, th * 2 + 90), tuple(int(c * 255) for c in bg))
    rng = np.random.default_rng(3)
    d = ImageDraw.Draw(sheet)
    for _ in range(500):                                       # звёзды
        x, y = rng.integers(0, sheet.width), rng.integers(0, sheet.height)
        c = int(rng.uniform(70, 200))
        d.point((int(x), int(y)), fill=(c, c, min(255, c + 20)))
    d.text((24, 16), "ABADDON — броня в раскраске «бездна»", fill=(240, 200, 196), font=font)
    for i, (code, title, img) in enumerate(tiles):
        x, y = 20 + (i % cols) * tw, 70 + (i // cols) * th
        sheet.paste(img, (x, y))
        d.text((x + 10, y + 6), f"{code}  {title}", fill=(255, 130, 110), font=sm)
    sheet.save(os.path.join(args.out_dir, "abaddon_abyss.png"))
    print("лист готов")


if __name__ == "__main__":
    main()
