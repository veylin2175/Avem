"""Отрисовка кораблей: спрайты PNG (масштаб + поворот с кэшем), свечение по контуру,
пунктир маршрута, реликвия в трюме, всплывающие сообщения. Отсчёт до вылета и время полёта —
полосой в нижней панели корабля (game/ui.py)."""
from __future__ import annotations

import math
import os

import pygame
import pygame.gfxdraw

from . import config
from .fleet import FLYING, PENDING  # noqa: F401
from .render import SUBPIXEL

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIP_DIR = os.path.join(ROOT, "assets", "ships")
MIN_LENGTH_PX = 6          # меньше — корабль рисуется хотя бы такой длины, чтобы его было видно
CACHE_LIMIT = 400


def sprite_path(name: str) -> str:
    """Путь к спрайту; если нового (*2.png) нет — прежний (без «2»)."""
    path = os.path.join(SHIP_DIR, name)
    if not os.path.exists(path) and name.endswith("2.png"):
        old = os.path.join(SHIP_DIR, name[:-5] + ".png")
        if os.path.exists(old):
            print(f"[ships] нет {name} — беру прежний {os.path.basename(old)}")
            return old
    return path


def draw_relic(surf, cx: float, cy: float, r: float, opened: bool = False) -> None:
    """Реликвия: жёлтая двойная пирамида (тетраэдр сверху и его зеркало снизу) со свечением.
    opened=True — изученная: верхний тетраэдр приподнят и наклонён, из щели бьёт свет."""
    glow = pygame.Surface((round(4 * r), round(4 * r)), pygame.SRCALPHA)
    for k in range(6, 0, -1):
        a = (16 + 9 * (6 - k)) if opened else (10 + 6 * (6 - k))
        pygame.draw.circle(glow, (255, 215, 110, a), (round(2 * r), round(2 * r)), round(r * (0.5 + 0.25 * k)))
    surf.blit(glow, (round(cx - 2 * r), round(cy - 2 * r)))
    top, bottom = (cx, cy - r * 0.95), (cx, cy + r * 0.95)
    left, right, front = (cx - r * 0.62, cy - r * 0.04), (cx + r * 0.62, cy - r * 0.04), (cx + r * 0.1, cy + r * 0.1)
    edge = (255, 246, 200)
    pygame.draw.polygon(surf, (225, 175, 60), [bottom, left, front])
    pygame.draw.polygon(surf, (165, 115, 30), [bottom, front, right])
    if opened:
        # свет из открытой половины: мягкий конус вверх (тает к концу) и яркое ядро в щели
        beam = pygame.Surface((round(4 * r), round(4 * r)), pygame.SRCALPHA)
        o = 2 * r
        h = r * 1.45
        rows = max(2, round(h))
        for k in range(rows):
            t = k / rows                                   # 0 у щели → 1 у конца луча
            half = r * (0.5 + 0.55 * t)
            yy = o - r * 0.04 - t * h
            for wfrac, amax in ((1.0, 55), (0.62, 85), (0.3, 120)):
                a_ = round(amax * (1 - t) ** 1.6)
                if a_ > 0:
                    pygame.draw.line(beam, (255, 240, 185, a_), (o - half * wfrac, yy), (o + half * wfrac, yy))
        pygame.draw.ellipse(beam, (255, 252, 230, 235),
                            pygame.Rect(round(o - r * 0.55), round(o - r * 0.16), round(r * 1.1), round(r * 0.26)))
        surf.blit(beam, (round(cx - 2 * r), round(cy - 2 * r)))
        pygame.draw.aalines(surf, edge, False, [left, bottom, right])
        pygame.draw.aalines(surf, edge, False, [front, bottom])
        pygame.draw.aalines(surf, edge, True, [left, front, right])
        # крышка: верхний тетраэдр поднят и наклонён влево
        lift, tilt = r * 0.5, math.radians(-13)
        piv = (cx - r * 0.62, cy - r * 0.04 - lift)
        def rot(p):
            x, y = p[0] - piv[0], p[1] - lift - piv[1]
            return (piv[0] + x * math.cos(tilt) - y * math.sin(tilt), piv[1] + x * math.sin(tilt) + y * math.cos(tilt))
        t, l, rr, f = rot(top), rot(left), rot(right), rot(front)
        pygame.draw.polygon(surf, (255, 230, 125), [t, l, f])
        pygame.draw.polygon(surf, (205, 150, 45), [t, f, rr])
        pygame.draw.polygon(surf, (255, 248, 205), [l, f, rr])        # освещённое донце крышки
        pygame.draw.aalines(surf, edge, True, [t, l, f])
        pygame.draw.aalines(surf, edge, True, [t, f, rr])
        pygame.draw.aalines(surf, edge, False, [l, rr])
        return
    pygame.draw.polygon(surf, (255, 230, 125), [top, left, front])
    pygame.draw.polygon(surf, (205, 150, 45), [top, front, right])
    pygame.draw.aalines(surf, edge, True, [top, left, bottom, right])
    pygame.draw.aalines(surf, edge, False, [top, front, bottom])
    pygame.draw.aalines(surf, edge, False, [left, front, right])


def _scale(kind: str) -> float:
    spec = config.SHIP_TYPES.get(kind) or config.ENEMY_TYPES.get(kind) or {}
    return float(spec.get("scale", 1.0))


def _fallback_sprite(w: int, h: int) -> pygame.Surface:
    """Если PNG не найден — простой силуэт-стрелка того же размера (нос вверх)."""
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.polygon(s, (200, 210, 225), [(w / 2, 0), (w - 1, h - 1), (w / 2, h * 0.78), (0, h - 1)])
    return s


class ShipView:
    def __init__(self, font=None) -> None:
        self.font = font                     # функция size → pygame.font.Font (шрифт интерфейса)
        self.base: dict[str, pygame.Surface] = {}
        for kind, spec in {**config.SHIP_TYPES, **config.ENEMY_TYPES}.items():
            path = sprite_path(spec["sprite"])
            try:
                img = pygame.image.load(path)
                try:
                    img = img.convert_alpha()
                except pygame.error:
                    pass                     # нет окна (тесты) или режим OpenGL — и так работает
            except (pygame.error, FileNotFoundError, OSError):
                print(f"[ships] нет спрайта {path}, рисую заглушку")
                img = _fallback_sprite(128, 256)
            if kind in config.ENEMY_TYPES:            # без видеокарты — тёмно-красный оттенок вручную
                img = img.copy()
                img.fill((150, 112, 112, 255), special_flags=pygame.BLEND_RGBA_MULT)
            self.base[kind] = img
        self._scaled: dict = {}
        self._rotated: dict = {}
        self._glow: dict = {}
        self.toasts: list[list] = []         # [текст, мир x, мир y, осталось, цвет, размер, всего секунд]

    # --- размеры -------------------------------------------------------------------------
    @property
    def sizes(self) -> dict:
        """Размер каждого типа в мировых единицах: (ширина, длина)."""
        k = config.SHIP_PIXEL_SCALE
        return {t: (img.get_width() * k * _scale(t), img.get_height() * k * _scale(t)) for t, img in self.base.items()}

    def length_px(self, ship_type: str, zoom: float) -> int:
        return max(MIN_LENGTH_PX, int(round(self.base[ship_type].get_height() * config.SHIP_PIXEL_SCALE * zoom
                                            * _scale(ship_type))))

    # --- кэш картинок --------------------------------------------------------------------
    def sprite(self, ship_type: str, length: int, angle: float) -> pygame.Surface:
        a = int(round(angle)) % 360
        key = (ship_type, length, a)
        img = self._rotated.get(key)
        if img is None:
            skey = (ship_type, length)
            scaled = self._scaled.get(skey)
            if scaled is None:
                base = self.base[ship_type]
                w = max(2, int(round(base.get_width() * length / base.get_height())))
                scaled = pygame.transform.smoothscale(base, (w, length))
                if len(self._scaled) > 60:
                    self._scaled.clear()
                self._scaled[skey] = scaled
            img = pygame.transform.rotozoom(scaled, -a, 1.0)   # rotozoom — со сглаживанием
            if len(self._rotated) > CACHE_LIMIT:
                self._rotated.clear()
            self._rotated[key] = img
        return img

    def outline(self, ship_type: str, length: int, angle: float, color, gap: int, width: int) -> pygame.Surface:
        """Чёткий контур вокруг корабля: линия толщиной width на расстоянии gap от корпуса."""
        a = int(round(angle)) % 360
        key = (ship_type, length, a, tuple(color), gap, width)
        hit = self._glow.get(key)
        if hit is not None:
            return hit
        img = self.sprite(ship_type, length, a)
        hull = pygame.mask.from_surface(img, 90)
        pad = gap + width + 1
        w, h = img.get_width() + pad * 2, img.get_height() + pad * 2

        def grow(r: int) -> pygame.mask.Mask:
            """Силуэт, «раздутый» на r пикселей (круглой кистью)."""
            m = pygame.mask.Mask((w, h))
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    if dx * dx + dy * dy <= r * r + r:      # +r — чуть полнее круг на малых r
                        m.draw(hull, (pad + dx, pad + dy))
            return m

        ring = grow(gap + width)
        ring.erase(grow(gap), (0, 0))                       # вырезать зазор и сам корпус
        out = ring.to_surface(setcolor=(*color, 255), unsetcolor=(0, 0, 0, 0))
        if len(self._glow) > 160:
            self._glow.clear()
        self._glow[key] = out
        return out

    # --- сообщения -----------------------------------------------------------------------
    def toast(self, text: str, x: float, y: float, color=config.SHIP_NO_FUEL_COLOR, seconds: float = 2.0,
              size: int = 15) -> None:
        """Всплывающая надпись над точкой мира: поднимается и тает. size — кегль (до масштаба UI)."""
        self.toasts = [t for t in self.toasts if t[0] != text]
        self.toasts.append([text, x, y, seconds, color, size, seconds])

    def update(self, dt: float) -> None:
        for t in self.toasts:
            t[3] -= dt
        self.toasts = [t for t in self.toasts if t[3] > 0]

    # --- кадр ----------------------------------------------------------------------------
    def draw(self, surf, cam, system, fleet, hovered=None, time_s: float = 0.0, scale: float = 1.0,
             sprites: bool = True) -> None:
        """sprites=False — сами корабли рисует видеокарта (game/ships_gl.py), здесь — обводки,
        маршруты, отсчёты и сообщения."""
        ships = fleet.in_system(system.kind)
        w, h = surf.get_size()
        selected = fleet.selected_ship
        # 1) маршруты (под кораблями): от корабля через все точки маршрута
        for s in ships:
            if s.state in (PENDING, FLYING) and s.route:
                pts = [(s.x, s.y)]
                for oid in s.route:
                    obj = system.get_object(oid)
                    if obj is None:
                        break
                    pts.append(system.orbit_point(obj))
                if s.state == FLYING and s.dest:
                    pts[1:2] = [s.dest]
                if len(pts) > 1:
                    self._route(surf, cam, pts, time_s, s is selected, s.state == PENDING)
        # 2) корабли
        for s in ships:
            sx, sy = cam.world_to_screen(s.x, s.y)
            length = self.length_px(s.type, cam.zoom)
            if sx < -length or sx > w + length or sy < -length or sy > h + length:
                continue
            angle = s.angle
            if s is selected or s is hovered:
                if s is selected:
                    color, (gap, width) = config.SHIP_SELECT_COLOR, config.SHIP_SELECT_OUTLINE
                else:
                    color, (gap, width) = config.SHIP_HOVER_COLOR, config.SHIP_HOVER_OUTLINE
                ring = self.outline(s.type, length, angle, color, gap, width)
                SUBPIXEL.sprite(surf, ring, sx, sy)
            if sprites:
                img = self.sprite(s.type, length, angle)
                SUBPIXEL.sprite(surf, img, sx, sy)          # точность до долей пикселя — без «дрожи»
        # 3) реликвия в трюме транспорта — золотая двойная пирамида у носа (поверх корабля)
        for s in ships:
            if s.relics > 0:
                length = self.length_px(s.type, cam.zoom)
                sx, sy = cam.world_to_screen(s.x, s.y)
                a = math.radians(s.angle)
                off = length * 0.16
                draw_relic(surf, sx + math.sin(a) * off, sy - math.cos(a) * off, max(3.5, length * 0.13))
        # 4) всплывающие сообщения
        for text, x, y, left, color, size, total in self.toasts:
            if self.font is None:
                break
            sx, sy = cam.world_to_screen(x, y)
            img = self.font(size * scale).render(text, True, color)
            img.set_alpha(int(255 * min(1.0, left / 0.5, (total - left) / 0.15 + 0.2)))
            rise = (total - left) * 10 * size / 15
            surf.blit(img, img.get_rect(midbottom=(round(sx), round(sy - 14 * scale - rise))))

    def _route(self, surf, cam, points, time_s, selected, pending) -> None:
        """Пунктир по точкам маршрута (бежит в сторону движения) и кольца-маркеры точек."""
        pts = [cam.world_to_screen(*p) for p in points]
        k = 1.0 if selected else 0.55
        if not pending:
            k *= 0.8
        color = tuple(int(c * k) for c in config.SHIP_ORDER_COLOR)
        dash, gap = 7.0, 6.0
        period = dash + gap
        phase = (time_s * 18.0) % period              # сдвиг пунктира — «бег» к цели
        walked = 0.0                                  # пройденная длина вдоль всей ломаной
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            dx, dy = bx - ax, by - ay
            dist = math.hypot(dx, dy)
            if dist >= 1:
                ux, uy = dx / dist, dy / dist
                pos = -((walked - phase) % period)    # начало ближайшего штриха (может быть < 0)
                while pos < dist:
                    s0, s1 = max(0.0, pos), min(dist, pos + dash)
                    if s1 > s0:
                        pygame.draw.aaline(surf, color, (ax + ux * s0, ay + uy * s0), (ax + ux * s1, ay + uy * s1))
                    pos += period
                walked += dist
        for i, (x, y) in enumerate(pts[1:]):
            r = 5 if i == len(pts) - 2 else 4         # последняя точка — кольцо чуть больше
            pygame.gfxdraw.aacircle(surf, round(x), round(y), r, color)
