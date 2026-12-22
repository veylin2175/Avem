"""Процедурная анимация: звезда с короной и свечением + переливающаяся туманность-вихрь.

Ничего не рисуется вручную — всё строится из шумовых текстур. Анимация зациклена
бесшовно, поэтому GIF/кадры можно крутить бесконечно.

Запуск:
    pip install numpy pillow
    python star_nebula.py                    # жёлтая звезда → star_nebula.gif
    python star_nebula.py --size 640 --frames 96 --out my.gif
    python star_nebula.py --png-dir frames   # дополнительно сохранить кадры PNG
"""
from __future__ import annotations

import argparse
import math
import os

import numpy as np
from PIL import Image

TAU = 2 * math.pi
TEX = 512  # размер шумовых текстур (они бесшовные — «заворачиваются» по краям)


# --- шум ----------------------------------------------------------------------------
def make_noise(seed: int, beta: float = 3.2, size: int = TEX) -> np.ndarray:
    """Бесшовная фрактальная текстура (fBm) через фильтрацию белого шума в спектре.

    beta — наклон спектра: больше — крупнее и мягче детали, меньше — мельче и резче.
    """
    rng = np.random.default_rng(seed)
    white = rng.standard_normal((size, size))
    fx = np.fft.fftfreq(size)[:, None]
    fy = np.fft.fftfreq(size)[None, :]
    f = np.sqrt(fx * fx + fy * fy)
    f[0, 0] = 1.0
    spectrum = np.fft.fft2(white) / f ** (beta / 2)
    spectrum[0, 0] = 0
    n = np.real(np.fft.ifft2(spectrum))
    n = (n - n.mean()) / n.std()
    return (0.5 + 0.18 * n).clip(0, 1).astype(np.float32)   # ~[0, 1], среднее 0.5


def sample(tex: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Билинейная выборка из бесшовной текстуры, координаты в текселях (с заворачиванием)."""
    size = tex.shape[0]
    x0 = np.floor(x)
    y0 = np.floor(y)
    fx = x - x0
    fy = y - y0
    x0 = x0.astype(np.int64) % size
    y0 = y0.astype(np.int64) % size
    x1 = (x0 + 1) % size
    y1 = (y0 + 1) % size
    a = tex[y0, x0] * (1 - fx) + tex[y0, x1] * fx
    b = tex[y1, x0] * (1 - fx) + tex[y1, x1] * fx
    return a * (1 - fy) + b * fy


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ramp(v: np.ndarray, stops: list[tuple[float, tuple[float, float, float]]]) -> np.ndarray:
    """Градиент: v (0..1) → RGB по опорным точкам."""
    v = np.clip(v, 0.0, 1.0)
    pos = np.array([p for p, _ in stops], dtype=np.float32)
    cols = np.array([c for _, c in stops], dtype=np.float32)
    out = np.empty(v.shape + (3,), dtype=np.float32)
    for ch in range(3):
        out[..., ch] = np.interp(v, pos, cols[:, ch])
    return out


# --- палитры ----------------------------------------------------------------------
PALETTES = {
    "yellow": dict(
        surface=[(0.0, (0.7, 0.18, 0.02)), (0.35, (1.0, 0.5, 0.08)), (0.65, (1.0, 0.78, 0.3)),
                 (1.0, (1.0, 0.93, 0.7))],
        rim=(1.0, 0.82, 0.45), corona=(1.0, 0.62, 0.24), bloom=(1.0, 0.55, 0.28),
        nebula=[(0.0, (1.0, 0.62, 0.22)), (0.3, (0.95, 0.3, 0.42)), (0.55, (0.62, 0.24, 0.85)),
                (0.8, (0.22, 0.42, 0.95)), (1.0, (0.1, 0.7, 0.8))],
    ),
}


class Scene:
    def __init__(self, size: int, palette: dict, seed: int = 7):
        self.size = size
        self.pal = palette
        # Нормализованные координаты: центр (0, 0), край кадра ±1.
        ax = (np.arange(size, dtype=np.float32) + 0.5) / size * 2 - 1
        self.x, self.y = np.meshgrid(ax, ax)
        self.r = np.hypot(self.x, self.y)
        self.theta = np.arctan2(self.y, self.x)
        self.px = 2.0 / size                  # размер пикселя в нормализованных единицах
        self.star_r = 0.1                   # радиус звезды

        # Шумовые текстуры разного «характера».
        self.n_big = make_noise(seed + 1, beta=3.6)      # крупные облака
        self.n_mid = make_noise(seed + 2, beta=3.0)      # средние детали / волокна
        self.n_warp = make_noise(seed + 3, beta=3.8)     # искажение пространства
        self.n_fine = make_noise(seed + 4, beta=2.4)     # грануляция поверхности
        self.n_ray = make_noise(seed + 5, beta=2.8)      # лучи короны
        self.n_hue = make_noise(seed + 6, beta=4.0)      # переливы цвета

        self._make_background(seed)
        self._precompute()

    # --- статичные части ------------------------------------------------------------
    def _make_background(self, seed: int) -> None:
        rng = np.random.default_rng(seed + 100)
        s = self.size
        count = int(s * s / 900)
        self.bg_stars = dict(
            x=rng.uniform(0, s, count), y=rng.uniform(0, s, count),
            b=rng.power(4.0, count) * 0.9 + 0.1, k=rng.integers(1, 4, count),
            ph=rng.uniform(0, TAU, count),
            tint=rng.uniform(0.75, 1.0, (count, 3)),
        )

    def _precompute(self) -> None:
        r = self.r
        rs = self.star_r
        # Огибающая туманности: плотнее у звезды, плавно исчезает к краю системы.
        self.neb_env = np.exp(-(r / 0.82) ** 2.6) * smoothstep(rs * 0.6, rs * 2.2, r) + \
            0.25 * np.exp(-(r / rs / 2.2) ** 2)
        # Подсветка туманности звездой.
        self.neb_light = 0.35 + 1.1 / (1 + (r / 0.22) ** 2)
        # Спиральные координаты туманности (см. _nebula_layer).
        log_r = np.log(np.maximum(r, 0.02))
        self.spiral_x = -(self.theta + 2.2 * log_r) / TAU * TEX   # бесшовно по углу
        self.spiral_y = log_r * 150
        # Веса слоёв по радиусу: у звезды — быстрый слой, дальше — средний, снаружи — медленный.
        w_in = np.exp(-(r / 0.28) ** 2)
        w_out = smoothstep(0.32, 0.75, r)
        w_mid = np.clip(1 - w_in - w_out, 0, None)
        total = w_in + w_mid + w_out
        self.layer_w = (w_in / total, w_mid / total, w_out / total)

        # Сфера звезды.
        rr = r / rs
        self.rr = rr
        inside = np.clip(1 - rr * rr, 0, 1)
        self.z = np.sqrt(inside)
        self.disc = np.clip((rs - r) / self.px + 0.5, 0, 1)   # сглаженный край диска
        bulge = 1.0 / (0.35 + 0.65 * self.z)                 # «натягиваем» текстуру на шар
        self.sphere_u = self.x / rs * bulge
        self.sphere_v = self.y / rs * bulge
        out = np.clip(rr - 1, 0, None)
        self.glow_rim = 1.0 / (1 + (out * 7) ** 2)
        self.glow_corona = np.exp(-out / 0.55)
        self.glow_bloom = 1.0 / (1 + (rr / 3.2) ** 2)
        self.ray_x = self.theta / TAU * TEX * 2                  # угол → координата (бесшовно)
        self.ray_y_base = np.log(np.maximum(rr, 0.2)) * 70

    # --- туманность ---------------------------------------------------------------------
    # Туманность строится в спиральных координатах: X — поперёк рукавов (угол, закрученный
    # по логарифмической спирали), Y — вдоль рукавов (логарифм радиуса). Вращение = сдвиг X
    # ровно на один тайл текстуры за цикл, поэтому петля бесшовная и каждый кадр чёткий.
    # Три слоя с разной скоростью (внутренний быстрее), смешанные по радиусу, дают вихрь
    # с «дифференциальным» вращением. Все множители при X и Y — целые: иначе появился бы шов.
    def _nebula_layer(self, t: float, m: int, salt: float):
        x = self.spiral_x * m + t * TEX + salt
        y = self.spiral_y + salt * 1.7
        # Искажение «дышит» по кругу — завитки медленно перекручиваются (тоже зациклено).
        cx, cy = 24 * math.cos(TAU * t + salt), 24 * math.sin(TAU * t + salt)
        qx = sample(self.n_warp, x + cx + 37, y + cy) - 0.5
        qy = sample(self.n_warp, x - cy, y + cx + 91) - 0.5
        rx = sample(self.n_big, x + qx * 150 + 17, y + qy * 150) - 0.5
        ry = sample(self.n_big, x + qx * 150, y + qy * 150 + 53) - 0.5
        x2, y2 = x + rx * 120, y + ry * 120
        clouds = sample(self.n_big, x2, y2)
        fil = sample(self.n_mid, x2 * 2 + 11, y2 * 2 - 7)
        filaments = (1 - np.abs(2 * fil - 1)) ** 4          # тонкие светящиеся волокна
        density = smoothstep(0.4, 0.78, clouds) * (0.45 + 1.4 * filaments)
        dust = smoothstep(0.56, 0.8, sample(self.n_mid, x2 + 200, y2 + 133))
        return density, dust

    def _nebula(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        density = np.zeros_like(self.r)
        dust = np.zeros_like(self.r)
        for (m, salt), w in zip(((3, 0.0), (5, 211.0), (8, 397.0)), self.layer_w):
            d, du = self._nebula_layer(t, m, salt)
            density += d * w
            dust += du * w

        # Переливы цвета: шум, который «ходит по кругу» — тоже зациклен.
        ox, oy = 60 * math.cos(TAU * t), 60 * math.sin(TAU * t)
        hue_n = sample(self.n_hue, self.x * 140 + ox, self.y * 140 + oy)
        shimmer = sample(self.n_big, self.x * 300 - oy * 0.8, self.y * 300 + ox * 0.8)
        hue = np.clip(self.r * 1.15 + (hue_n - 0.5) * 1.3, 0, 1)
        color = ramp(hue, self.pal["nebula"])
        # Крупные сгустки и разрывы — чтобы туманность была клочковатой, а не ровной.
        clumps = smoothstep(0.3, 0.72, sample(self.n_big, self.x * 110 + oy * 0.3 + 400,
                                                self.y * 110 - ox * 0.3 + 250))
        bright = density * self.neb_env * self.neb_light * (0.7 + 0.6 * shimmer) * (0.2 + 1.15 * clumps)
        return color * bright[..., None] * 0.95, dust * self.neb_env

    # --- звезда -------------------------------------------------------------------------
    def _star(self, t: float) -> np.ndarray:
        c, s = math.cos(TAU * t), math.sin(TAU * t)
        u, v = self.sphere_u * 55, self.sphere_v * 55
        # «Кипение»: два слоя шума движутся по окружностям в разные стороны.
        g1 = sample(self.n_fine, u + 18 * c, v + 18 * s)
        g2 = sample(self.n_mid, u * 0.55 - 14 * s + 300, v * 0.55 + 14 * c)
        gran = 0.6 * g1 + 0.4 * g2
        cells = sample(self.n_fine, u * 2.2 - 9 * s, v * 2.2 + 9 * c)   # мелкие «ячейки»
        gran = 0.75 * gran + 0.25 * cells
        limb = 0.35 + 0.65 * self.z ** 0.6                    # потемнение к краю диска
        temp = np.clip(limb * (0.72 + 1.6 * (gran - 0.5)) + 0.06, 0, 1)
        surface = ramp(temp, self.pal["surface"]) * (0.42 + 0.72 * limb)[..., None]

        # Корона: лучи текут наружу (сдвиг ровно на тайл текстуры за цикл — бесшовно).
        rays = sample(self.n_ray, self.ray_x, self.ray_y_base - t * TEX)
        rays2 = sample(self.n_ray, self.ray_x * 0.5 + 101, self.ray_y_base * 0.6 - t * TEX + 57)
        streak = (0.35 + 1.6 * (0.6 * rays + 0.4 * rays2) ** 3)
        pulse = 1 + 0.07 * math.sin(TAU * t) + 0.04 * math.sin(2 * TAU * t + 1.3)

        glow = (np.array(self.pal["rim"]) * (self.glow_rim * 1.5)[..., None]
                + np.array(self.pal["corona"]) * (self.glow_corona * streak * 0.9)[..., None]
                + np.array(self.pal["bloom"]) * (self.glow_bloom * 0.55)[..., None]) * pulse
        glow *= (1 - self.disc)[..., None] * 0.95 + 0.05
        return surface * self.disc[..., None] + glow

    # --- фон ----------------------------------------------------------------------------
    def _stars_layer(self, t: float) -> np.ndarray:
        s = self.size
        img = np.zeros((s, s, 3), dtype=np.float32)
        st = self.bg_stars
        tw = 0.65 + 0.35 * np.sin(TAU * t * st["k"] + st["ph"])   # мерцание (зациклено)
        xi = st["x"].astype(int)
        yi = st["y"].astype(int)
        vals = (st["b"] * tw)[:, None] * st["tint"]
        np.add.at(img, (yi, xi), vals)
        # Яркие звёзды чуть «расплываются».
        big = st["b"] > 0.75
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            np.add.at(img, ((yi[big] + dy) % s, (xi[big] + dx) % s), vals[big] * 0.3)
        return img

    # --- кадр ---------------------------------------------------------------------------
    def frame(self, t: float) -> np.ndarray:
        nebula, dust = self._nebula(t)
        bg = self._stars_layer(t) * ((1 - 0.85 * dust) * (1 - self.disc))[..., None]
        base = np.array([0.012, 0.014, 0.035], dtype=np.float32)   # глубокий космос
        hdr = base + bg + nebula * (1 - 0.55 * dust)[..., None] + self._star(t)
        # Мягкая «киношная» компрессия яркости: яркое не выгорает в белое пятно.
        ldr = 1 - np.exp(-hdr * 1.25)
        ldr = ldr ** (1 / 1.12)
        return (np.clip(ldr, 0, 1) * 255 + 0.5).astype(np.uint8)


def save_gif(frames: list, out: str, fps: int, star_r: float) -> None:
    """GIF с общей палитрой на все кадры (без «мигания» цветов).

    В палитру отдельно добавляются цвета звезды, а сам диск звезды квантуется без
    дизеринга — иначе на ярком диске появляются тёмные «точки».
    """
    size = frames[0].shape[0]
    c, k = size // 2, int(size * star_r * 1.8)
    star = np.concatenate([f[c - k:c + k, c - k:c + k] for f in frames[::6]], axis=0)
    star = np.concatenate([star] * (size // star.shape[1] + 1), axis=1)[:, :size]
    strip = np.concatenate(frames[::12] + [star], axis=0)
    palette = Image.fromarray(strip).quantize(colors=256, method=Image.Quantize.MEDIANCUT, kmeans=3)

    yy, xx = np.mgrid[0:size, 0:size]
    disc = np.hypot(xx - c + 0.5, yy - c + 0.5) < size / 2 * star_r * 1.08
    images = []
    for f in frames:
        img = Image.fromarray(f)
        dithered = np.asarray(img.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG))
        flat = np.asarray(img.quantize(palette=palette, dither=Image.Dither.NONE))
        p_img = Image.fromarray(np.where(disc, flat, dithered).astype(np.uint8), "P")
        p_img.putpalette(palette.getpalette())
        images.append(p_img)
    images[0].save(out, save_all=True, append_images=images[1:],
                   duration=round(1000 / fps), loop=0, disposal=1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--size", type=int, default=480)
    ap.add_argument("--frames", type=int, default=96)
    ap.add_argument("--fps", type=int, default=16)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=None)
    ap.add_argument("--png-dir", default=None, help="папка для кадров PNG")
    args = ap.parse_args()

    palette = PALETTES["yellow"]
    out = args.out or "star_nebula.gif"
    scene = Scene(args.size, palette, args.seed)

    frames = []
    for i in range(args.frames):
        frames.append(scene.frame(i / args.frames))
        print(f"\rкадр {i + 1}/{args.frames}", end="", flush=True)
    print()

    if args.png_dir:
        os.makedirs(args.png_dir, exist_ok=True)
        for i, f in enumerate(frames):
            Image.fromarray(f).save(os.path.join(args.png_dir, f"frame_{i:03d}.png"))

    save_gif(frames, out, args.fps, scene.star_r)
    print(f"готово: {out} ({os.path.getsize(out) / 1e6:.1f} МБ)")


if __name__ == "__main__":
    main()
