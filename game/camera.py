"""Камера: перевод координат мир ↔ экран, плавный зум к курсору и перетаскивание.

Главная идея зума «к курсору»: в момент прокрутки колёсика запоминается пара
(мировая точка под курсором, экранная позиция курсора) — «булавка» (pin).
Пока масштаб плавно меняется, центр камеры каждый кадр пересчитывается так,
чтобы эта мировая точка оставалась ровно под той же точкой экрана:

    center = pin_world - (pin_screen - screen_center) / zoom

Поэтому то, что было под курсором, остаётся под курсором и при приближении,
и при отдалении, и на любом промежуточном кадре анимации. Перетаскивание мышью
работает через ту же булавку: схваченная точка мира следует за курсором.
"""
from __future__ import annotations

import math

from . import config

Point = tuple[float, float]


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


class Camera:
    def __init__(self, screen_size: tuple[int, int], world_radius: float):
        self.world_radius = world_radius   # радиус области, которую занимает система
        self.screen_w, self.screen_h = screen_size
        self.center_x = 0.0                # мировая точка в центре экрана
        self.center_y = 0.0
        self._update_limits()
        self.zoom = self.fit_zoom          # пикселей экрана на одну мировую единицу
        self.target_zoom = self.zoom
        self.dragging = False
        self._pin: tuple[Point, Point] | None = None   # (мировая точка, экранная точка)
        self._fly_target: Point | None = None

    # --- пределы масштаба -----------------------------------------------------
    def _update_limits(self) -> None:
        span = 2 * self.world_radius * config.FIT_MARGIN
        self.fit_zoom = min(self.screen_w, self.screen_h) / span
        self.min_zoom = self.fit_zoom * config.ZOOM_MIN_FACTOR
        self.max_zoom = self.fit_zoom * config.ZOOM_MAX_FACTOR

    @property
    def relative_zoom(self) -> float:
        """Масштаб относительно «вся система на экране» (1.0 = 100%)."""
        return self.zoom / self.fit_zoom

    @property
    def zoom_fraction(self) -> float:
        """Положение текущего масштаба между минимумом и максимумом (0..1, лог. шкала)."""
        return math.log(self.zoom / self.min_zoom) / math.log(self.max_zoom / self.min_zoom)

    def resize(self, screen_size: tuple[int, int]) -> None:
        self.screen_w, self.screen_h = screen_size
        self._update_limits()
        self.zoom = _clamp(self.zoom, self.min_zoom, self.max_zoom)
        self.target_zoom = _clamp(self.target_zoom, self.min_zoom, self.max_zoom)
        if not self.dragging:
            self._pin = None

    # --- преобразования координат ------------------------------------------------
    def world_to_screen(self, x: float, y: float) -> Point:
        return (
            (x - self.center_x) * self.zoom + self.screen_w / 2,
            (y - self.center_y) * self.zoom + self.screen_h / 2,
        )

    def screen_to_world(self, sx: float, sy: float) -> Point:
        return (
            (sx - self.screen_w / 2) / self.zoom + self.center_x,
            (sy - self.screen_h / 2) / self.zoom + self.center_y,
        )

    # --- управление ------------------------------------------------------------
    def zoom_at(self, screen_pos: Point, steps: float) -> None:
        """Зум к точке экрана. steps > 0 — приблизить, < 0 — отдалить.

        Дробные steps (тачпад) дают пропорционально меньший шаг.
        """
        if steps == 0:
            return
        new_target = _clamp(
            self.target_zoom * config.ZOOM_STEP ** steps, self.min_zoom, self.max_zoom
        )
        if new_target == self.target_zoom:
            return  # уже упёрлись в предел — ничего не сдвигаем
        self._fly_target = None
        if not self.dragging:
            # При перетаскивании булавка уже держит точку под курсором.
            self._pin = (self.screen_to_world(*screen_pos), (screen_pos[0], screen_pos[1]))
        self.target_zoom = new_target

    def zoom_at_center(self, steps: float) -> None:
        self.zoom_at((self.screen_w / 2, self.screen_h / 2), steps)

    def show_all(self) -> None:
        """Плавно вернуть камеру к виду на всю систему."""
        self.dragging = False
        self._pin = None
        self._fly_target = (0.0, 0.0)
        self.target_zoom = self.fit_zoom

    def begin_drag(self, screen_pos: Point) -> None:
        self.dragging = True
        self._fly_target = None
        self._pin = (self.screen_to_world(*screen_pos), (screen_pos[0], screen_pos[1]))

    def drag_to(self, screen_pos: Point) -> None:
        if not self.dragging or self._pin is None:
            return
        self._pin = (self._pin[0], (screen_pos[0], screen_pos[1]))
        self._apply_pin()  # сразу, без задержки на кадр — перетаскивание «прилипает» к мыши
        self._clamp_center()

    def end_drag(self) -> None:
        self.dragging = False

    def pan_by_pixels(self, dx: float, dy: float) -> None:
        """Сдвинуть вид на dx, dy пикселей экрана (клавиатура)."""
        if self.dragging or (dx == 0 and dy == 0):
            return
        wx, wy = dx / self.zoom, dy / self.zoom
        self._fly_target = None
        self.center_x += wx
        self.center_y += wy
        if self._pin is not None:
            (pwx, pwy), screen = self._pin
            self._pin = ((pwx + wx, pwy + wy), screen)
        self._clamp_center()

    # --- кадр ------------------------------------------------------------------
    def update(self, dt: float) -> None:
        # 1. Плавно приближаем масштаб к целевому (в логарифмической шкале,
        #    чтобы скорость зума ощущалась одинаковой на любом уровне).
        if self.zoom != self.target_zoom:
            k = 1.0 - math.exp(-config.ZOOM_SMOOTHING * dt)
            lz, lt = math.log(self.zoom), math.log(self.target_zoom)
            lz += (lt - lz) * k
            self.zoom = self.target_zoom if abs(lt - lz) < 1e-4 else math.exp(lz)

        # 2. Положение камеры.
        if self._pin is not None:
            self._apply_pin()
        elif self._fly_target is not None:
            k = 1.0 - math.exp(-config.FLY_SMOOTHING * dt)
            tx, ty = self._fly_target
            self.center_x += (tx - self.center_x) * k
            self.center_y += (ty - self.center_y) * k
            if math.hypot(tx - self.center_x, ty - self.center_y) * self.zoom < 0.25:
                self.center_x, self.center_y = tx, ty
                self._fly_target = None
        self._clamp_center()

        # 3. Анимация закончилась — булавка больше не нужна.
        if self._pin is not None and not self.dragging and self.zoom == self.target_zoom:
            self._pin = None

    @property
    def is_animating(self) -> bool:
        return self.zoom != self.target_zoom or self._fly_target is not None

    # --- внутреннее --------------------------------------------------------------
    def _apply_pin(self) -> None:
        (wx, wy), (sx, sy) = self._pin
        self.center_x = wx - (sx - self.screen_w / 2) / self.zoom
        self.center_y = wy - (sy - self.screen_h / 2) / self.zoom

    def _clamp_center(self) -> None:
        """Не даём увести центр камеры за пределы системы."""
        ox = 0.0                                 # звезда
        dist = math.hypot(self.center_x - ox, self.center_y)
        if dist <= self.world_radius:
            return
        k = self.world_radius / dist
        self.center_x = ox + (self.center_x - ox) * k
        self.center_y *= k
        if self._pin is not None:
            # Перепривязываем булавку к фактическому положению, иначе при движении
            # мыши обратно появилась бы «мёртвая зона».
            screen = self._pin[1]
            self._pin = (self.screen_to_world(*screen), screen)
