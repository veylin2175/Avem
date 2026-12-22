"""Демо: вращающиеся пояса секторов домашней (жёлтой) системы.

Каждый пояс плавно и непрерывно вращается вокруг звезды по часовой стрелке — как орбиты.
Внутренние пояса быстрее, внешние медленнее; за период пояс проходит ровно одно гнездо.
Вместе с поясом движется всё, что в его секторах: планеты, астероиды, станции, корабли.
Звезда и туманность неподвижны — это фон.

Границы секторов по умолчанию не видны (G — показать). Закрытые сектора прозрачные: космос
и туманность видны, но планет и астероидов там не видно — они проявляются, когда сектор
открывают (клик по сектору или O — открыть/закрыть все).

Всё рисуется с точностью до долей пикселя — иначе медленное движение «дрожит» (позиции
округлялись до целых пикселей и прыгали на 1 px).

Управление: колёсико — зум, тянуть мышью — сдвиг, клик — открыть сектор, O — открыть/закрыть
все сектора, G — границы, Пробел — пауза, Esc — выход.

Запуск (из папки проекта):
    py tools\\rotating_rings_demo.py
    py tools\\rotating_rings_demo.py --open            # все сектора открыты
    py tools\\rotating_rings_demo.py --record rings.mp4 --seconds 30   # видео (нужен ffmpeg)
"""
from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pygame  # noqa: E402

from game import config  # noqa: E402

# Пояс → период, с: за это время пояс проезжает ровно одно гнездо (в игре — минуты).
RING_PERIODS = {1: 12.0, 2: 18.0, 3: 26.0, 4: 38.0}
REVEAL_TIME = 0.7            # за сколько секунд проявляется содержимое открытого сектора
SUB = 4                      # точность отрисовки: 1/SUB пикселя


def ring_angle(ring: int, t: float) -> float:
    """Угол поворота пояса к моменту t (радианы, по часовой стрелке на экране)."""
    if ring <= 0:
        return 0.0
    period = RING_PERIODS.get(ring, 1e9)
    return 2 * math.pi * t / (6 * ring * period)


def _rot(x: float, y: float, a: float) -> tuple[float, float]:
    c, s = math.cos(a), math.sin(a)
    return c * x - s * y, s * x + c * y


class RingRotator:
    """Поворачивает содержимое поясов вокруг звезды (меняет позиции объектов в системе)."""

    def __init__(self, system, fleet=None):
        self.system = system
        self.fleet = fleet
        self.t = 0.0
        self.objects = []                       # (объект, пояс, исходные x, y)
        for p in system.planets:
            self.objects.append((p, system.sectors[p.sector].ring, p.x, p.y))
        for a in system.asteroids:
            self.objects.append((a, system.sectors[a.sector].ring, a.x, a.y))
        for st in system.stations:
            self.objects.append((st, system.sectors[st.sector].ring, st.x, st.y))
        self.rings = sorted({s.ring for s in system.sectors.values() if s.ring > 0})

    def apply(self, t: float) -> None:
        self.t = t
        for obj, ring, x0, y0 in self.objects:
            obj.x, obj.y = _rot(x0, y0, ring_angle(ring, t))
        if self.fleet is not None:
            for ship in self.fleet.ships:
                ship.x, ship.y = self.fleet.slot(self.system, ship)

    def sector_at(self, x: float, y: float):
        """Сектор (с учётом поворота поясов) под мировой точкой."""
        for ring in [0] + self.rings:
            ux, uy = _rot(x, y, -ring_angle(ring, self.t))
            s = self.system.sector_at(ux, uy)
            if s is not None and s.ring == ring:
                return s
        return None

    def corners(self, sector):
        a = ring_angle(sector.ring, self.t)
        return [_rot(x, y, a) for x, y in self.system.layout.corners(sector.hex)]


class SubpixelPainter:
    """Круги и спрайты с точностью до 1/SUB пикселя (кэшируются по дробной части)."""

    def __init__(self):
        self.cache = {}

    def _put(self, key, make):
        img = self.cache.get(key)
        if img is None:
            if len(self.cache) > 4000:
                self.cache.clear()
            img = self.cache[key] = make()
        return img

    def disc(self, surf, x, y, r, color, alpha=255):
        ix, iy = math.floor(x), math.floor(y)
        fx, fy = round((x - ix) * SUB), round((y - iy) * SUB)
        rq = round(r * SUB)
        size = 2 * (rq // SUB + 2)

        def make():
            big = pygame.Surface((size * SUB, size * SUB), pygame.SRCALPHA)
            c = (size // 2) * SUB
            pygame.draw.circle(big, (*color, 255), (c + fx, c + fy), max(1, rq))
            return pygame.transform.smoothscale(big, (size, size))
        img = self._put(("d", rq, tuple(color), fx, fy, size), make)
        if alpha < 255:
            img = img.copy()
            img.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
        surf.blit(img, (ix - size // 2, iy - size // 2))

    def sprite(self, surf, img, x, y):
        """Спрайт с центром в (x, y), сдвинутый на дробную часть пикселя."""
        w, h = img.get_size()
        ix, iy = math.floor(x - w / 2), math.floor(y - h / 2)
        fx, fy = round((x - w / 2 - ix) * SUB), round((y - h / 2 - iy) * SUB)

        def make():
            big = pygame.transform.smoothscale(img, (w * SUB, h * SUB))
            pad = pygame.Surface(((w + 1) * SUB, (h + 1) * SUB), pygame.SRCALPHA)
            pad.blit(big, (fx, fy))
            return pygame.transform.smoothscale(pad, (w + 1, h + 1))
        surf.blit(self._put(("s", id(img), fx, fy), make), (ix, iy))


def main() -> None:
    ap = argparse.ArgumentParser(description="Демо вращающихся поясов секторов")
    ap.add_argument("--size", default="1600x900")
    ap.add_argument("--open", action="store_true", help="открыть все сектора")
    ap.add_argument("--seed", type=int, default=466564)
    ap.add_argument("--record", help="записать видео (mp4, нужен ffmpeg)")
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--fps", type=int, default=30)
    args = ap.parse_args()
    w, h = (int(v) for v in args.size.lower().split("x"))

    from game.app import App
    from game.render import Renderer
    save = os.path.join(tempfile.mkdtemp(), "demo_save.json")
    app = App(seed=args.seed, fullscreen=False, size=(w, h), save_path=save, load_save=False)
    home = app.systems["home"]
    if args.open:
        for sec in home.sectors.values():
            sec.explored = True
    rot = RingRotator(home, app.fleet)
    start_open = {id(sec) for sec in home.sectors.values() if sec.explored}
    revealed_at = {id(sec): -1e9 for sec in home.sectors.values()}   # когда открыли (для проявления)
    app.show_grid = False                       # сетку игры не рисуем — свою, повёрнутую, ниже
    grid = [False]
    cam = app.camera
    cam.show_all()
    cam.zoom = cam.target_zoom = cam.fit_zoom * 1.2
    cam.center_x = cam.center_y = 0.0
    cam._fly_target = None
    pygame.display.set_caption("Hades' Star — вращающиеся пояса (демо)")

    painter = SubpixelPainter()
    clock_t = [0.0]

    def reveal(sector) -> float:
        if not sector.explored:
            return 0.0
        return max(0.0, min(1.0, (clock_t[0] - revealed_at[id(sector)]) / REVEAL_TIME))

    # --- подменяем отрисовку мира на «дробно-пиксельную», без тумана и без старой сетки ---
    r_inst = app.renderer

    def draw_planets(surf, system, cam_, hovered):
        for p in system.planets:
            k = reveal(system.sectors[p.sector])
            if k > 0:
                sx, sy = cam_.world_to_screen(p.x, p.y)
                painter.disc(surf, sx, sy, max(1.5, p.radius * cam_.zoom), p.color, int(255 * k))

    def draw_asteroids(surf, system, cam_, hovered):
        for a in system.asteroids:
            k = reveal(system.sectors[a.sector])
            if k > 0:
                sx, sy = cam_.world_to_screen(a.x, a.y)
                painter.disc(surf, sx, sy, max(0.9, a.radius * cam_.zoom), config.ASTEROID_COLOR, int(255 * k))

    r_inst._draw_planets = draw_planets
    r_inst._draw_asteroids = draw_asteroids
    r_inst._draw_fog = lambda *a, **kw: None          # закрытые сектора прозрачные
    assert isinstance(r_inst, Renderer)

    def draw_ships_and_overlay(surf, cam_, system, fleet, hovered=None, time_s=0.0, scale=1.0):
        sv = app.ship_view
        for s in fleet.in_system(system.kind):
            sx, sy = cam_.world_to_screen(s.x, s.y)
            img = sv.sprite(s.type, sv.length_px(s.type, cam_.zoom), s.angle)
            painter.sprite(surf, img, sx, sy)
        if grid[0]:
            for sec in system.sectors.values():
                pts = [cam_.world_to_screen(x, y) for x, y in rot.corners(sec)]
                pygame.draw.aalines(surf, config.HEX_OUTLINE, True, pts)
        _legend(surf, app.ui, app.ui.scale(surf.get_size()))
    app.ship_view.draw = draw_ships_and_overlay

    frames_dir = tempfile.mkdtemp() if args.record else None
    clock = pygame.time.Clock()
    t, frame, paused, running = 0.0, 0, False, True
    far = (-10000, -10000)          # «мышь» вне окна: без подсветки
    press = None
    while running:
        dt = 1.0 / args.fps if args.record else min(clock.tick(60) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                running = False
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_SPACE:
                paused = not paused
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_o:
                opened = not all(s.explored for s in home.sectors.values())
                for sec in home.sectors.values():
                    was = sec.explored
                    sec.explored = opened or id(sec) in start_open
                    if sec.explored and not was:
                        revealed_at[id(sec)] = clock_t[0]
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_g:
                grid[0] = not grid[0]
            elif e.type == pygame.MOUSEWHEEL:
                cam.zoom_at(pygame.mouse.get_pos(), getattr(e, "precise_y", 0.0) or e.y)
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 2, 3):
                cam.begin_drag(e.pos)
                press = e.pos
            elif e.type == pygame.MOUSEBUTTONUP and e.button in (1, 2, 3):
                cam.end_drag()
                if e.button == 1 and press and math.hypot(e.pos[0] - press[0], e.pos[1] - press[1]) < 5:
                    sec = rot.sector_at(*cam.screen_to_world(*e.pos))
                    if sec is not None and not sec.explored:
                        sec.explored = True
                        revealed_at[id(sec)] = clock_t[0]
                press = None
            elif e.type == pygame.MOUSEMOTION and cam.dragging:
                cam.drag_to(e.pos)
        if not paused:
            t += dt
        clock_t[0] = t
        if args.record and not args.open:
            # в записи «как в начале игры» сектора открываются по одному
            closed = [s for s in home.sectors.values() if not s.explored]
            if closed and t > 4.0 and int((t - 4.0) / 1.2) > int((t - 4.0 - dt) / 1.2):
                sec = min(closed, key=lambda s: (s.ring, s.hex.q, s.hex.r))
                sec.explored = True
                revealed_at[id(sec)] = t
        rot.apply(t)
        cam.update(dt)
        app.time_s += dt
        app.draw(far)
        pygame.display.flip()
        if frames_dir:
            from PIL import Image
            g = app.gpu
            if g is not None:
                img = Image.frombytes("RGB", g.size, g.read_pixels()).transpose(Image.FLIP_TOP_BOTTOM)
            else:
                img = Image.frombytes("RGB", app.screen.get_size(), pygame.image.tobytes(app.screen, "RGB"))
            img.save(os.path.join(frames_dir, f"f_{frame:05d}.png"))
            frame += 1
            if t >= args.seconds:
                running = False
    pygame.quit()

    if frames_dir:
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(args.fps),
                            "-i", os.path.join(frames_dir, "f_%05d.png"), "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", args.record], check=True)
            print("видео:", args.record)
        else:
            print("ffmpeg не найден, кадры лежат здесь:", frames_dir)


def _legend(surf, ui, scale: float) -> None:
    """Слева внизу: скорость поясов."""
    s = scale
    x0, y0 = round(20 * s), surf.get_height() - round(20 * s)
    lh = round(28 * s)
    y = y0 - lh * len(RING_PERIODS)
    for k, period in sorted(RING_PERIODS.items()):
        ui.text(surf, f"Пояс {k}  ↻  {period:g} с / сектор", 19 * s, (190, 196, 206), (x0, y + lh / 2), "midleft")
        y += lh


if __name__ == "__main__":
    main()
