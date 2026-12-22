"""Демо: система чёрной дыры отдельно от игры (крупно, с кинематографичной виньеткой).

В игре чёрная дыра — тип звезды "black" (клавиша V). Рендер — game/blackhole.py,
все настройки вида — config.BLACK_HOLE (размер дыры, наклон диска, туманность, вспышки, джеты).

Управление: колёсико — зум к курсору, тянуть мышью — сдвиг, G — сетка, J — джеты,
Пробел — пауза, Home/0 — вся система, Esc — выход.

Запуск (из папки проекта):
    py tools\\black_hole_demo.py                    # в окне 1600x900
    py tools\\black_hole_demo.py --fullscreen
    py tools\\black_hole_demo.py --scale 0.75       # слабая видеокарта: считать в 75% разрешения
    py tools\\black_hole_demo.py --record bh.mp4    # видео с пролётом камеры (нужен ffmpeg)
    py tools\\black_hole_demo.py --shot bh.png      # один кадр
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



def system_radius() -> float:
    from game.hexgrid import HexLayout
    from game.starsystem import _make_sectors
    layout = HexLayout(config.HEX_SIZE)
    rings = config.STAR_TYPES["black"]["rings"]
    return max(math.hypot(x, y) for h in _make_sectors(layout, rings) for x, y in layout.corners(h))


def _camera_path(cam, t: float, total: float) -> None:
    """Пролёт для записи: вся система → медленное приближение к дыре."""
    k = min(1.0, max(0.0, t / total))
    e = k * k * (3 - 2 * k)
    z = cam.fit_zoom * math.exp(math.log(1.0) * (1 - e) + math.log(16.0) * e)
    cam.zoom = cam.target_zoom = z
    cam.center_x = 0.0
    cam.center_y = 0.0


def main() -> None:
    ap = argparse.ArgumentParser(description="Демо чёрной дыры")
    ap.add_argument("--size", default="1600x900", help="размер окна, например 1920x1080")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--scale", type=float, default=1.0, help="доля разрешения для расчёта (0.5–1)")
    ap.add_argument("--record", help="записать видео пролёта (mp4, нужен ffmpeg)")
    ap.add_argument("--seconds", type=float, default=14.0, help="длина видео")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--shot", help="сохранить один кадр в PNG и выйти")
    ap.add_argument("--shot-time", type=float, default=12.0, help="момент времени для кадра, с")
    ap.add_argument("--shot-zoom", type=float, default=9.0, help="масштаб кадра (1 — вся система)")
    args = ap.parse_args()
    w, h = (int(v) for v in args.size.lower().split("x"))

    config.ZOOM_MAX_FACTOR = 60.0          # в демо можно подлететь к самой дыре
    from game.blackhole import BlackHoleRenderer
    from game.camera import Camera
    from game.gpu import GPUDisplay

    pygame.display.init()
    pygame.display.set_caption("Hades' Star — чёрная дыра (демо)")
    display = GPUDisplay()
    size = display.open((w, h), args.fullscreen)
    sys_r = system_radius()
    cam = Camera(size, sys_r)
    bh = BlackHoleRenderer(display.ctx, size, args.scale)
    P = config.BLACK_HOLE

    if args.shot:
        cam.zoom = cam.target_zoom = cam.fit_zoom * args.shot_zoom
        cam.center_x, cam.center_y = 0.0, 0.0
        bh.render(cam, args.shot_time, sys_r, grid=True, jets=P["jets"], cinematic=True)
        from PIL import Image
        data = display.ctx.screen.read(components=3)
        Image.frombytes("RGB", size, data).transpose(Image.FLIP_TOP_BOTTOM).save(args.shot)
        print("кадр:", args.shot)
        return

    frames_dir = tempfile.mkdtemp() if args.record else None
    clock = pygame.time.Clock()
    t, frame = 0.0, 0
    grid, jets, paused, running = True, P["jets"], False, True
    while running:
        dt = 1.0 / args.fps if args.record else min(clock.tick(60) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_ESCAPE:
                    running = False
                elif e.key == pygame.K_g:
                    grid = not grid
                elif e.key == pygame.K_j:
                    jets = not jets
                elif e.key == pygame.K_SPACE:
                    paused = not paused
                elif e.key in (pygame.K_HOME, pygame.K_0):
                    cam.show_all()
            elif e.type == pygame.MOUSEWHEEL:
                cam.zoom_at(pygame.mouse.get_pos(), getattr(e, "precise_y", 0.0) or e.y)
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 2, 3):
                cam.begin_drag(e.pos)
            elif e.type == pygame.MOUSEBUTTONUP and e.button in (1, 2, 3):
                cam.end_drag()
            elif e.type == pygame.MOUSEMOTION and cam.dragging:
                cam.drag_to(e.pos)
            elif e.type in (pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED):
                size = pygame.display.get_window_size()
                display.resize(size)
                cam.resize(size)
                bh.resize(size)
        if args.record:
            _camera_path(cam, t, args.seconds)
        else:
            cam.update(dt)
        if not paused:
            t += dt
        bh.render(cam, t, sys_r, grid=grid, jets=jets, cinematic=True)
        pygame.display.flip()
        if frames_dir:
            from PIL import Image
            data = display.ctx.screen.read(components=3)
            Image.frombytes("RGB", size, data).transpose(Image.FLIP_TOP_BOTTOM).save(
                os.path.join(frames_dir, f"f_{frame:05d}.png"))
            frame += 1
            if t >= args.seconds:
                running = False
    pygame.quit()

    if frames_dir:
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(args.fps),
                            "-i", os.path.join(frames_dir, "f_%05d.png"), "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", args.record], check=True)
            print("видео:", args.record)
        else:
            print("ffmpeg не найден, кадры лежат здесь:", frames_dir)


if __name__ == "__main__":
    main()
