"""Демо: белая звезда становится сверхновой.

Запускает настоящую систему белой звезды из игры (скин «Туманность») и проигрывает
поверх неё взрыв. Отдельный файл — к игре пока не подключён.

Фазы (секунды относительно взрыва, T):
  T < 0         звезда пульсирует, корона разгорается, пульс учащается
  T = 0         резкая белая вспышка (мягкий размытый свет); система исчезает
  0 … ~7        свечение медленно затихает
  дальше        пустой космос

Запуск (из папки проекта):
    py tools\\supernova_demo.py                 # в окне; Пробел — заново, Esc — выход
    py tools\\supernova_demo.py --record sn.mp4 # записать видео (нужен ffmpeg в PATH)
    py tools\\supernova_demo.py --level 1        # слабый взрыв (1 уровень); по умолчанию — 10
"""
from __future__ import annotations

import argparse
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pygame  # noqa: E402

from game import config  # noqa: E402

from game.supernova import AFTER, COLLAPSE, Supernova, gone_at, hyper_for, pre_time  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Демо сверхновой")
    ap.add_argument("--record", help="записать видео в файл (mp4, нужен ffmpeg)")
    ap.add_argument("--size", default="1280x720", help="размер окна, например 1600x900")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--level", type=int, default=10, help="уровень белой звезды 1..10 (сила взрыва)")
    args = ap.parse_args()
    w, h = (int(v) for v in args.size.lower().split("x"))

    config.SHOW_PLAYER_HUD = False   # в демо только сцена, без интерфейса
    from game.app import App
    save = os.path.join(tempfile.mkdtemp(), "demo_save.json")
    app = App(fullscreen=False, size=(w, h), save_path=save, load_save=False)
    if app.gpu is None:
        sys.exit("Нужен OpenGL (moderngl): демо работает только со скином «Туманность».")
    app.spawn_white_star(seed=7, level=args.level)      # БЗ для демо (в игре её находит сканер)
    app.go_to("white", instant=True)
    keys = [s.key for s in app.skins.skins]
    app.skins.index = keys.index("nebula")
    sn = Supernova(app.gpu)
    after = AFTER + (3.0 if hyper_for(app.system) else 0.0)   # гиперновую смотрим чуть дольше
    cam = app.camera
    base_center = (cam.center_x, cam.center_y)
    base_zoom = cam.zoom
    rng = random.Random(1)

    frames_dir = tempfile.mkdtemp() if args.record else None
    clock = pygame.time.Clock()
    t = -pre_time(app.system)
    frame = 0
    running = True
    pygame.mouse.get_focused = lambda: False      # без подсветки секторов под курсором
    while running:
        dt = 1.0 / args.fps if args.record else min(clock.tick(60) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                running = False
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_SPACE:
                t = -pre_time(app.system)
        tf = t - COLLAPSE

        # камера: тряска после вспышки и лёгкое отдаление — оболочка шире системы
        shake = 0.0
        cam.center_x = base_center[0] + rng.uniform(-shake, shake) / cam.zoom
        cam.center_y = base_center[1] + rng.uniform(-shake, shake) / cam.zoom
        cam.zoom = base_zoom
        cam.target_zoom = cam.zoom
        app.time_s += dt

        g = app.gpu
        if tf < gone_at(app.system):
            app.draw()                       # обычная система белой звезды
        else:
            g.clear()                        # системы больше нет — только космос
            g.draw_starfield(app.renderer.starfield, cam)
        sn.draw(cam, app.system, t)
        pygame.display.flip()

        if frames_dir:
            from PIL import Image
            Image.frombytes("RGB", g.size, g.read_pixels()).transpose(Image.FLIP_TOP_BOTTOM).save(
                os.path.join(frames_dir, f"f_{frame:05d}.png"))
            frame += 1
            if tf > after:
                running = False
        t += dt
        if not args.record and tf > after:
            t = -pre_time(app.system)                    # по кругу
    pygame.quit()

    if frames_dir:
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(args.fps),
                            "-i", os.path.join(frames_dir, "f_%05d.png"), "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", args.record],
                           check=True)
            print("видео:", args.record)
        else:
            print("ffmpeg не найден, кадры лежат здесь:", frames_dir)


if __name__ == "__main__":
    main()
