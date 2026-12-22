"""Демо: процедурные планеты и астероиды (рисует видеокарта, без картинок).

Два режима:
  * галерея (по умолчанию) — все типы планет и астероиды крупно, с подписями;
  * система (--system) — домашняя (жёлтая) система с вращением поясов: планеты и астероиды
    освещены звездой (дневная и ночная сторона всегда «смотрят» на звезду), медленно вращаются.

Планеты — утверждённый состав домашней системы (config.HOME_PLANETS, 20 штук, одинаковый
при любом зерне). Шейдер — в игре: game/planets_gl.py (демо берёт его оттуда). У каждой
планеты свой вариант палитры и рисунка (от зерна). Астероиды — фиолетовые, светятся: из них
добывается водород.

Управление: Tab — галерея ↔ система, колёсико — зум, тянуть мышью — сдвиг (в системе),
Пробел — пауза, Esc — выход.

Запуск (из папки проекта):
    py tools\\planets_demo.py
    py tools\\planets_demo.py --system
    py tools\\planets_demo.py --shot planets.png [--system]
    py tools\\planets_demo.py --system --open --focus belt --zoom 20   (камера следит за планетой)
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pygame  # noqa: E402


from game.planets_gl import (  # noqa: E402  — шейдер и виды теперь живут в игре
    ASTEROID, BELT, BIOLUM, CRYSTAL, DESERT, FIRE, GAS, ICE, JUNGLE, KIND_TO_TYPE, MIRROR, MOLTEN,
    ROCKY, TERRAN, TOXIC, WATER, PlanetRenderer, seed01 as _seed)

# Галерея: (подпись, тип, относительный радиус, кольца, новый тип)
# Галерея — утверждённый состав домашней системы (config.HOME_PLANETS), 20 планет.
# (подпись, тип шейдера, относительный радиус, кольца, новая)
GALLERY = [
    [("Small Desert", DESERT, 0.62, False, False), ("Large Desert", DESERT, 0.95, False, False),
     ("Small Fire", FIRE, 0.62, False, False), ("Large Fire", FIRE, 0.95, False, False),
     ("Molten", MOLTEN, 0.85, False, False), ("Toxic", TOXIC, 0.85, False, False),
     ("Small Rocky", ROCKY, 0.55, False, False)],
    [("Small Water", WATER, 0.68, False, False), ("Large Water", WATER, 1.0, False, False),
     ("Small Terran", TERRAN, 0.68, False, False), ("Large Terran", TERRAN, 1.0, False, False),
     ("Jungle", JUNGLE, 0.85, False, False), ("Bioluminescent", BIOLUM, 0.85, False, False),
     ("Small Crystal", CRYSTAL, 0.6, False, False)],
    [("Gas Planet", GAS, 1.05, True, False), ("Large Gas", GAS, 1.35, True, False),
     ("Belt", BELT, 0.95, True, False), ("Mirror", MIRROR, 0.75, False, False),
     ("Small Ice", ICE, 0.6, False, False), ("Large Ice", ICE, 1.0, False, False)],
]

def run_gallery(args, display, size, shot=None):
    gal = GALLERY
    if getattr(args, "variants", None):           # --variants gas: 12 вариантов одного вида
        typ = FOCUS[args.variants]
        ring = typ == GAS
        gal = [[(f"#{r * 6 + c + 1}", typ, 1.0 if ring else 0.85, ring, False) for c in range(6)] for r in range(2)]
    from game.render import Starfield
    from types import SimpleNamespace
    pr = PlanetRenderer(display.ctx)
    star = Starfield()
    font_path = os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf")
    pygame.font.init()
    try:
        font = pygame.font.Font(font_path, 20)
        small = pygame.font.Font(font_path, 15)
    except (OSError, FileNotFoundError):
        font, small = pygame.font.Font(None, 24), pygame.font.Font(None, 18)
    w, h = size
    rows = len(gal) + 1
    cell_w, cell_h = w / 7, (h - 70) / rows
    base_r = min(cell_w, cell_h) * 0.3
    light = math.radians(200)                     # звезда слева
    cam = SimpleNamespace(center_x=0.0, center_y=0.0, zoom=1.0)

    def overlay():
        black = pygame.Surface(size, pygame.SRCALPHA)
        white = pygame.Surface(size, pygame.SRCALPHA)
        black.fill((0, 0, 0, 255))
        white.fill((255, 255, 255, 255))
        for surf in (black, white):
            t = font.render("Planets & Asteroids — procedural (light from the left)", True, (210, 220, 235))
            surf.blit(t, t.get_rect(midtop=(w // 2, 18)))
            for ri, row in enumerate(gal):
                for ci, (name, *_rest) in enumerate(row):
                    new = _rest[3]
                    cx, cy = (ci + 0.5 + (7 - len(row)) / 2) * cell_w, 70 + (ri + 0.5) * cell_h
                    img = small.render(name + ("  · new" if new else ""), True,
                                       (159, 229, 255) if new else (190, 196, 206))
                    surf.blit(img, img.get_rect(midtop=(cx, cy + cell_h * 0.36)))
            img = small.render("Asteroids", True, (190, 196, 206))
            surf.blit(img, img.get_rect(midtop=(w // 2, 70 + (rows - 0.5) * cell_h + cell_h * 0.36)))
        return black, white

    ov = overlay()
    clock = pygame.time.Clock()
    t, running = 0.0, True
    rec = Recorder(args.record)
    while running:
        dt = 1 / 30 if rec.on else min(clock.tick(60) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                return False
            if e.type == pygame.KEYDOWN and e.key == pygame.K_TAB:
                return True                         # → система
        t += dt if not shot else 0.0
        if shot:
            t = 12.0
        items = []
        for ri, row in enumerate(gal):
            for ci, (name, typ, rel, rings, new) in enumerate(row):
                cx, cy = (ci + 0.5 + (7 - len(row)) / 2) * cell_w, 70 + (ri + 0.5) * cell_h - cell_h * 0.08
                r = base_r * rel * (0.75 if rings else 1.0)
                sd = _seed(name)
                spin = t * (0.12 + 0.1 * sd)
                items.append((cx, cy, r, spin, typ, sd, light, math.radians(76) if rings else 0.0))
        # ряд астероидов
        rng = random.Random(3)
        for i in range(11):
            cx = (i + 0.5) * w / 11
            cy = 70 + (rows - 0.5) * cell_h - cell_h * 0.08 + rng.uniform(-14, 14)
            r = rng.uniform(base_r * 0.22, base_r * 0.55)
            items.append((cx, cy, r, t * rng.uniform(-0.6, 0.6) + i, ASTEROID, rng.random(), light, 0.0))
        display.clear()
        display.draw_starfield(star, cam)
        pr.draw(items, size, t)
        display.draw_overlay(*ov)
        pygame.display.flip()
        if shot:
            _save(display, size, shot)
            return False
        if rec.on:
            rec.frame(display, size)
            if t >= args.seconds:
                rec.finish()
                return False
    return True


class Recorder:
    def __init__(self, path):
        self.path, self.on, self.n = path, bool(path), 0
        self.dir = tempfile.mkdtemp() if path else None

    def frame(self, display, size):
        from PIL import Image
        Image.frombytes("RGB", size, display.read_pixels()).transpose(Image.FLIP_TOP_BOTTOM).save(
            os.path.join(self.dir, f"f_{self.n:05d}.png"))
        self.n += 1

    def finish(self):
        import shutil
        import subprocess
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "30", "-i",
                            os.path.join(self.dir, "f_%05d.png"), "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "20", "-pix_fmt", "yuv420p", self.path], check=True)
            print("видео:", self.path)
        else:
            print("ffmpeg не найден, кадры лежат здесь:", self.dir)


def _save(display, size, path):
    from PIL import Image
    Image.frombytes("RGB", size, display.read_pixels()).transpose(Image.FLIP_TOP_BOTTOM).save(path)
    print("кадр:", path)


FOCUS = {"molten": MOLTEN, "jungle": JUNGLE, "biolum": BIOLUM, "crystal": CRYSTAL, "mirror": MIRROR,
         "belt": BELT, "gas": GAS, "toxic": TOXIC, "ice": ICE, "water": WATER, "terran": TERRAN,
         "desert": DESERT, "fire": FIRE, "rocky": ROCKY}


def run_system(args, shot=None):
    """Домашняя система игры как есть (планеты рисует сама игра) + камера/запись для демо."""
    from game.app import App
    T = [0.0]
    import time as _time
    start = _time.time()
    App.now = staticmethod(lambda: start + T[0])
    save = os.path.join(tempfile.mkdtemp(), "demo_save.json")
    w, h = (int(v) for v in args.size.lower().split("x"))
    app = App(seed=args.seed, fullscreen=False, size=(w, h), save_path=save, load_save=False)
    if app.gpu is None:
        sys.exit("Нужен OpenGL (moderngl).")
    home = app.systems["home"]
    if args.open:
        for s in home.sectors.values():
            s.explored = True
    if app.bodies is None:
        sys.exit("Шейдер планет не собрался (см. сообщение выше).")
    # планеты и астероиды рисует сама игра (game/planets_gl.py)

    cam = app.camera
    cam.zoom = cam.target_zoom = cam.fit_zoom * args.zoom
    p0 = home.get_object(app.fleet.ships[0].at)
    cam.center_x, cam.center_y = (p0.x * 0.8, p0.y * 0.8) if args.zoom > 1.5 else (0.0, 0.0)
    cam._fly_target = None
    pygame.display.set_caption("Hades' Star — планеты (демо)")
    focus = None
    if args.focus:
        ft = FOCUS[args.focus]
        found = [q for q in home.planets if KIND_TO_TYPE.get(q.kind.name) == ft]
        focus = found[min(args.nth, len(found) - 1)] if found else None
    clock = pygame.time.Clock()
    paused, running = False, True
    rec = Recorder(args.record)
    for _ in range(240):                       # корабли сразу на своих местах
        app.update_ships(1 / 30)
    while running:
        dt = 1 / 30 if rec.on else min(clock.tick(60) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key in (pygame.K_ESCAPE, pygame.K_TAB)):
                running = False
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_SPACE:
                paused = not paused
            elif e.type == pygame.MOUSEWHEEL:
                cam.zoom_at(pygame.mouse.get_pos(), getattr(e, "precise_y", 0.0) or e.y)
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 2, 3):
                cam.begin_drag(e.pos)
            elif e.type == pygame.MOUSEBUTTONUP and e.button in (1, 2, 3):
                cam.end_drag()
            elif e.type == pygame.MOUSEMOTION and cam.dragging:
                cam.drag_to(e.pos)
        if shot:
            T[0] = 30.0
            app.time_s = 30.0
            for _ in range(120):
                app.update_ships(1 / 30)
            if args.focus:
                pass
            elif args.zoom > 1.5:               # кадр — на стартовую планету с кораблями
                cam.center_x, cam.center_y = p0.x, p0.y + 20.0
        elif not paused:
            T[0] += dt
            app.time_s += dt
        app.update_ships(dt)
        app.update_world(dt)
        if focus is not None:                   # камера следит за планетой нужного типа
            cam.center_x, cam.center_y = focus.x, focus.y
        cam.update(dt) if not shot else None
        app.draw((-9999, -9999))
        pygame.display.flip()
        if shot:
            _save(app.gpu, app.gpu.size, shot)
            return False
        if rec.on:
            rec.frame(app.gpu, app.gpu.size)
            if T[0] >= args.seconds:
                rec.finish()
                running = False
    pygame.quit()
    return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Демо процедурных планет и астероидов")
    ap.add_argument("--size", default="1600x900")
    ap.add_argument("--system", action="store_true", help="сразу открыть систему (а не галерею)")
    ap.add_argument("--open", action="store_true", help="в системе открыть все сектора")
    ap.add_argument("--zoom", type=float, default=1.0, help="масштаб в системе (1 — вся система)")
    ap.add_argument("--seed", type=int, default=466564)
    ap.add_argument("--shot", help="сохранить один кадр в PNG и выйти")
    ap.add_argument("--record", help="записать видео (mp4, нужен ffmpeg)")
    ap.add_argument("--seconds", type=float, default=12.0)
    ap.add_argument("--focus", choices=sorted(FOCUS), help="кадр: навести камеру на планету этого типа")
    ap.add_argument("--nth", type=int, default=0, help="какую по счёту из планет этого типа")
    ap.add_argument("--variants", choices=sorted(FOCUS), help="галерея: 12 вариантов одного вида")
    args = ap.parse_args()
    if args.system:
        run_system(args, args.shot)
        return
    from game.gpu import GPUDisplay
    pygame.display.init()
    pygame.display.set_caption("Hades' Star — планеты (демо)")
    display = GPUDisplay()
    w, h = (int(v) for v in args.size.lower().split("x"))
    size = display.open((w, h), False)
    to_system = run_gallery(args, display, size, args.shot)
    if to_system and not args.shot:
        pygame.display.quit()
        run_system(args)


if __name__ == "__main__":
    main()
