"""Запечь спрайт Abaddon Harbinger (вариант «Наконечник» из tools/abaddon_concepts.py) в
assets/ships/abaddon_harbinger.png (тона для шейдера кораблей) и abaddon_harbinger.json
(сопла и точки/линии красного свечения в долях спрайта — их рисует игра поверх корпуса).

Запуск:  py tools\\bake_harbinger.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from abaddon_concepts import arrowhead  # noqa: E402


def main() -> None:
    pygame.init()
    s = arrowhead()
    rgba = s.render()
    h, w = rgba.shape[:2]
    surf = pygame.image.frombuffer(rgba.tobytes(), (w, h), "RGBA")
    out = os.path.join(ROOT, "assets", "ships", "abaddon_harbinger.png")
    pygame.image.save(surf, out)
    glows = []
    for g in s.glows:                                  # в доли спрайта: x 0..1 слева, y 0..1 сверху
        if g[0] == "dot":
            _, x, y, r, col = g
            glows.append({"kind": "dot", "x": 0.5 + x / s.w, "y": y / s.h, "r": r / s.h, "color": list(col)})
        else:
            _, pts, wd, col = g
            glows.append({"kind": "line", "pts": [[0.5 + x / s.w, y / s.h] for x, y in pts], "w": wd / s.h,
                          "color": list(col)})
    meta = {"size": [w, h], "engines": [list(e) for e in s.engines_norm()], "glows": glows}
    with open(out[:-4] + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)
    print(out, (w, h), len(glows), "glows")


if __name__ == "__main__":
    main()
