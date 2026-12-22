"""Отрисовка: фон, сетка секторов, звезда, планеты, подписи, подсказка и HUD."""
from __future__ import annotations

import math
import random

import pygame
import pygame.gfxdraw

from . import config
from .camera import Camera
from .starsystem import Asteroid, Planet, Sector, StarSystem, Station

FONT_SMALL = 22
FONT_NORMAL = 26
FONT_TITLE = 36


def _fade(value: float, lo_hi: tuple[float, float]) -> float:
    lo, hi = lo_hi
    return max(0.0, min(1.0, (value - lo) / (hi - lo)))


def _lighten(color, amount: int):
    return tuple(min(255, c + amount) for c in color)


class TextCache:
    """Кэш шрифтов и отрендеренных строк — текст не рендерится заново каждый кадр."""

    def __init__(self) -> None:
        self._fonts: dict[int, pygame.font.Font] = {}
        self._cache: dict[tuple, pygame.Surface] = {}

    def font(self, size: int) -> pygame.font.Font:
        if size not in self._fonts:
            # Встроенный шрифт pygame (FreeSans) поддерживает кириллицу на любой ОС.
            self._fonts[size] = pygame.font.Font(None, size)
        return self._fonts[size]

    def render(self, text: str, size: int, color) -> pygame.Surface:
        key = (text, size, tuple(color))
        surf = self._cache.get(key)
        if surf is None:
            if len(self._cache) > 800:
                self._cache.clear()
            surf = self._cache[key] = self.font(size).render(text, True, color)
        return surf


class Starfield:
    """Фоновые звёзды в три слоя с лёгким параллаксом."""

    TILE = 1024
    LAYERS = (  # (глубина параллакса, количество, тусклый цвет, яркий цвет)
        (0.015, 260, (55, 62, 88), (120, 130, 160)),
        (0.04, 120, (90, 98, 128), (175, 185, 215)),
        (0.08, 40, (140, 150, 180), (235, 240, 255)),
    )

    def __init__(self, seed: int = 2026) -> None:
        rng = random.Random(seed)
        self.layers = []
        for depth, count, dim, bright in self.LAYERS:
            layer = pygame.Surface((self.TILE, self.TILE))
            try:
                layer = layer.convert()   # ускоряет вывод в программном режиме
            except pygame.error:
                pass                      # в режиме OpenGL конвертировать не во что — не страшно
            layer.fill((0, 0, 0))
            layer.set_colorkey((0, 0, 0))
            for _ in range(count):
                t = rng.random()
                color = tuple(int(d + (b - d) * t) for d, b in zip(dim, bright))
                x, y = rng.randrange(self.TILE), rng.randrange(self.TILE)
                if rng.random() < 0.1:
                    pygame.draw.rect(layer, color, (x, y, 2, 2))
                else:
                    layer.set_at((x, y), color)
            self.layers.append((depth, layer))

    def draw(self, surf: pygame.Surface, cam: Camera) -> None:
        w, h = surf.get_size()
        for depth, layer in self.layers:
            ox = int(-cam.center_x * cam.zoom * depth) % self.TILE
            oy = int(-cam.center_y * cam.zoom * depth) % self.TILE
            for x in range(ox - self.TILE, w, self.TILE):
                for y in range(oy - self.TILE, h, self.TILE):
                    surf.blit(layer, (x, y))


def _make_glow(color, size: int = 256) -> pygame.Surface:
    """Радиальный градиент для свечения звезды (создаётся один раз на цвет)."""
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size / 2
    steps = 80
    for i in range(steps, 0, -1):
        t = i / steps                         # 1 — внешний край
        alpha = int(140 * (1 - t) ** 2.2)
        pygame.draw.circle(surf, (*color, alpha), (c, c), c * t)
    return surf


class Renderer:
    def __init__(self) -> None:
        self.text = TextCache()
        self.starfield = Starfield()
        self._glow_bases: dict = {}     # цвет → исходный градиент
        self._glow_scaled: dict = {}    # (цвет, диаметр) → отмасштабированный градиент
        self._panel_cache: dict[tuple, pygame.Surface] = {}
        self.gl_bodies = False          # True — планеты и астероиды рисует видеокарта (planets_gl),
                                        #        здесь — только обводка под курсором

    # --- общий кадр -----------------------------------------------------------
    def draw(
        self,
        surf: pygame.Surface,
        system: StarSystem,
        cam: Camera,
        hovered_sector: Sector | None,
        hovered_planet: Planet | None,
        mouse_pos: tuple[int, int] | None,
        show_help: bool,
        show_grid: bool = True,
        hovered_station: Station | None = None,
        fade: float = 0.0,
        skin=None,
        time_s: float = 0.0,
        backdrop=None,
        after_world=None,
        world: bool = True,
        parts: str = "all",
    ) -> None:
        """backdrop=None — обычный кадр (фон + звёзды рисует pygame).
        backdrop=(r, g, b) — интерфейсный слой для режима OpenGL: залить этим цветом,
        без фона и звёзд (их рисует видеокарта).
        after_world(surf) — дорисовать поверх мира (корабли), до затемнения перехода.
        world=False — системы нет (взорвалась): только фон.
        parts: "all" — всё; "world" — только мир (без подсказок, панелей и затемнения);
        "hud" — только подсказки, панели и затемнение."""
        if backdrop is None:
            surf.fill(config.BG_COLOR)
            self.starfield.draw(surf, cam)
        else:
            surf.fill(backdrop)
        if world:
            self._draw_world(surf, system, cam, hovered_sector, hovered_planet, mouse_pos, show_help,
                             show_grid, hovered_station, skin, time_s, after_world, parts)
        if fade > 0 and parts != "world":
            # Затемнение при переходе между системами.
            veil = pygame.Surface(surf.get_size())
            veil.fill((0, 0, 0))
            veil.set_alpha(int(255 * min(1.0, fade)))
            surf.blit(veil, (0, 0))

    def _draw_world(self, surf, system, cam, hovered_sector, hovered_planet, mouse_pos, show_help,
                    show_grid, hovered_station, skin, time_s, after_world, parts="all") -> None:
        if parts == "hud":
            self._draw_ui_parts(surf, system, cam, hovered_sector, hovered_planet, mouse_pos, show_help,
                                hovered_station)
            return
        highlight_sector = hovered_sector if config.SHOW_HOVER else None
        highlight_planet = hovered_planet if config.SHOW_HOVER else None
        visible = self._visible_sectors(surf, system, cam)
        # Порядок важен: звезда и планеты → «туман» закрытых секторов → границы.
        # Так туман перекрывает свечение звезды, заходящее на соседние сектора.
        if skin is not None:
            skin.draw_overlay(self, surf, system, cam, time_s)
        self._draw_asteroids(surf, system, cam, highlight_planet)
        self._draw_planets(surf, system, cam, highlight_planet)
        for station in system.visible_stations:
            self._draw_station(surf, station, cam, hovered_station,
                               interior=not (skin is not None and skin.draws_station))
        self._draw_fog(surf, cam, visible, highlight_sector)
        if show_grid:
            self._draw_grid(surf, visible, highlight_sector)
        if after_world is not None:
            after_world(surf)
        if config.SHOW_LABELS:
            self._draw_labels(surf, system, cam)
        if parts == "all":
            self._draw_ui_parts(surf, system, cam, hovered_sector, hovered_planet, mouse_pos, show_help,
                                hovered_station)

    def _draw_ui_parts(self, surf, system, cam, hovered_sector, hovered_planet, mouse_pos, show_help,
                       hovered_station) -> None:
        if config.SHOW_TOOLTIPS and hovered_sector is not None and mouse_pos is not None:
            self._draw_tooltip(surf, system, hovered_sector, hovered_planet, mouse_pos, hovered_station)
        if config.SHOW_HUD:
            self._draw_hud(surf, system, cam, show_help)

    # --- мир ---------------------------------------------------------------------
    def _visible_sectors(self, surf, system: StarSystem, cam: Camera):
        """Сектора, попадающие на экран: (сектор, центр на экране, углы на экране)."""
        w, h = surf.get_size()
        layout = system.layout
        r_px = layout.size * cam.zoom
        result = []
        for sector in system.sectors.values():
            cx, cy = cam.world_to_screen(*system.sector_center(sector))   # с учётом вращения поясов
            if cx + r_px < 0 or cx - r_px > w or cy + r_px < 0 or cy - r_px > h:
                continue
            corners = [cam.world_to_screen(x, y) for x, y in system.sector_corners(sector)]
            result.append((sector, (cx, cy), corners))
        return result

    def _draw_fog(self, surf, cam: Camera, visible, hovered: Sector | None) -> None:
        """Закрытые сектора — сплошная почти чёрная заливка. Открытые — прозрачные.
        При CLOSED_SECTORS_TRANSPARENT закрытые тоже прозрачные (скрыто только содержимое)."""
        if config.CLOSED_SECTORS_TRANSPARENT:
            return
        for sector, (cx, cy), corners in visible:
            if sector.explored:
                continue
            fill = config.CLOSED_FILL
            if sector is hovered:
                fill = _lighten(fill, config.CLOSED_HOVER_BOOST)
            # Чуть расширяем шестиугольник (~1 px), чтобы между соседними закрытыми
            # секторами не было щелей, сквозь которые видны звёзды фона.
            r = max(1.0, math.hypot(corners[0][0] - cx, corners[0][1] - cy))
            k = 1.0 + 1.0 / r
            pygame.draw.polygon(surf, fill, [(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in corners])

    def _draw_grid(self, surf, visible, hovered: Sector | None) -> None:
        hover_outline = None
        for sector, _, corners in visible:
            pygame.draw.aalines(surf, config.HEX_OUTLINE, True, corners)
            if sector is hovered:
                hover_outline = corners
        if hover_outline:
            pygame.draw.aalines(surf, config.HEX_OUTLINE_HOVER, True, hover_outline)

    # Помощники для скинов (game/skins).
    def circle(self, surf, x: float, y: float, r: float, color) -> int:
        return _circle(surf, x, y, r, color)

    def blit_glow(self, surf, color, sx: float, sy: float, glow_r: float) -> None:
        d = int(glow_r * 2)
        if not 4 <= d <= 4096:
            return
        key = (tuple(color), d)
        img = self._glow_scaled.get(key)
        if img is None:
            base = self._glow_bases.get(key[0])
            if base is None:
                base = self._glow_bases[key[0]] = _make_glow(color)
            if len(self._glow_scaled) > 16:
                self._glow_scaled.clear()
            scale = pygame.transform.smoothscale if d <= 700 else pygame.transform.scale
            img = self._glow_scaled[key] = scale(base, (d, d))
        surf.blit(img, (sx - d / 2, sy - d / 2))

    def _draw_station(self, surf, st: Station, cam: Camera, hovered: Station | None,
                      interior: bool = True) -> None:
        """Станция-сканер: шестиугольник с миниатюрной звездой своего типа внутри.

        interior=False — корпус и звезду рисует скин (на видеокарте), здесь только рамка."""
        w, h = surf.get_size()
        sx, sy = cam.world_to_screen(st.x, st.y)
        r = st.radius * cam.zoom
        if sx + r < 0 or sx - r > w or sy + r < 0 or sy - r > h:
            return
        corners = [(sx + r * math.cos(math.radians(60 * i)), sy + r * math.sin(math.radians(60 * i)))
                   for i in range(6)]
        if not st.ready:
            self._draw_building(surf, st, sx, sy, r, corners)
            return
        if st.kind in CUSTOM_STATIONS:             # исследовательская, сканеры секторов, верфь — свой значок
            draw_custom_station(surf, st.kind, sx, sy, r)
            interior = False
        if interior:
            pygame.draw.polygon(surf, config.STATION_FILL, corners)
            spec = star_spec(st.target)
            star_r = r * config.STATION_STAR_SIZE
            self.blit_glow(surf, spec["glow"], sx, sy, r * 0.82)
            _circle(surf, sx, sy, star_r, spec["color"])
        outline = config.STATION_OUTLINE_HOVER if hovered is st else config.STATION_OUTLINE
        pygame.draw.aalines(surf, outline, True, corners)
        if hovered is st and r > 6:
            inner = [(sx + (x - sx) * 1.18, sy + (y - sy) * 1.18) for x, y in corners]
            pygame.draw.aalines(surf, config.STATION_OUTLINE, True, inner)

    def _draw_building(self, surf, st: Station, sx, sy, r, corners) -> None:
        """Строящаяся станция: тёмный корпус, тусклый контур и дуга хода постройки."""
        pygame.draw.polygon(surf, config.STATION_FILL, corners)
        pygame.draw.aalines(surf, tuple(c // 2 for c in config.STATION_OUTLINE), True, corners)
        frac = max(0.0, min(1.0, st.progress))
        if frac > 0 and r > 3:
            rr = r * 0.55
            n = max(2, int(48 * frac))
            pts = [(sx + rr * math.sin(math.tau * frac * i / n), sy - rr * math.cos(math.tau * frac * i / n))
                   for i in range(n + 1)]
            pygame.draw.aalines(surf, config.UI_ACCENT, False, pts)
            pygame.draw.aalines(surf, config.UI_ACCENT, False,
                                [(sx + (x - sx) * 1.06, sy + (y - sy) * 1.06) for x, y in pts])

    def draw_site_ghost(self, surf, cam, x: float, y: float, valid: bool) -> None:
        """Контур будущей станции под курсором при выборе места (голубой — можно, красный — нельзя)."""
        sx, sy = cam.world_to_screen(x, y)
        r = config.STATION_RADIUS * cam.zoom
        corners = [(sx + r * math.cos(math.radians(60 * i)), sy + r * math.sin(math.radians(60 * i)))
                   for i in range(6)]
        color = config.UI_ACCENT if valid else (255, 110, 110)
        ghost = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(ghost, (*color, 70), corners)
        surf.blit(ghost, (0, 0))
        pygame.draw.aalines(surf, color, True, corners)

    def _draw_planets(self, surf, system: StarSystem, cam: Camera, hovered: Planet | None) -> None:
        w, h = surf.get_size()
        for p in system.visible_planets:
            sx, sy = cam.world_to_screen(p.x, p.y)
            r = p.radius * cam.zoom
            if sx + r < -10 or sx - r > w + 10 or sy + r < -10 or sy - r > h + 10:
                continue
            if not self.gl_bodies:
                SUBPIXEL.disc(surf, sx, sy, max(2.0, r), p.color)  # без «дрожи» при движении
            if p is hovered:
                ri = max(2, int(round(r)))
                for extra in (4, 5):
                    pygame.gfxdraw.aacircle(surf, round(sx), round(sy), ri + extra, config.ACCENT)

    def _draw_asteroids(self, surf, system: StarSystem, cam: Camera, hovered) -> None:
        """Астероиды — маленькие синие точки (ничего не рисуется в закрытых секторах)."""
        w, h = surf.get_size()
        color = config.ASTEROID_COLOR
        for a in system.visible_asteroids:
            sx, sy = cam.world_to_screen(a.x, a.y)
            if sx < -8 or sx > w + 8 or sy < -8 or sy > h + 8:
                continue
            r = a.radius * cam.zoom
            if not self.gl_bodies:
                SUBPIXEL.disc(surf, sx, sy, max(1.0, r), color)
            if a is hovered and isinstance(hovered, Asteroid):
                ri = max(1, int(round(r)))
                pygame.gfxdraw.aacircle(surf, round(sx), round(sy), ri + 4, config.ACCENT)
                pygame.gfxdraw.aacircle(surf, round(sx), round(sy), ri + 5, config.ACCENT)

    def _draw_labels(self, surf, system: StarSystem, cam: Camera) -> None:
        zr = cam.relative_zoom
        layout = system.layout
        w, h = surf.get_size()

        alpha = _fade(zr, config.SECTOR_LABELS_ZOOM)
        if alpha > 0:
            for sector in system.sectors.values():
                if sector.ring == 0:
                    continue
                cx, cy = layout.hex_to_world(sector.hex)
                sx, sy = cam.world_to_screen(cx, cy - layout.size * 0.76)
                if -50 < sx < w + 50 and -20 < sy < h + 20:
                    self._blit_text(surf, sector.label, FONT_SMALL, config.TEXT_DIM, (sx, sy), alpha, "center")

        alpha = _fade(zr, config.PLANET_LABELS_ZOOM)
        if alpha > 0:
            for p in system.visible_planets:
                sx, sy = cam.world_to_screen(p.x, p.y)
                if -100 < sx < w + 100 and -50 < sy < h + 50:
                    self._blit_text(surf, p.name, FONT_SMALL, config.TEXT_COLOR,
                                    (sx, sy + p.radius * cam.zoom + 5), alpha, "top")

        alpha = _fade(zr, config.STAR_LABEL_ZOOM)
        if alpha > 0:
            star = system.star
            sx, sy = cam.world_to_screen(star.x, star.y)
            self._blit_text(surf, star.name, FONT_NORMAL, config.STAR_COLOR,
                            (sx, sy + star.radius * cam.zoom + 8), alpha, "top")

    # --- интерфейс -------------------------------------------------------------
    def _draw_tooltip(self, surf, system: StarSystem, sector: Sector, planet: Planet | None, mouse,
                      station: Station | None = None) -> None:
        # Строки: (текст, размер, цвет, цвет кружка-маркера или None)
        if station is not None and station.kind == "research":
            rows = [(station.name, FONT_NORMAL, config.TEXT_COLOR, config.RELIC_COLOR),
                    ("Нажмите, чтобы открыть очередь изучения", FONT_SMALL, config.TEXT_DIM, None)]
        elif station is not None and station.kind in ("srscan", "lrscan"):
            col = LR_SCANNER_COLOR if station.kind == "lrscan" else SCANNER_COLOR
            what = "любой сектор системы" if station.kind == "lrscan" else "соседний сектор"
            rows = [(station.name, FONT_NORMAL, config.TEXT_COLOR, col),
                    (f"Открывает {what}", FONT_SMALL, config.TEXT_DIM, None)]
        elif station is not None and station.kind == "shipyard":
            rows = [(station.name, FONT_NORMAL, config.TEXT_COLOR, SHIPYARD_COLOR),
                    ("Вместимость флота · нажмите, чтобы открыть", FONT_SMALL, config.TEXT_DIM, None)]
        elif station is not None:
            rows = [
                (station.name, FONT_NORMAL, config.TEXT_COLOR, star_spec(station.target)["glow"]),
                ("Нажмите, чтобы перейти: " + star_spec(station.target)["title"].lower(),
                 FONT_SMALL, config.TEXT_DIM, None),
            ]
        elif planet is not None:
            rows = [
                (planet.name, FONT_NORMAL, config.TEXT_COLOR, planet.color),
                (planet.kind.name, FONT_SMALL, config.TEXT_DIM, None),
                (f"Сектор {sector.label} · {sector.zone_name.lower()}", FONT_SMALL, config.TEXT_DIM, None),
            ]
        elif not sector.explored:
            rows = [
                (f"Сектор {sector.label}", FONT_NORMAL, config.TEXT_COLOR, None),
                ("Не исследован", FONT_SMALL, config.TEXT_DIM, None),
            ]
        elif sector.ring == 0:
            star_kind = config.STAR_TYPES.get(system.kind, {}).get("title", "Звезда")
            rows = [
                (f"{star_kind} {system.star.name}", FONT_NORMAL, config.TEXT_COLOR, system.star.color),
                ("Центральный сектор системы", FONT_SMALL, config.TEXT_DIM, None),
            ]
        else:
            rows = [
                (f"Сектор {sector.label}", FONT_NORMAL, config.TEXT_COLOR, None),
                (sector.zone_name, FONT_SMALL, config.TEXT_DIM, None),
            ]
            if sector.planets:
                rows += [(f"{p.name} — {p.kind.name.lower()}", FONT_SMALL, config.TEXT_COLOR, p.color)
                         for p in sector.planets]
            else:
                rows.append(("Планет нет", FONT_SMALL, config.TEXT_DIM, None))

        panel = self._panel(rows)
        w, h = surf.get_size()
        x, y = mouse[0] + 18, mouse[1] + 20
        if x + panel.get_width() > w - 8:
            x = mouse[0] - panel.get_width() - 12
        if y + panel.get_height() > h - 8:
            y = mouse[1] - panel.get_height() - 12
        surf.blit(panel, (max(8, x), max(8, y)))

    def _draw_hud(self, surf, system: StarSystem, cam: Camera, show_help: bool) -> None:
        w, h = surf.get_size()

        # Название системы (слева сверху).
        title = self._panel([
            (f"Система {system.name}", FONT_TITLE, config.TEXT_COLOR, None),
            (f"{len(system.planets)} планет · {len(system.sectors)} секторов · seed {system.seed}",
             FONT_SMALL, config.TEXT_DIM, None),
        ])
        surf.blit(title, (14, 14))

        # Подсказки по управлению (слева снизу).
        if show_help:
            help_panel = self._help_panel()
        else:
            help_panel = self._panel([("F1 — показать подсказки", FONT_SMALL, config.TEXT_DIM, None)])
        surf.blit(help_panel, (14, h - help_panel.get_height() - 14))

        # Индикатор масштаба (справа снизу).
        bar_w = 190
        label = self.text.render(f"Масштаб {cam.relative_zoom * 100:.0f}%", FONT_SMALL, config.TEXT_COLOR)
        pw, ph = bar_w + 28, label.get_height() + 40
        px, py = w - pw - 14, h - ph - 14
        self._rounded_panel(surf, pygame.Rect(px, py, pw, ph))
        surf.blit(label, (px + 14, py + 12))
        bar = pygame.Rect(px + 14, py + ph - 18, bar_w, 6)
        pygame.draw.rect(surf, (36, 46, 74), bar, border_radius=3)
        filled = bar.copy()
        filled.width = max(6, int(bar_w * cam.zoom_fraction))
        pygame.draw.rect(surf, config.ACCENT, filled, border_radius=3)
        # Засечка «100% — вся система».
        fit_x = bar.x + bar_w * math.log(cam.fit_zoom / cam.min_zoom) / math.log(cam.max_zoom / cam.min_zoom)
        pygame.draw.line(surf, config.TEXT_COLOR, (fit_x, bar.y - 4), (fit_x, bar.bottom + 3), 1)

    # --- вспомогательное ----------------------------------------------------------
    HELP_ROWS = (
        ("Колёсико мыши", "зум к курсору"),
        ("ЛКМ / ПКМ (тянуть)", "перетащить карту"),
        ("ЛКМ по кораблю", "выбрать корабль"),
        ("ПКМ по объекту", "отправить (2-й ПКМ — сразу)"),
        ("Move + ЛКМ по объекту", "отправить из панели корабля"),
        ("WASD, стрелки", "сдвиг карты"),
        ("+  /  −", "зум к центру"),
        ("Home, 0", "вся система"),
        ("G", "границы секторов"),
        ("K", "сменить скин"),
        ("F11", "полный экран / окно"),
        ("ЛКМ по сканеру", "к звезде этого типа"),
        ("M / B / Q / V", "белая (найденная) / голубая / квантовая / чёрная дыра"),
        ("H", "домой, к жёлтой звезде"),
        ("F5", "новая система"),
        ("]", "DEV: открыть все сектора"),
        ("F1", "скрыть подсказки"),
        ("Esc", "снять выбор / выход"),
    )

    def _help_panel(self) -> pygame.Surface:
        """Компактная таблица «клавиша — действие» (рисуется один раз)."""
        key = ("__help__",)
        if key in self._panel_cache:
            return self._panel_cache[key]
        pad, gap, col_gap = 12, 3, 14
        rows = [(self.text.render(k, FONT_SMALL, config.ACCENT), self.text.render(d, FONT_SMALL, config.TEXT_COLOR))
                for k, d in self.HELP_ROWS]
        key_w = max(k.get_width() for k, _ in rows)
        width = pad * 2 + key_w + col_gap + max(d.get_width() for _, d in rows)
        height = pad * 2 + sum(k.get_height() for k, _ in rows) + gap * (len(rows) - 1)
        panel = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.rect(panel, config.PANEL_BG, panel.get_rect(), border_radius=8)
        pygame.draw.rect(panel, config.PANEL_BORDER, panel.get_rect(), 1, border_radius=8)
        y = pad
        for k_img, d_img in rows:
            panel.blit(k_img, (pad, y))
            panel.blit(d_img, (pad + key_w + col_gap, y))
            y += k_img.get_height() + gap
        self._panel_cache[key] = panel
        return panel

    def _blit_text(self, surf, text, size, color, pos, alpha=1.0, anchor="center") -> None:
        img = self.text.render(text, size, color)
        img.set_alpha(int(255 * alpha))
        rect = img.get_rect()
        if anchor == "top":
            rect.midtop = (round(pos[0]), round(pos[1]))
        else:
            rect.center = (round(pos[0]), round(pos[1]))
        surf.blit(img, rect)
        img.set_alpha(255)

    def _rounded_panel(self, surf, rect: pygame.Rect) -> None:
        panel = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(panel, config.PANEL_BG, panel.get_rect(), border_radius=8)
        pygame.draw.rect(panel, config.PANEL_BORDER, panel.get_rect(), 1, border_radius=8)
        surf.blit(panel, rect)

    def _panel(self, rows) -> pygame.Surface:
        """Полупрозрачная панель со строками текста (кэшируется по содержимому)."""
        key = tuple((t, s, tuple(c), tuple(d) if d else None) for t, s, c, d in rows)
        cached = self._panel_cache.get(key)
        if cached is not None:
            return cached
        pad, gap, dot_w = 12, 4, 16
        imgs = [(self.text.render(t, s, c), d) for t, s, c, d in rows]
        width = max(img.get_width() + (dot_w if d else 0) for img, d in imgs) + pad * 2
        height = sum(img.get_height() for img, _ in imgs) + gap * (len(imgs) - 1) + pad * 2
        panel = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.rect(panel, config.PANEL_BG, panel.get_rect(), border_radius=8)
        pygame.draw.rect(panel, config.PANEL_BORDER, panel.get_rect(), 1, border_radius=8)
        y = pad
        for img, dot in imgs:
            x = pad
            if dot:
                cy = y + img.get_height() // 2
                pygame.gfxdraw.filled_circle(panel, x + 5, cy, 5, dot)
                pygame.gfxdraw.aacircle(panel, x + 5, cy, 5, dot)
                x += dot_w
            panel.blit(img, (x, y))
            y += img.get_height() + gap
        if len(self._panel_cache) > 200:
            self._panel_cache.clear()
        self._panel_cache[key] = panel
        return panel


class SubpixelPainter:
    """Круги и спрайты с точностью до 1/SUB пикселя. pygame рисует только в целых пикселях —
    медленно движущиеся объекты (вращение поясов) иначе «дрожат», прыгая на 1 px."""

    SUB = 4

    def __init__(self) -> None:
        self.cache: dict = {}

    def _get(self, key, make):
        img = self.cache.get(key)
        if img is None:
            if len(self.cache) > 6000:
                self.cache.clear()
            img = self.cache[key] = make()
        return img

    def disc(self, surf, x: float, y: float, r: float, color) -> None:
        S = self.SUB
        ix, iy = math.floor(x), math.floor(y)
        fx, fy = round((x - ix) * S), round((y - iy) * S)
        rq = max(1, round(r * S))
        size = 2 * (rq // S + 2)

        def make():
            big = pygame.Surface((size * S, size * S), pygame.SRCALPHA)
            c = (size // 2) * S
            pygame.draw.circle(big, (*color[:3], 255), (c + fx, c + fy), rq)
            return pygame.transform.smoothscale(big, (size, size))
        surf.blit(self._get(("d", rq, tuple(color[:3]), fx, fy), make), (ix - size // 2, iy - size // 2))

    def sprite(self, surf, img, x: float, y: float) -> None:
        """Картинка с центром в (x, y), сдвинутая на дробную часть пикселя."""
        S = self.SUB
        w, h = img.get_size()
        ix, iy = math.floor(x - w / 2), math.floor(y - h / 2)
        fx, fy = round((x - w / 2 - ix) * S), round((y - h / 2 - iy) * S)
        if fx == S:
            ix, fx = ix + 1, 0
        if fy == S:
            iy, fy = iy + 1, 0

        def make():
            big = pygame.transform.smoothscale(img, (w * S, h * S))
            pad = pygame.Surface(((w + 1) * S, (h + 1) * S), pygame.SRCALPHA)
            pad.blit(big, (fx, fy))
            return pygame.transform.smoothscale(pad, (w + 1, h + 1))
        surf.blit(self._get(("s", id(img), w, h, fx, fy), make), (ix, iy))


SUBPIXEL = SubpixelPainter()


def draw_research_station(surf, sx: float, sy: float, r: float) -> None:
    """Исследовательская станция (временный значок): тёмный шестиугольник, внутри — золотое
    кольцо-орбита с ядром-реликвией (ромбом)."""
    corners = [(sx + r * math.cos(math.radians(60 * i)), sy + r * math.sin(math.radians(60 * i)))
               for i in range(6)]
    pygame.draw.polygon(surf, config.STATION_FILL, corners)
    col = config.RELIC_COLOR
    if r > 5:
        rect = pygame.Rect(0, 0, round(r * 1.2), round(r * 0.55))
        rect.center = (round(sx), round(sy))
        for k in (-35, 35):
            pts = []
            for i in range(33):
                a = math.tau * i / 32
                x, y = math.cos(a) * r * 0.6, math.sin(a) * r * 0.24
                ca, sa = math.cos(math.radians(k)), math.sin(math.radians(k))
                pts.append((sx + x * ca - y * sa, sy + x * sa + y * ca))
            pygame.draw.aalines(surf, tuple(int(c * 0.75) for c in col), True, pts)
    d = max(1.5, r * 0.2)
    pygame.draw.polygon(surf, col, [(sx, sy - d * 1.5), (sx + d, sy), (sx, sy + d * 1.5), (sx - d, sy)])


CUSTOM_STATIONS = ("research", "srscan", "lrscan", "shipyard")   # свои значки (рисует pygame)
SCANNER_COLOR = (120, 230, 255)
LR_SCANNER_COLOR = (190, 160, 255)
SHIPYARD_COLOR = (255, 176, 96)


def draw_custom_station(surf, kind: str, sx: float, sy: float, r: float, t: float | None = None) -> None:
    """Станции со своими значками: исследовательская, сканеры секторов, верфь."""
    if kind == "research":
        draw_research_station(surf, sx, sy, r)
    elif kind in ("srscan", "lrscan"):
        draw_sector_scanner(surf, sx, sy, r, kind == "lrscan", t)
    elif kind == "shipyard":
        draw_shipyard(surf, sx, sy, r)


def _hex_pts(sx, sy, r):
    return [(sx + r * math.cos(math.radians(60 * i)), sy + r * math.sin(math.radians(60 * i))) for i in range(6)]


def draw_sector_scanner(surf, sx: float, sy: float, r: float, long: bool = False, t: float | None = None) -> None:
    """Сканер секторов: тёмный шестиугольник, внутри локатор — дуги и вращающийся луч.
    Short Range — голубой, одна тарелка; Large Range — сиреневый, полные кольца и четыре антенны."""
    pygame.draw.polygon(surf, config.STATION_FILL, _hex_pts(sx, sy, r))
    if r < 4:
        return
    col = LR_SCANNER_COLOR if long else SCANNER_COLOR
    dim = tuple(int(c * 0.55) for c in col)
    t = (pygame.time.get_ticks() / 1000.0) if t is None else t
    lw = max(1, round(r * 0.07))
    if long:
        for k in (0.28, 0.48, 0.66):
            rect = pygame.Rect(0, 0, round(2 * r * k), round(2 * r * k))
            rect.center = (round(sx), round(sy))
            pygame.draw.ellipse(surf, dim if k < 0.6 else col, rect, lw)
        for i in range(4):
            a = math.radians(45 + 90 * i)
            p0 = (sx + r * 0.66 * math.cos(a), sy + r * 0.66 * math.sin(a))
            p1 = (sx + r * 0.82 * math.cos(a), sy + r * 0.82 * math.sin(a))
            pygame.draw.line(surf, col, p0, p1, lw)
            _circle(surf, *p1, max(1.2, r * 0.06), col)
    else:
        for k in (0.24, 0.42, 0.6):
            rect = pygame.Rect(0, 0, round(2 * r * k), round(2 * r * k))
            rect.center = (round(sx), round(sy))
            pygame.draw.arc(surf, dim if k < 0.5 else col, rect, math.radians(20), math.radians(160), lw)
            pygame.draw.arc(surf, dim if k < 0.5 else col, rect, math.radians(200), math.radians(340), lw)
    a = t * (1.6 if long else 2.4)
    ln = r * (0.66 if long else 0.6)
    pygame.draw.line(surf, col, (sx, sy), (sx + ln * math.cos(a), sy + ln * math.sin(a)), max(1, lw))
    _circle(surf, sx, sy, max(1.5, r * 0.1), col)


def draw_shipyard(surf, sx: float, sy: float, r: float) -> None:
    """Верфь: тёмный шестиугольник, внутри — стапель (две балки с распорками) и корпус корабля."""
    pygame.draw.polygon(surf, config.STATION_FILL, _hex_pts(sx, sy, r))
    if r < 4:
        return
    col = SHIPYARD_COLOR
    dim = tuple(int(c * 0.55) for c in col)
    lw = max(1, round(r * 0.07))
    top, bot = sy - r * 0.42, sy + r * 0.42
    for x in (sx - r * 0.5, sx + r * 0.5):
        pygame.draw.line(surf, col, (x, top), (x, bot), lw)
    for k in range(4):
        y = top + (bot - top) * k / 3
        pygame.draw.line(surf, dim, (sx - r * 0.5, y), (sx - r * 0.3, y), lw)
        pygame.draw.line(surf, dim, (sx + r * 0.3, y), (sx + r * 0.5, y), lw)
    hull = [(sx, sy - r * 0.36), (sx + r * 0.17, sy + r * 0.22), (sx, sy + r * 0.12), (sx - r * 0.17, sy + r * 0.22)]
    pygame.draw.polygon(surf, col, hull)


def star_spec(kind: str) -> dict:
    """Цвета звезды по типу: "home" — жёлтая домашняя, иначе из STAR_TYPES."""
    if kind == "home":
        return {"color": config.STAR_COLOR, "glow": config.STAR_GLOW_COLOR, "title": "Домашняя звезда"}
    return config.STAR_TYPES[kind]


def _circle(surf, x: float, y: float, r: float, color) -> int:
    """Сглаженный залитый круг; возвращает фактический радиус в пикселях."""
    ri = max(2, int(round(r)))
    xi, yi = int(round(x)), int(round(y))
    pygame.gfxdraw.filled_circle(surf, xi, yi, ri, color)
    pygame.gfxdraw.aacircle(surf, xi, yi, ri, color)
    return ri
