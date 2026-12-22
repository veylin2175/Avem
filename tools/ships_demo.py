"""Демо: корабли на видеокарте в стиле оригинальных спрайтов (game/ships_gl.py) — 2.5D,
один цвет, различие только тонами; объём от света звезды, свечение сопел.

Сверху — палитра «сталь», снизу — «лёд» (как исходные голубые спрайты). Слева в каждом ряду —
исходные спрайты для сравнения, справа внизу — те же корабли в игровых размерах.

Управление: Пробел — тяга (стоит / летит), L — звезда стоит / ходит по кругу,
R — объём вкл/выкл (сравнить с плоским), Esc — выход.

Запуск (из папки проекта):
    py tools\\ships_demo.py
    py tools\\ships_demo.py --shot ships.png
    py tools\\ships_demo.py --record ships.mp4 --seconds 12
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import pygame  # noqa: E402

from game import config  # noqa: E402
from game.ships_gl import ShipRenderer  # noqa: E402

KINDS = ("battleship", "transport", "miner")
SPRITE_DIR = os.path.join(ROOT, "assets", "ships")


def main() -> None:
    ap = argparse.ArgumentParser(description="Демо кораблей на видеокарте")
    ap.add_argument("--size", default="1600x900")
    ap.add_argument("--shot", help="сохранить кадр в PNG и выйти")
    ap.add_argument("--record", help="записать видео (mp4, нужен ffmpeg)")
    ap.add_argument("--seconds", type=float, default=12.0)
    ap.add_argument("--time", type=float, default=3.0, help="момент времени для --shot")
    ap.add_argument("--old", action="store_true", help="исходные спрайты вместо новых кораблей")
    args = ap.parse_args()

    from types import SimpleNamespace
    from game.gpu import GPUDisplay
    from game.render import Starfield
    from planets_demo import Recorder, _save
    pygame.display.init()
    pygame.display.set_caption("Avem — корабли (демо)")
    display = GPUDisplay()
    w, h = (int(v) for v in args.size.lower().split("x"))
    size = display.open((w, h), False)
    w, h = size
    files = {k: config.SHIP_TYPES[k]["sprite"] for k in KINDS}
    if args.old:
        sprites = files
    else:
        from ship_gen import FINAL                      # новые корабли (tools/ship_gen.py)
        sprites = {}
        for k in KINDS:
            ship = FINAL[k]()
            sprites[k] = (ship.render(), ship.engines_norm())
    rows = [ShipRenderer(display.ctx, SPRITE_DIR, sprites, palette="steel"),
            ShipRenderer(display.ctx, SPRITE_DIR, sprites, palette="ice")]
    star = Starfield()
    cam = SimpleNamespace(center_x=0.0, center_y=0.0, zoom=1.0)
    pygame.font.init()
    font_path = os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf")
    try:
        font, small = pygame.font.Font(font_path, 20), pygame.font.Font(font_path, 15)
    except (OSError, FileNotFoundError):
        font, small = pygame.font.Font(None, 24), pygame.font.Font(None, 18)
    flat = {k: pygame.image.load(os.path.join(SPRITE_DIR, files[k])) for k in KINDS}
    rel = {k: flat[k].get_height() / flat["battleship"].get_height() for k in KINDS}   # как в игре

    row_y = (h * 0.3, h * 0.74)
    big = h * 0.34
    xs = (w * 0.36, w * 0.53, w * 0.68)
    small_sizes = (26, 44)

    def overlay(light_pos):
        black = pygame.Surface(size, pygame.SRCALPHA)
        white = pygame.Surface(size, pygame.SRCALPHA)
        black.fill((0, 0, 0, 255))
        white.fill((255, 255, 255, 255))
        for surf in (black, white):
            title = "Ships — originals, 2.5D" if args.old else "Ships — new designs (demo), 2.5D, tones only"
            t = font.render(title, True, (210, 220, 235))
            surf.blit(t, t.get_rect(midtop=(w // 2, 14)))
            for ri, name in enumerate(("сталь", "лёд")):
                y = row_y[ri]
                lab = small.render(f"палитра «{name}»", True, (170, 176, 186))
                surf.blit(lab, (w * 0.03, y - big * 0.62))
                lab = small.render("прежние:", True, (130, 136, 146))
                surf.blit(lab, (w * 0.03, y - big * 0.62 + 22))
                x = w * 0.03
                for k in KINDS:
                    im = flat[k]
                    hh = round(big * 0.55 * rel[k])
                    ww = round(im.get_width() * hh / im.get_height())
                    surf.blit(pygame.transform.smoothscale(im, (ww, hh)), (x, y - hh / 2 + 10))
                    x += ww + 10
                lab = small.render("в игре:", True, (130, 136, 146))
                surf.blit(lab, (w * 0.8, y - big * 0.62 + 22))
            pygame.draw.circle(surf, (255, 236, 200), (round(light_pos[0]), round(light_pos[1])), 7)
        return black, white

    rec = Recorder(args.record)
    clock = pygame.time.Clock()
    t = args.time if args.shot else 0.0
    thrust_on, orbit = False, True
    thrust = 0.0
    while True:
        dt = 1 / 30 if rec.on else min(clock.tick(60) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                return
            if e.type == pygame.KEYDOWN and e.key == pygame.K_SPACE:
                thrust_on = not thrust_on
            if e.type == pygame.KEYDOWN and e.key == pygame.K_l:
                orbit = not orbit
            if e.type == pygame.KEYDOWN and e.key == pygame.K_r:
                for r in rows:
                    r.relief = 0.0 if r.relief > 0.5 else 1.0
        if not args.shot:
            t += dt
        if rec.on:
            thrust_on = (t % 8.0) > 4.0
        target = 1.0 if thrust_on else 0.0
        thrust += (target - thrust) * min(1.0, dt * 3.0)
        if args.shot:
            thrust = 0.0
        la = math.radians(215) + (t * 0.3 if orbit else 0.0)
        light_pos = (w * 0.55 + math.cos(la) * w * 0.5, h * 0.5 + math.sin(la) * h * 0.5)
        display.clear()
        display.draw_starfield(star, cam)
        display.draw_overlay(*overlay(light_pos))
        for ri, sr in enumerate(rows):
            y = row_y[ri]
            for i, k in enumerate(KINDS):
                items = []
                ang = math.radians(18) * math.sin(t * 0.3 + i * 1.7)
                x = xs[i]
                lig = math.atan2(light_pos[1] - y, light_pos[0] - x)
                items.append((x, y, big * rel[k], ang, lig, thrust, 0.0, i * 0.37))
                for j, L in enumerate(small_sizes):
                    sx = w * (0.82 + 0.05 * i)
                    sy = y - big * 0.2 + j * big * 0.45
                    lig2 = math.atan2(light_pos[1] - sy, light_pos[0] - sx)
                    items.append((sx, sy, L * rel[k] * 1.3, math.radians(config.SHIP_IDLE_ANGLE), lig2, thrust, 0.0, j))
                sr.draw(k, items, size, t)
        pygame.display.flip()
        if args.shot:
            _save(display, size, args.shot)
            return
        if rec.on:
            rec.frame(display, size)
            if t >= args.seconds:
                rec.finish()
                return


if __name__ == "__main__":
    main()
