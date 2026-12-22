"""Математика шестиугольной сетки.

Используются осевые координаты (q, r) — см. классическое описание
https://www.redblobgames.com/grids/hexagons/ . Шестиугольники «лежат»
(flat-top): верхняя и нижняя грани горизонтальны.
Модуль не зависит от pygame, поэтому его легко тестировать.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

SQRT3 = math.sqrt(3.0)


@dataclass(frozen=True, slots=True)
class Hex:
    q: int
    r: int

    @property
    def s(self) -> int:
        return -self.q - self.r

    def __add__(self, other: "Hex") -> "Hex":
        return Hex(self.q + other.q, self.r + other.r)

    def scale(self, k: int) -> "Hex":
        return Hex(self.q * k, self.r * k)

    def neighbor(self, direction: int) -> "Hex":
        return self + DIRECTIONS[direction % 6]

    def distance(self, other: "Hex") -> int:
        dq, dr = self.q - other.q, self.r - other.r
        return (abs(dq) + abs(dr) + abs(dq + dr)) // 2


DIRECTIONS = (Hex(1, 0), Hex(1, -1), Hex(0, -1), Hex(-1, 0), Hex(-1, 1), Hex(0, 1))
ORIGIN = Hex(0, 0)


def hex_ring(center: Hex, radius: int) -> list[Hex]:
    """Все клетки ровно на расстоянии radius от center."""
    if radius == 0:
        return [center]
    cells = []
    h = center + DIRECTIONS[4].scale(radius)
    for direction in range(6):
        for _ in range(radius):
            cells.append(h)
            h = h.neighbor(direction)
    return cells


def hex_spiral(center: Hex, radius: int) -> list[Hex]:
    """Центр и все кольца до radius включительно (1 + 6 + 12 + ...)."""
    cells = []
    for k in range(radius + 1):
        cells.extend(hex_ring(center, k))
    return cells


def hex_round(qf: float, rf: float) -> Hex:
    """Округляет дробные осевые координаты до ближайшей клетки."""
    sf = -qf - rf
    q, r, s = round(qf), round(rf), round(sf)
    dq, dr, ds = abs(q - qf), abs(r - rf), abs(s - sf)
    if dq > dr and dq > ds:
        q = -r - s
    elif dr > ds:
        r = -q - s
    return Hex(int(q), int(r))


@dataclass(frozen=True)
class HexLayout:
    """Перевод между клетками сетки и мировыми координатами."""

    size: float  # радиус описанной окружности

    @property
    def inner_radius(self) -> float:
        """Радиус вписанной окружности (апофема)."""
        return self.size * SQRT3 / 2

    def hex_to_world(self, h: Hex) -> tuple[float, float]:
        x = self.size * (1.5 * h.q)
        y = self.size * (SQRT3 / 2 * h.q + SQRT3 * h.r)
        return x, y

    def world_to_hex(self, x: float, y: float) -> Hex:
        qf = (2 / 3 * x) / self.size
        rf = (-x / 3 + SQRT3 / 3 * y) / self.size
        return hex_round(qf, rf)

    def corners(self, h: Hex) -> list[tuple[float, float]]:
        cx, cy = self.hex_to_world(h)
        pts = []
        for i in range(6):
            angle = math.radians(60 * i)
            pts.append((cx + self.size * math.cos(angle), cy + self.size * math.sin(angle)))
        return pts
