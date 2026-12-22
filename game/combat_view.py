"""Вид боя: снаряды, попадания, взрывы, тонкие полосы HP над кораблями, красное свечение
кораблей Abaddon, радиус оружия выделенного. Рисует поверх кораблей (pygame)."""
from __future__ import annotations

import json
import math
import os
import random

import pygame

from . import config
from .combat import range_of

GLOW_CACHE: dict = {}


def _glow_sprite(r: int, color) -> pygame.Surface:
    """Мягкое круглое свечение радиуса r (ядро — почти белое)."""
    key = (r, tuple(color))
    img = GLOW_CACHE.get(key)
    if img is None:
        size = r * 2 + 2
        img = pygame.Surface((size, size), pygame.SRCALPHA)
        for i in range(r, 0, -1):
            t = (i - 1) / r                                  # 0 в центре → почти 1 у края
            a = int(255 * (1 - t) ** 1.6)
            c = tuple(min(255, int(ch + (255 - ch) * (1 - t) ** 3 * 0.5)) for ch in color)
            pygame.draw.circle(img, (*c, a), (r + 1, r + 1), i)
        if len(GLOW_CACHE) > 300:
            GLOW_CACHE.clear()
        GLOW_CACHE[key] = img
    return img


def _glow(surf, x, y, r, color) -> None:
    r = max(1, int(round(r)))
    img = _glow_sprite(r, color)
    surf.blit(img, (round(x - r - 1), round(y - r - 1)))


def _load_meta(sprite: str) -> dict:
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "ships",
                        sprite[:-4] + ".json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"size": [256, 384], "engines": [], "glows": []}


class CombatView:
    def __init__(self) -> None:
        self.shots: list[dict] = []
        self.blasts: list[dict] = []
        self.meta = {k: _load_meta(v["sprite"]) for k, v in config.ENEMY_TYPES.items()}
        self.rng = random.Random(5)

    # --- события боя -------------------------------------------------------------------------
    def shot(self, side: str, shooter, target) -> None:
        d = math.hypot(target.x - shooter.x, target.y - shooter.y)
        dur = max(0.22, min(0.6, d / config.SHOT_SPEED))
        self.shots.append(dict(side=side, x0=shooter.x, y0=shooter.y, src=shooter, tgt=target, t=0.0, dur=dur,
                               spread=self.rng.uniform(-1.5, 1.5)))

    def blast(self, x: float, y: float, size: float, color, kind: str = "hit") -> None:
        dur = 0.35 if kind == "hit" else 1.3
        sparks = [] if kind == "hit" else [(self.rng.uniform(0, math.tau), self.rng.uniform(0.4, 1.0))
                                          for _ in range(14)]
        self.blasts.append(dict(x=x, y=y, size=size, color=color, t=0.0, dur=dur, kind=kind, sparks=sparks))

    def update(self, dt: float) -> None:
        done = []
        for s in self.shots:
            s["t"] += dt
            if s["t"] >= s["dur"]:
                done.append(s)
                tgt = s["tgt"]
                self.blast(tgt.x, tgt.y, 3.0, config.SHOT_COLORS[s["side"]], "hit")
        self.shots = [s for s in self.shots if s not in done]
        for b in self.blasts:
            b["t"] += dt
        self.blasts = [b for b in self.blasts if b["t"] < b["dur"]]

    def clear(self) -> None:
        self.shots.clear()
        self.blasts.clear()

    # --- кадр --------------------------------------------------------------------------------
    def draw(self, surf, cam, system, fleet, force, ship_view, scale: float = 1.0, sprites: bool = True,
             hovered_enemy=None) -> None:
        kind = system.kind
        enemies = force.in_system(kind)
        w, h = surf.get_size()
        z = cam.zoom
        # радиус оружия выделенного (пунктир)
        sel_ship = fleet.selected_ship
        sel_enemy = force.selected_enemy
        for obj, side in ((sel_ship, "player"), (sel_enemy, "abaddon")):
            if obj is None or getattr(obj, "system", kind) != kind:
                continue
            rr = range_of(obj.modules) * z
            if rr < 6:
                continue
            sx, sy = cam.world_to_screen(obj.x, obj.y)
            col = config.SHOT_COLORS[side]
            n = max(24, int(rr / 5))
            for i in range(0, n, 2):
                a0, a1 = math.tau * i / n, math.tau * (i + 1) / n
                pygame.draw.aaline(surf, col, (sx + rr * math.cos(a0), sy + rr * math.sin(a0)),
                                   (sx + rr * math.cos(a1), sy + rr * math.sin(a1)))
        # корабли Abaddon без видеокарты — спрайтами
        if sprites:
            from .ships_view import SUBPIXEL
            for e in enemies:
                sx, sy = cam.world_to_screen(e.x, e.y)
                ln = ship_view.length_px(e.type, z)
                img = ship_view.sprite(e.type, ln, e.angle)
                SUBPIXEL.sprite(surf, img, sx, sy)
        # обводка выделенного / под курсором врага
        for e in enemies:
            if e is sel_enemy or e is hovered_enemy:
                ln = ship_view.length_px(e.type, z)
                sx, sy = cam.world_to_screen(e.x, e.y)
                col = (255, 90, 70) if e is sel_enemy else (150, 90, 86)
                gap, wd = config.SHIP_SELECT_OUTLINE if e is sel_enemy else config.SHIP_HOVER_OUTLINE
                ring = ship_view.outline(e.type, ln, e.angle, col, gap, wd)
                from .ships_view import SUBPIXEL
                SUBPIXEL.sprite(surf, ring, sx, sy)
        # красное свечение Abaddon: прорези, огни
        for e in enemies:
            meta = self.meta.get(e.type)
            if not meta:
                continue
            ln = ship_view.length_px(e.type, z)
            sx, sy = cam.world_to_screen(e.x, e.y)
            if not (-ln < sx < w + ln and -ln < sy < h + ln):
                continue
            ar = meta["size"][0] / meta["size"][1]
            a = math.radians(e.angle)
            ca, sa = math.cos(a), math.sin(a)

            def to_screen(u, v):
                lx, ly = (u - 0.5) * ln * ar, (v - 0.5) * ln
                return sx + lx * ca - ly * sa, sy + lx * sa + ly * ca
            for g in meta["glows"]:
                col = tuple(g["color"])
                if g["kind"] == "dot":
                    px, py = to_screen(g["x"], g["y"])
                    _glow(surf, px, py, max(1.5, g["r"] * ln * 2.2), col)
                else:
                    pts = [to_screen(u, v) for u, v in g["pts"]]
                    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                        seg = math.hypot(x1 - x0, y1 - y0)
                        n = max(1, int(seg / 2.5))
                        rad = max(1.6, g["w"] * ln * 2.2)
                        for k in range(n + 1):
                            t = k / n
                            _glow(surf, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, rad, col)
        # снаряды
        for s in self.shots:
            tgt = s["tgt"]
            t = min(1.0, s["t"] / s["dur"])
            x0, y0 = s["x0"], s["y0"]
            x = x0 + (tgt.x - x0) * t
            y = y0 + (tgt.y - y0) * t
            tail = max(0.0, t - 0.28)
            xt, yt = x0 + (tgt.x - x0) * tail, y0 + (tgt.y - y0) * tail
            p1, p0 = cam.world_to_screen(x, y), cam.world_to_screen(xt, yt)
            col = config.SHOT_COLORS[s["side"]]
            wd = max(2, round(3.0 * scale))
            pygame.draw.line(surf, (10, 14, 22), p0, p1, wd + 3)              # тёмная обводка — видно и на светлом
            pygame.draw.line(surf, col, p0, p1, wd)
            pygame.draw.aaline(surf, (255, 250, 245), p0, p1)
            _glow(surf, p1[0], p1[1], 8 * scale, col)
            if s["t"] < 0.08:                                  # вспышка у ствола
                mx, my = cam.world_to_screen(s["src"].x, s["src"].y)
                _glow(surf, mx, my, 7 * scale, col)
        # попадания и взрывы
        for b in self.blasts:
            t = b["t"] / b["dur"]
            sx, sy = cam.world_to_screen(b["x"], b["y"])
            col = b["color"]
            if b["kind"] == "hit":
                _glow(surf, sx, sy, (3 + 6 * t) * scale + b["size"] * z * 0.3, col)
                continue
            r = b["size"] * z * (0.3 + 1.4 * t ** 0.5)
            fade = 1 - t
            if t < 0.25:
                _glow(surf, sx, sy, r * 1.4 + 10 * scale, (255, 230, 200))
            _glow(surf, sx, sy, r, col)
            ring = pygame.Surface((int(r * 2.6) + 4, int(r * 2.6) + 4), pygame.SRCALPHA)
            c = ring.get_width() / 2
            pygame.draw.circle(ring, (*col, int(200 * fade)), (c, c), r * 1.25, max(1, round(2 * scale)))
            surf.blit(ring, (sx - c, sy - c))
            for ang, sp in b["sparks"]:
                d = r * 1.6 * sp * t ** 0.6
                _glow(surf, sx + math.cos(ang) * d, sy + math.sin(ang) * d, max(1.5, 3 * scale * fade), col)
        # полосы HP над линкорами и Abaddon
        bars = [(s, "player") for s in fleet.in_system(kind) if s.hp is not None and s.max_hp]
        bars += [(e, "abaddon") for e in enemies]
        for obj, side in bars:
            ln = ship_view.length_px(obj.type, z)
            sx, sy = cam.world_to_screen(obj.x, obj.y)
            if not (-ln < sx < w + ln and -ln < sy < h + ln):
                continue
            bw = max(18, ln * 0.9)
            bh = max(2, round(3 * scale))
            rect = pygame.Rect(0, 0, round(bw), bh)
            rect.midbottom = (round(sx), round(sy - ln * 0.5 - 3 * scale))
            frac = max(0.0, min(1.0, obj.hp / max(1.0, obj.max_hp)))
            pygame.draw.rect(surf, (12, 14, 18), rect.inflate(2, 2))
            fill = rect.copy()
            fill.width = max(0, round(rect.width * frac))
            pygame.draw.rect(surf, config.HP_BAR_COLORS[side], fill)
