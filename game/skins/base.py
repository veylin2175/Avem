"""Базовый класс скина.

Скин отвечает за то, как выглядит система: звезда, туманность, фон. Карта, сектора,
планеты и интерфейс рисуются игрой одинаково для всех скинов.

У скина два способа рисовать (можно использовать оба):
  * draw_gl(...)      — на видеокарте, шейдером, ПОД интерфейсным слоем. Нужен OpenGL
                        (needs_gpu = True). Всё, что нарисовано здесь, перекрывается
                        «туманом» закрытых секторов.
  * draw_overlay(...) — обычными средствами pygame в интерфейсном слое (работает
                        и без видеокарты). Вызывается до планет и «тумана».

Как добавить новый скин:
  1. Создать файл в game/skins/, например my_skin.py, с классом-наследником Skin.
  2. Задать key (латиницей, для config.DEFAULT_SKIN) и title (для отображения).
  3. Добавить класс в список SKINS в game/skins/__init__.py.
"""
from __future__ import annotations


class Skin:
    key = "base"          # идентификатор (для config.DEFAULT_SKIN)
    title = "Базовый"     # человекочитаемое название
    needs_gpu = False     # True — скин работает только с OpenGL
    draws_station = False # True — корпус и звезду станции рисует сам скин (draw_gl),
                          #        а интерфейс рисует только её рамку
    draws_hud_star = False  # True — звезду в кружке интерфейса рисует скин (draw_hud_star)

    def init_gl(self, display) -> None:
        """Создать ресурсы видеокарты. Вызывается при создании/пересоздании окна.

        Ресурсы нужно создавать через display.fullscreen_program(...) и
        display.texture(...) — тогда они сами освободятся при пересоздании окна.
        """

    def draw_gl(self, display, system, cam, time_s: float) -> None:
        """Нарисовать слой на видеокарте (под интерфейсом)."""

    def draw_hud_star(self, display, kind: str, cx: float, cy: float, r: float, time_s: float) -> None:
        """Мини-звезда типа kind в кружке интерфейса (экранные координаты, на видеокарте)."""

    def draw_station_icon(self, display, target: str, cx: float, cy: float, r: float, time_s: float) -> None:
        """Станция-шестиугольник со звездой target в интерфейсе (экранные координаты).
        Рисуется, только если draws_station=True."""

    def draw_overlay(self, renderer, surf, system, cam, time_s: float) -> None:
        """Нарисовать средствами pygame в интерфейсном слое (под планетами и «туманом»)."""
