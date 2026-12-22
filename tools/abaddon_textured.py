"""Abaddon — текстурный стиль: литой бронекорпус с вытертыми швами панелей, тёмно-красная раскраска.

Корабль строится из частей (купол корпуса, крылья-плиты, стволы, сенсорный купол), у каждой —
профиль высоты (скругление по расстоянию от края). По высоте считаются нормали и свет, поверх —
шумовая текстура металла, швы панелей (канавки со светлой вытертой кромкой) и сколы.
Режим швов: "worn" — светлые вытертые, "glow" — светящиеся красным.

Запуск:  py tools\\abaddon_textured.py --out-dir папка
(лист abaddon_textured.png и прозрачные спрайты abaddon_T*.png носом вверх)
"""
from __future__ import annotations

import argparse
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

W, H = 640, 800                 # холст в высоком разрешении (потом уменьшается вдвое)
CX = W / 2


# --- шум -----------------------------------------------------------------------------------
def value_noise(rng, shape, cell):
    gh, gw = max(2, int(shape[0] / cell) + 2), max(2, int(shape[1] / cell) + 2)
    g = rng.random((gh, gw)).astype(np.float32)
    img = Image.fromarray((g * 255).astype(np.uint8)).resize((int(gw * cell), int(gh * cell)), Image.BICUBIC)
    return np.asarray(img, np.float32)[: shape[0], : shape[1]] / 255.0


def fbm(rng, shape, cells=(160, 64, 24, 8, 3), amps=(0.35, 0.3, 0.2, 0.1, 0.05)):
    out = np.zeros(shape, np.float32)
    for c, a in zip(cells, amps):
        out += value_noise(rng, shape, c) * a
    return out / sum(amps)


# --- части ---------------------------------------------------------------------------------
class Part:
    def __init__(self, poly, round_r, amp, z=0.0, seams=(), tone=1.0, brick=(86, 128)):
        self.poly = poly            # точки в координатах корабля (x от оси, y сверху)
        self.round_r = round_r      # радиус скругления кромки (больше — «купол»)
        self.amp = amp              # высота
        self.z = z                  # подъём над остальными частями
        self.seams = seams          # линии швов [(x, y)…]
        self.tone = tone            # множитель цвета
        self.brick = brick          # кладка панелей: (высота ряда, длина плиты) или None


def ellipse(cx, cy, rx, ry, n=64):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


def mirror(pts):
    """Правая половина (от x=0 сверху до x=0 снизу) → весь контур."""
    return list(pts) + [(-x, y) for x, y in reversed(pts) if x != 0]


def sym(lines):
    out = []
    for ln in lines:
        out.append(ln)
        if any(abs(x) > 1e-6 for x, _ in ln):
            out.append([(-x, y) for x, y in ln])
    return out


def brick_lines(rng, poly, row_h, plate_w):
    """Кладка панелей по габариту части: ряды и смещённые стыки плит (как кирпичи)."""
    xs = [x for x, _ in poly]
    ys = [y for _, y in poly]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    lines = []
    y = y0 + rng.uniform(0.3, 0.8) * row_h
    row = 0
    while y < y1:
        lines.append([(x0, y), (x1, y)])
        yn = y + row_h * rng.uniform(0.6, 1.4)
        off = rng.uniform(0.2, 0.8) * plate_w
        x = x0 + off
        while x < x1:
            xj = x + rng.uniform(-6, 6)
            if rng.random() < 0.8:
                lines.append([(xj, y), (xj, min(yn, y1))])
            if rng.random() < 0.18:                     # мелкая врезная панель
                pw, ph = rng.uniform(18, 34), rng.uniform(14, 26)
                px, py = xj + rng.uniform(10, 30), y + rng.uniform(10, max(12, (yn - y) - ph - 10))
                lines.append([(px, py), (px + pw, py), (px + pw, py + ph), (px, py + ph), (px, py)])
            x += plate_w * rng.uniform(0.6, 1.5)
        y, row = yn, row + 1
    return lines


ASH = (0.31, 0.24, 0.245)          # раскраска «abyss» (как у второго листа): пепел/обсидиан
RED = np.array([1.0, 0.17, 0.09], np.float32)


def render(parts, seed, seam_mode="worn", base=(0.26, 0.055, 0.055), guns=(), glow_lines=(), lights=(),
           engines=()):
    """seam_mode: "worn" — светлые вытертые швы, "glow" — все швы светятся,
    "abyss" — швы тёмные канавки, светятся только glow_lines; lights — огни (x, y, r);
    engines — сопла (x, y, ширина), факел назад."""
    if seam_mode == "abyss":
        base = ASH
    rng = np.random.default_rng(seed)
    height = np.full((H, W), -1.0, np.float32)
    owner = np.full((H, W), -1, np.int32)
    cover = np.zeros((H, W), bool)
    tone = np.ones((H, W), np.float32)
    masks = []
    for i, p in enumerate(parts):
        im = Image.new("L", (W, H))
        ImageDraw.Draw(im).polygon([(CX + x, y) for x, y in p.poly], fill=255)
        m = np.asarray(im) > 127
        d = ndimage.distance_transform_edt(m)
        t = np.clip(d / p.round_r, 0, 1)
        h = np.sqrt(1 - (1 - t) ** 2) * p.amp + p.z
        upd = m & (h >= height)
        height[upd] = h[upd]
        owner[upd] = i
        tone[upd] = p.tone
        cover |= m
        masks.append(m)
    height[~cover] = 0.0
    # швы: у каждой части — только там, где она сверху, и не у самой кромки
    seam = np.zeros((H, W), np.float32)
    for i, p in enumerate(parts):
        lay = Image.new("L", (W, H))
        ld = ImageDraw.Draw(lay)
        lines = list(p.seams)
        if p.brick:
            lines += brick_lines(rng, p.poly, *p.brick)
        for ln in lines:
            pts = [(CX + x + rng.normal(0, 0.5), y + rng.normal(0, 0.5)) for x, y in ln]
            ld.line(pts, fill=255, width=4)
        vis = (owner == i) & ndimage.binary_erosion(masks[i], iterations=6)
        seam = np.maximum(seam, np.asarray(lay, np.float32) / 255.0 * vis)
    # рваная кромка швов, разрывы и сколы
    jag = fbm(rng, (H, W), cells=(6, 3, 1.5), amps=(0.5, 0.3, 0.2))
    soft = ndimage.gaussian_filter(seam, 1.1)
    seam = np.clip((soft - 0.25 - (jag - 0.5) * 0.5) * 3.0, 0, 1)
    wear = fbm(rng, (H, W), cells=(36, 12, 5), amps=(0.5, 0.3, 0.2))
    seam *= np.clip((wear - 0.25) * 4.0, 0.25, 1.0)
    if seam_mode != "abyss":
        chips = (fbm(rng, (H, W), cells=(7, 3, 1.5), amps=(0.4, 0.4, 0.2)) > 0.66) & \
            (ndimage.gaussian_filter(seam, 2.5) > 0.10) & cover
        seam = np.maximum(seam, chips * 0.8)
    # рельеф: канавки швов и шероховатость литья
    rough = fbm(rng, (H, W), cells=(5, 2.5, 1.2), amps=(0.45, 0.35, 0.2))
    dents = fbm(rng, (H, W), cells=(30, 12), amps=(0.6, 0.4))
    height += (rough - 0.5) * 1.6 + (dents - 0.5) * 3.0
    height -= ndimage.gaussian_filter(seam, 1.0) * 1.2
    # стволы — отдельные цилиндры поверх
    gun_mask = np.zeros((H, W), bool)
    yy, xx = np.mgrid[0:H, 0:W]
    for (gx, gy, gw, gl) in guns:
        for sx in ((1, -1) if gx else (1,)):
            x0, x1 = CX + sx * gx - gw / 2, CX + sx * gx + gw / 2
            m = (xx >= x0) & (xx <= x1) & (yy >= gy - gl) & (yy <= gy)
            u = np.clip(1 - ((xx - (x0 + x1) / 2) / (gw / 2)) ** 2, 0, 1)
            hg = (np.sqrt(u) * gw * 0.5 + 120) * m
            upd = m & (hg > height)
            height[upd] = hg[upd]
            gun_mask |= m
            for ry in (gy - gl + 3, gy - gl * 0.5, gy - 6):
                ring = m & (np.abs(yy - ry) < 2.5)
                height[ring] += 2.5
            cover |= m
    # нормали и свет
    hs = ndimage.gaussian_filter(height, 0.7)
    gy_, gx_ = np.gradient(hs)
    nx, ny, nz = -gx_, -gy_, np.ones_like(hs)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / ln, ny / ln, nz / ln
    L = np.array([-0.55, -0.62, 0.56])
    L /= np.linalg.norm(L)
    diff = np.clip(nx * L[0] + ny * L[1] + nz * L[2], 0, 1)
    hv = L + np.array([0, 0, 1.0])
    hv /= np.linalg.norm(hv)
    spec = np.clip(nx * hv[0] + ny * hv[1] + nz * hv[2], 0, 1) ** 16
    ao = np.clip(1.0 - (ndimage.gaussian_filter(height, 6) - height) * 0.03, 0.5, 1.0)
    # текстура металла: пятна, зерно, грязь (с уходом в серо-коричневый)
    tex = fbm(rng, (H, W))
    grain = rng.random((H, W)).astype(np.float32)
    grain = ndimage.gaussian_filter(grain, 0.6)
    grime = fbm(rng, (H, W), cells=(70, 24, 8), amps=(0.5, 0.3, 0.2))
    b = np.array(base, np.float32)
    dirt = np.array([0.17, 0.12, 0.10], np.float32)
    g = np.clip((grime - 0.45) * 2.2, 0, 1)[..., None] * (0.45 if seam_mode == "abyss" else 1.0)
    alb = (b * (1 - g) + dirt * g) * (0.7 + 0.6 * tex[..., None]) * (0.75 + 0.5 * grain[..., None]) \
        * tone[..., None]
    alb[gun_mask] = alb[gun_mask] * 0.55 + np.array([0.09, 0.08, 0.08]) * 0.45
    light = (0.32 + 1.05 * diff) * ao
    rgb = alb * light[..., None] + spec[..., None] * np.array([0.5, 0.4, 0.38]) * 0.18
    emit = np.zeros_like(rgb)
    if seam_mode == "worn":
        seam_col = np.array([0.82, 0.76, 0.74], np.float32)
        s3 = np.clip(seam, 0, 1)[..., None] * (0.55 + 0.45 * diff[..., None]) * (0.75 + 0.5 * grain[..., None])
        rgb = rgb * (1 - np.clip(s3, 0, 1)) + seam_col * np.clip(s3, 0, 1)
    elif seam_mode == "abyss":                     # швы — тёмные канавки; светятся отдельные линии
        s3 = np.clip(seam, 0, 1)[..., None]
        rgb = rgb * (1 - 0.7 * s3)
        lay = Image.new("L", (W, H))
        ld = ImageDraw.Draw(lay)
        for ln in glow_lines:
            ld.line([(CX + x, y) for x, y in ln], fill=255, width=4)
        for (lx, ly, lr) in lights:
            ld.ellipse([CX + lx - lr, ly - lr, CX + lx + lr, ly + lr], fill=255)
        core = np.asarray(lay, np.float32) / 255.0 * cover
        slot = ndimage.binary_dilation(core > 0.5, iterations=2)
        rgb[slot] *= 0.25                          # прорезь вокруг свечения
        glow = core * 0.75 + ndimage.gaussian_filter(core, 2.0) * 0.8 + ndimage.gaussian_filter(core, 7.0) * 0.7
        emit = glow[..., None] * RED
    else:                                          # glow: швы тёмные, внутри светятся
        s3 = np.clip(seam, 0, 1)[..., None]
        rgb = rgb * (1 - 0.85 * s3)
        core = np.clip(seam - 0.3, 0, 1)
        glow = ndimage.gaussian_filter(core, 0.8) * 1.2 + ndimage.gaussian_filter(core, 4.0) * 0.9
        emit = glow[..., None] * np.array([1.0, 0.2, 0.08], np.float32)
    # факелы сопел (назад, вниз по холсту)
    for (ex, ey, ew) in engines:
        for sx in ((1, -1) if ex else (1,)):
            plume = np.exp(-(((xx - (CX + sx * ex)) / (ew * 0.45)) ** 2)) * \
                np.exp(-np.clip(yy - ey, 0, None) / (ew * 1.3)) * (yy >= ey - ew * 0.3)
            halo = np.exp(-np.hypot(xx - (CX + sx * ex), yy - ey) / (ew * 0.8)) * 0.4
            emit += (plume * 0.7 + halo)[..., None] * RED
    # тонкий тёмный контур
    edge = ndimage.binary_dilation(cover, iterations=2) & ~cover
    a = (cover | edge).astype(np.float32)
    rgb[edge] = (0.03, 0.015, 0.015)
    rgb = np.clip(rgb, 0, 1)
    return rgb, a, emit


def finish(rgb, a, emit, bg=None):
    """Уменьшить вдвое; bg — фон (RGB) или None (прозрачный спрайт)."""
    if bg is not None:
        out = bg * (1 - a[..., None]) + rgb * a[..., None] + emit
        img = Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8))
    else:                                          # факелы за корпусом — тоже в альфу
        ea = np.clip(emit.max(axis=-1), 0, 1)
        alpha = np.clip(np.maximum(a, ea), 0, 1)
        col = (rgb * a[..., None] + emit) / np.maximum(alpha, 1e-4)[..., None]
        rgba = np.dstack([np.clip(col, 0, 1), alpha])
        img = Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA")
    return img.resize((W // 2, H // 2), Image.LANCZOS)


# =============================================================================================
# Варианты
# =============================================================================================
def grid_seams(x0, x1, y0, y1, nx, ny, rng, jitter=6):
    lines = []
    for i in range(1, ny):
        y = y0 + (y1 - y0) * i / ny + rng.uniform(-jitter, jitter)
        lines.append([(x0, y), (x1, y)])
    for j in range(1, nx):
        x = x0 + (x1 - x0) * j / nx
        ya = y0 + rng.uniform(0, (y1 - y0) * 0.3)
        lines.append([(x, ya), (x, y1 - rng.uniform(0, (y1 - y0) * 0.3))])
    return lines


def t1(rng):
    """Капсула с плитами-крыльями: корпус-купол, крылья трапецией, сенсорный купол на носу."""
    wing = mirror([(0, 190), (150, 250), (176, 300), (176, 520), (150, 560), (0, 610)])
    wing_seams = sym([[(126, 240), (126, 576)]])
    body = ellipse(0, 400, 112, 230)
    body_seams = sym([[(0, 180), (0, 620)]])
    nose = ellipse(0, 172, 30, 26)
    parts = [Part(wing, 9, 10, 0, wing_seams, 0.92), Part(body, 120, 105, 8, body_seams),
             Part(nose, 28, 26, 108, sym([[(-1, 172), (24, 172)]]), 0.85, brick=None)]
    return parts, [(132, 236, 12, 70)]


def t2(rng):
    """Широкий диск с короткими дельта-крыльями и четырьмя стволами."""
    wing = mirror([(0, 260), (130, 330), (210, 520), (196, 560), (90, 560), (0, 590)])
    wing_seams = sym([[(40, 300), (150, 548)]])
    body = ellipse(0, 400, 150, 170)
    body_seams = sym([[(0, 230), (0, 570)]])
    core = ellipse(0, 400, 58, 66)
    core_seams = sym([[(0, 334), (0, 466)], [(-1, 400), (58, 400)]])
    nose = mirror([(0, 196), (26, 210), (34, 250), (0, 252)])
    parts = [Part(wing, 9, 10, 0, wing_seams, 0.9), Part(body, 150, 100, 6, body_seams),
             Part(core, 60, 24, 104, core_seams, 0.82, brick=None), Part(nose, 12, 14, 30, (), 0.9, brick=None)]
    return parts, [(96, 250, 11, 64), (176, 470, 9, 60)]


def t3(rng):
    """Вытянутый корпус-веретено, крылья стреловидностью вперёд, хребет."""
    wing = mirror([(0, 330), (170, 210), (196, 230), (190, 300), (60, 540), (0, 560)])
    wing_seams = sym([[(30, 360), (176, 236)]])
    body = mirror([(0, 90), (40, 150), (82, 280), (92, 420), (80, 600), (50, 690), (0, 710)])
    body_seams = sym([[(0, 100), (0, 700)]])
    spine = mirror([(0, 200), (16, 220), (18, 600), (0, 620)])
    parts = [Part(wing, 8, 10, 0, wing_seams, 0.9), Part(body, 90, 92, 6, body_seams),
             Part(spine, 16, 14, 96, sym([[(-1, 300), (16, 300)], [(-1, 420), (16, 420)], [(-1, 520), (16, 520)]]), 0.8, brick=None)]
    return parts, [(176, 210, 10, 64)]


def t4(rng):
    """Тяжёлый: двойной корпус-капсулы, перемычка, широкие кормовые плиты."""
    plate = mirror([(0, 440), (120, 450), (200, 560), (200, 640), (0, 660)])
    plate_seams = sym([[(10, 520), (196, 560)], [(10, 600), (200, 600)], [(100, 456), (110, 652)], [(160, 520), (160, 646)]])
    bridge = mirror([(0, 300), (110, 300), (110, 380), (0, 380)])
    bridge_seams = sym([[(0, 300), (0, 380)], [(60, 300), (60, 380)], [(-1, 340), (110, 340)]])
    parts = [Part(plate, 9, 10, 0, plate_seams, 0.9), Part(bridge, 14, 14, 10, bridge_seams, 0.95)]
    for sx in (1, -1):
        hull = ellipse(sx * 104, 380, 62, 250)
        seams = [[(sx * 104, 140), (sx * 104, 620)]]
        parts.append(Part(hull, 64, 96, 8, seams))
    core = ellipse(0, 340, 44, 54)
    parts.append(Part(core, 46, 22, 30, sym([[(-1, 340), (44, 340)]]), 0.85, brick=None))
    return parts, [(104, 132, 12, 70)]


VARIANTS = [
    ("T1", "капсула с плитами-крыльями", t1, "worn"),
    ("T2", "то же — светящиеся швы", t1, "glow"),
    ("T3", "диск, дельта-крылья, 4 ствола", t2, "worn"),
    ("T4", "веретено, крылья вперёд", t3, "worn"),
    ("T5", "двойной корпус, кормовые плиты", t4, "worn"),
    ("T6", "диск — светящиеся швы", t2, "glow"),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=".")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    from PIL import ImageFont
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        font = ImageFont.truetype(os.path.join(root, "assets", "fonts", "Onest-Light.ttf"), 26)
        sm = ImageFont.truetype(os.path.join(root, "assets", "fonts", "Onest-Light.ttf"), 19)
    except OSError:
        font = sm = ImageFont.load_default()
    bg = np.array([0.07, 0.08, 0.20], np.float32)          # тёмно-синий фон, как на референсе
    tiles = []
    for i, (code, title, make, mode) in enumerate(VARIANTS):
        rng = np.random.default_rng(100 + i)
        parts, guns = make(np.random.default_rng(7 + i))
        rgb, a, emit = render(parts, seed=31 + i, seam_mode=mode, guns=guns)
        finish(rgb, a, emit).save(os.path.join(args.out_dir, f"abaddon_{code}.png"))
        tiles.append((code, title, finish(rgb, a, emit, np.broadcast_to(bg, rgb.shape))))
        print(code, "ok")
    tw, th = W // 2, H // 2
    sheet = Image.new("RGB", (tw * 3 + 40, th * 2 + 90), tuple(int(c * 255) for c in bg))
    d = ImageDraw.Draw(sheet)
    d.text((24, 16), "ABADDON — броня со швами, тёмно-красный", fill=(240, 200, 196), font=font)
    for i, (code, title, img) in enumerate(tiles):
        x, y = 20 + (i % 3) * tw, 70 + (i // 3) * th
        sheet.paste(img, (x, y))
        d.text((x + 10, y + 6), f"{code}  {title}", fill=(255, 140, 120), font=sm)
    sheet.save(os.path.join(args.out_dir, "abaddon_textured.png"))
    print("лист готов")


if __name__ == "__main__":
    main()
