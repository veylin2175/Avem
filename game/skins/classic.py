"""Классический скин: звезда — круг со свечением, без туманности. Работает везде."""
from __future__ import annotations

import math

import pygame
import pygame.gfxdraw

from .. import config
from .base import Skin

GLOW_SCALE = 2.6   # радиус свечения относительно радиуса звезды


class ClassicSkin(Skin):
    key = "classic"
    title = "Классика"
    needs_gpu = False

    def draw_overlay(self, renderer, surf, system, cam, time_s: float) -> None:
        star = system.star
        spec = config.STAR_TYPES.get(system.kind, {})
        if "halo_size" in spec:
            self._halo(surf, system, cam, spec)
        w, h = surf.get_size()
        sx, sy = cam.world_to_screen(star.x, star.y)
        r = star.radius * cam.zoom
        glow_r = r * GLOW_SCALE
        if sx + glow_r < 0 or sx - glow_r > w or sy + glow_r < 0 or sy - glow_r > h:
            return
        renderer.blit_glow(surf, star.glow_color, sx, sy, glow_r)
        renderer.circle(surf, sx, sy, r, star.color)

    @staticmethod
    def _halo(surf, system, cam, spec) -> None:
        """Упрощённая кольцевая туманность: несколько вложенных эллипсов."""
        outer = system.radius * spec["halo_size"]
        tilt = math.cos(math.radians(spec.get("halo_inclination", 65.0)))
        angle = math.radians(spec.get("halo_angle", -38.0))
        ca, sa = math.cos(angle), math.sin(angle)
        color = spec["glow"]
        for frac, shade in ((1.0, 0.45), (0.9, 0.6), (0.79, 0.7), (0.72, 0.8), (0.64, 1.0)):
            rad = outer * frac
            pts = []
            for i in range(96):
                a = 2 * math.pi * i / 96
                x, y = rad * math.cos(a), rad * math.sin(a) * tilt
                pts.append(cam.world_to_screen(system.star.x + ca * x - sa * y,
                                               system.star.y + sa * x + ca * y))
            pygame.draw.aalines(surf, tuple(int(c * shade) for c in color), True, pts)
