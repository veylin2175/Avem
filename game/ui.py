"""Интерфейс поверх карты: всегда на экране, в любой системе.

Левый верхний угол (сверху вниз):
  * кружок уровня + ник;
  * кружок со звездой текущей системы + её название (у БЗ — ещё и оставшееся время);
  * дома — значок станций (окно SPACE STATIONS), в системе БЗ — кнопка «домой»;
  * дома, пока жива найденная БЗ, — её значок, название и оставшееся время.
Правый верхний угол: валюты (Credits, Hydrogen, Crystals) в формате «число значок».
Клик по кружку уровня (или нику) — окно игрока: ник, кнопка Rename, ряд очков (XP, WS, BS, QS).
Клик по сканеру БЗ — окно сканера по центру экрана: About, Scan, Upgrade, Move.
Клик по планете с реликвиями — всплывающее окно со списком реликвий.
Rename — окно ввода с полем и кнопками Ok / Cancel (Enter / Esc).

Размеры масштабируются под разрешение экрана. Звезду в кружке рисует скин: на видеокарте
(как в сканерах) или простым кругом в программном режиме.
"""
from __future__ import annotations

import io
import math
import os
import re

import pygame
import pygame.gfxdraw

from . import config
from .player import Player

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # папка проекта
ICON_DIR = os.path.join(ROOT, "assets", "icons")
FONT_PATH = os.path.join(ROOT, "assets", "fonts", "Onest-Light.ttf")

# Какой файл из assets/icons отвечает за какой значок. Нет файла — рисуется значок из кода.
ICON_FILES = {
    "credits": "credit.svg", "hydrogen": "hydrogen.svg", "crystals": "crystal.svg",
    "XP": "xp.svg", "BS": "bls.svg", "WS": "ws.svg", "QS": "qs.svg",
    "info": "info.svg",      # подложка кружков слева вверху (уровень и звезда)
    "stations": "stations.svg",   # кнопка окна станций
    "home": "home.svg",           # кнопка «домой» в системе БЗ
    # кнопки панели сканера БЗ (пока файлов нет — рисуются из кода)
    "about": "about.svg", "scan": "scan.svg", "upgrade": "upgrade.svg", "move": "move.svg",
    "relic": "relic.svg",         # реликвия в списке
}
INFO_RING_INNER = 44.5 / 47.5   # внутренний край обводки info.svg — доля радиуса значка


def _figma_inside_strokes(svg: str) -> str:
    """Figma экспортирует обводку «внутрь» как удвоенную толщину + маску той же формы.
    Маски pygame не поддерживает, поэтому убираем маску и делим толщину пополам —
    на глаз получается то же самое."""
    masks = dict(re.findall(r'<mask id="([^"]+)"[^>]*>\s*<path d="([^"]+)"', svg))

    def fix(m: re.Match) -> str:
        tag = m.group(0)
        mm = re.search(r'\smask="url\(#([^)]+)\)"', tag)
        d = re.search(r'\sd="([^"]+)"', tag)
        if not mm or not d or masks.get(mm.group(1)) != d.group(1):
            return tag
        tag = tag.replace(mm.group(0), "")
        return re.sub(r'stroke-width="([\d.]+)"', lambda w: f'stroke-width="{float(w.group(1)) / 2:g}"', tag)

    svg = re.sub(r"<path\b[^>]*/>", fix, svg)
    return re.sub(r"<mask\b.*?</mask>", "", svg, flags=re.S)


def _svg_at_size(svg: str, size: int) -> str:
    """Готовит SVG к растрированию ровно в size×size пикселей.

    Масштаб закладывается в само содержимое (<g transform="scale(...)">), а холст и viewBox
    делаются одинаковыми (size×size). Так результат не зависит от того, умеет ли версия
    SDL_image сама масштабировать viewBox: на разных компьютерах она ведёт себя по-разному.
    """
    m = re.search(r"<svg\b[^>]*>", svg)
    if not m:
        return svg
    tag = m.group(0)
    vb = re.search(r'viewBox="([^"]+)"', tag)
    if vb:
        minx, miny, vw, vh = (float(v) for v in vb.group(1).replace(",", " ").split())
    else:
        wm = re.search(r'\swidth="([\d.]+)', tag)
        hm = re.search(r'\sheight="([\d.]+)', tag)
        minx = miny = 0.0
        vw = float(wm.group(1)) if wm else 100.0
        vh = float(hm.group(1)) if hm else vw
    k = size / max(vw, vh)
    clean = re.sub(r'\s(width|height|viewBox)="[^"]*"', "", tag)
    new_tag = clean.replace("<svg", f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}"', 1)
    # по центру, если холст значка не квадратный
    dx = (size - vw * k) / 2 - minx * k
    dy = (size - vh * k) / 2 - miny * k
    body = svg[m.end():]
    body = body[: body.rfind("</svg>")] if "</svg>" in body else body
    return f'{svg[:m.start()]}{new_tag}<g transform="translate({dx:g} {dy:g}) scale({k:g})">{body}</g></svg>'


class Icons:
    """SVG-значки из assets/icons, растрируются под нужный размер (с кэшем)."""

    def __init__(self) -> None:
        self._src: dict[str, str | None] = {}
        self._cache: dict[tuple, pygame.Surface | None] = {}

    def _source(self, kind: str) -> str | None:
        if kind not in self._src:
            text = None
            name = ICON_FILES.get(kind)
            path = os.path.join(ICON_DIR, name) if name else None
            if path and os.path.exists(path):
                try:
                    with open(path, encoding="utf-8") as f:
                        text = _figma_inside_strokes(f.read())
                except OSError:
                    text = None
            self._src[kind] = text
        return self._src[kind]

    def get(self, kind: str, size: int) -> pygame.Surface | None:
        size = max(4, int(round(size)))
        key = (kind, size)
        if key not in self._cache:
            svg = self._source(kind)
            img = None
            if svg:
                svg = _svg_at_size(svg, size)
                try:
                    img = pygame.image.load(io.BytesIO(svg.encode("utf-8")), "icon.svg")
                    if img.get_size() != (size, size):          # страховка: подогнать размер
                        img = pygame.transform.smoothscale(img.convert_alpha(), (size, size))
                    try:
                        img = img.convert_alpha()
                    except pygame.error:
                        pass
                except (pygame.error, ValueError) as e:
                    print(f"[icons] не удалось загрузить {ICON_FILES.get(kind)}: {e}")
            if len(self._cache) > 200:
                self._cache.clear()
            self._cache[key] = img
        return self._cache[key]

    def draw(self, surf, kind: str, cx: float, cy: float, r: float):
        """Рисует значок с центром (cx, cy) и радиусом r.

        Размер всегда чётный, а центр — целый пиксель: тогда значок встаёт ровно по центру
        (у нечётного размера центр попадает между пикселями и картинка съезжает на полпикселя).
        Возвращает фактический центр (x, y) или None, если файла значка нет."""
        size = 2 * max(2, int(round(r)))
        img = self.get(kind, size)
        if img is None:
            return None
        center = (int(round(cx)), int(round(cy)))
        surf.blit(img, (center[0] - size // 2, center[1] - size // 2))
        return center


ICONS = Icons()

WHITE = (240, 244, 250)
DIM = (150, 150, 160)


def _fmt(n: int) -> str:
    """1000 → «1 000», 2641908 → «2 641 908»."""
    return f"{int(n):,}".replace(",", " ")


def _aa_circle(surf, x, y, r, color, width=1) -> None:
    x, y, r = round(x), round(y), round(r)
    for i in range(max(1, width)):
        if r - i > 0:
            pygame.gfxdraw.aacircle(surf, x, y, r - i, color)
    if width > 2:
        pygame.draw.circle(surf, color, (x, y), r, width)


def _filled_circle(surf, x, y, r, color) -> None:
    x, y, r = round(x), round(y), max(1, round(r))
    pygame.gfxdraw.filled_circle(surf, x, y, r, color)
    pygame.gfxdraw.aacircle(surf, x, y, r, color)


# --- значки ---------------------------------------------------------------------------
def draw_icon(surf, kind: str, cx: float, cy: float, r: float) -> None:
    """Значок: SVG из assets/icons, а если файла нет — простой значок из кода. r — радиус."""
    if ICONS.draw(surf, kind, cx, cy, r) is not None:
        return
    w = max(1, round(r * 0.13))
    if kind in config.CURRENCY_COLORS:
        col = config.CURRENCY_COLORS[kind]
        _filled_circle(surf, cx, cy, r, (14, 8, 12))
        _aa_circle(surf, cx, cy, r, col, w)
        if kind == "credits":           # монета: дуга «C»
            rect = pygame.Rect(0, 0, r * 1.05, r * 1.05)
            rect.center = (cx, cy)
            pygame.draw.arc(surf, col, rect, math.radians(40), math.radians(320), max(2, w + 1))
        elif kind == "hydrogen":        # атом водорода: ядро и орбита
            _aa_circle(surf, cx, cy, r * 0.55, col, max(1, w))
            _filled_circle(surf, cx, cy, r * 0.2, col)
        else:                           # кристалл: шестиугольник
            pts = [(cx + r * 0.55 * math.cos(math.radians(60 * i + 30)),
                    cy + r * 0.55 * math.sin(math.radians(60 * i + 30))) for i in range(6)]
            pygame.draw.polygon(surf, col, pts, max(2, w))
        return
    if kind == "modules":               # кнопка Modules: кружок и четыре ячейки
        col = config.UI_ACCENT
        _filled_circle(surf, cx, cy, r, (0, 0, 0))
        _aa_circle(surf, cx, cy, r, col, w)
        q = r * 0.2
        for dx in (-1, 1):
            for dy in (-1, 1):
                box = pygame.Rect(0, 0, round(q * 1.7), round(q * 1.7))
                box.center = (round(cx + dx * q * 1.1), round(cy + dy * q * 1.1))
                pygame.draw.rect(surf, col, box, max(1, w), border_radius=max(1, round(q * 0.3)))
        return
    if kind in ("cannon", "weak_cannon"):   # модуль-пушка: основание и ствол
        col = config.UI_ACCENT if kind == "cannon" else (255, 110, 90)
        lw = max(1, round(r * 0.12))
        pygame.draw.rect(surf, col, pygame.Rect(round(cx - r * 0.12), round(cy - r * 0.9), round(r * 0.24),
                                                round(r * 0.75)))
        if kind == "cannon":
            pygame.draw.rect(surf, col, pygame.Rect(round(cx - r * 0.38), round(cy - r * 0.8), round(r * 0.16),
                                                    round(r * 0.6)))
            pygame.draw.rect(surf, col, pygame.Rect(round(cx + r * 0.22), round(cy - r * 0.8), round(r * 0.16),
                                                    round(r * 0.6)))
        _aa_circle(surf, cx, cy + r * 0.12, r * 0.48, col, lw)
        _filled_circle(surf, cx, cy + r * 0.12, r * 0.2, col)
        return
    if kind == "ships":                 # флот: кружок и силуэт корабля
        col = config.UI_ACCENT
        _filled_circle(surf, cx, cy, r, (8, 12, 16))
        _aa_circle(surf, cx, cy, r, col, w)
        hull = [(cx + r * 0.5, cy), (cx - r * 0.38, cy - r * 0.34), (cx - r * 0.18, cy), (cx - r * 0.38, cy + r * 0.34)]
        pygame.draw.polygon(surf, col, hull)
        return
    if kind in ("stations", "home"):    # кнопки: кружок + простой рисунок
        col = config.UI_ACCENT
        _filled_circle(surf, cx, cy, r, (0, 0, 0))
        _aa_circle(surf, cx, cy, r, col, w)
        if kind == "home":
            pts = [(cx - r * 0.35, cy - r * 0.02), (cx, cy - r * 0.45), (cx + r * 0.35, cy - r * 0.02)]
            pygame.draw.lines(surf, col, False, pts, max(2, w))
            pygame.draw.lines(surf, col, False, [(cx - r * 0.3, cy), (cx - r * 0.3, cy + r * 0.4),
                                                 (cx + r * 0.3, cy + r * 0.4), (cx + r * 0.3, cy)], max(2, w))
        else:
            _aa_circle(surf, cx, cy, r * 0.32, col, max(1, w))
            for i in range(8):
                a = math.radians(45 * i)
                pygame.draw.line(surf, col, (cx + r * 0.38 * math.cos(a), cy + r * 0.38 * math.sin(a)),
                                 (cx + r * 0.5 * math.cos(a), cy + r * 0.5 * math.sin(a)), max(1, w))
        return
    if kind in ("about", "scan", "upgrade", "move", "jump", "load"):    # кнопки панелей
        _panel_icon(surf, kind, cx, cy, r, w)
        return
    if kind in ("relic", "relic_open"):  # жёлтый тетраэдр (открытый — изученная реликвия)
        _relic_icon(surf, cx, cy, r, kind == "relic_open")
        return
    if kind == "XP":                    # двойной шеврон вверх
        col = config.UI_ACCENT
        _aa_circle(surf, cx, cy, r, col, w)
        for dy in (-0.18, 0.22):
            pts = [(cx - r * 0.42, cy + r * (dy + 0.22)), (cx, cy + r * (dy - 0.2)),
                   (cx + r * 0.42, cy + r * (dy + 0.22))]
            pygame.draw.lines(surf, col, False, pts, max(2, w))
        return
    # очки звёзд: мини-звезда своего цвета
    star = {"BS": "blue", "WS": "white", "QS": "purple"}[kind]
    spec = config.STAR_TYPES[star]
    glow = spec["glow"]
    _filled_circle(surf, cx, cy, r, tuple(int(c * 0.22) for c in glow))
    _aa_circle(surf, cx, cy, r, glow, w)
    _filled_circle(surf, cx, cy, r * 0.45, spec["color"])
    if star == "purple":
        rect = pygame.Rect(0, 0, r * 1.5, r * 0.55)
        rect.center = (cx, cy)
        pygame.draw.ellipse(surf, (230, 170, 255), rect, 1)


def _panel_icon(surf, kind, cx, cy, r, w) -> None:
    """Значки панели сканера (временные, пока нет SVG): About, Scan, Upgrade, Move."""
    col = config.UI_ACCENT
    lw = max(2, w)
    if kind == "about":                         # «i»
        _filled_circle(surf, cx, cy - r * 0.36, max(1.5, r * 0.09), col)
        pygame.draw.line(surf, col, (cx, cy - r * 0.16), (cx, cy + r * 0.42), max(2, round(r * 0.14)))
    elif kind == "scan":                        # локатор: дуги и луч
        for k in (0.22, 0.42, 0.62):
            rect = pygame.Rect(0, 0, 2 * r * k, 2 * r * k)
            rect.center = (cx, cy)
            pygame.draw.arc(surf, col, rect, math.radians(-30), math.radians(210), lw)
        pygame.draw.line(surf, col, (cx, cy), (cx + r * 0.5 * math.cos(math.radians(-50)),
                                               cy - r * 0.5 * math.sin(math.radians(-50))), lw)
        _filled_circle(surf, cx, cy, max(1.5, r * 0.08), col)
    elif kind == "upgrade":                     # стрелка вверх с двумя шевронами
        for dy in (-0.22, 0.08):
            pts = [(cx - r * 0.38, cy + r * (dy + 0.2)), (cx, cy + r * (dy - 0.16)),
                   (cx + r * 0.38, cy + r * (dy + 0.2))]
            pygame.draw.lines(surf, col, False, pts, lw)
        pygame.draw.line(surf, col, (cx, cy - r * 0.05), (cx, cy + r * 0.48), lw)
    elif kind == "jump":                        # прыжок: кольцо врат и стрелка сквозь него
        rect = pygame.Rect(0, 0, r * 0.62, r * 1.1)
        rect.center = (cx + r * 0.12, cy)
        pygame.draw.ellipse(surf, col, rect, lw)
        pygame.draw.line(surf, col, (cx - r * 0.55, cy), (cx + r * 0.42, cy), lw)
        tip = (cx + r * 0.58, cy)
        pygame.draw.polygon(surf, col, [tip, (tip[0] - r * 0.26, cy - r * 0.18), (tip[0] - r * 0.26, cy + r * 0.18)])
    elif kind == "load":                        # погрузка: стрелка вниз в трюм
        pygame.draw.line(surf, col, (cx, cy - r * 0.52), (cx, cy + r * 0.05), lw)
        pygame.draw.polygon(surf, col, [(cx, cy + r * 0.2), (cx - r * 0.2, cy - r * 0.04), (cx + r * 0.2, cy - r * 0.04)])
        pygame.draw.lines(surf, col, False, [(cx - r * 0.45, cy + r * 0.05), (cx - r * 0.45, cy + r * 0.45),
                                             (cx + r * 0.45, cy + r * 0.45), (cx + r * 0.45, cy + r * 0.05)], lw)
    else:                                       # move: крест из четырёх стрелок
        a, h = r * 0.52, r * 0.16
        pygame.draw.line(surf, col, (cx - a, cy), (cx + a, cy), lw)
        pygame.draw.line(surf, col, (cx, cy - a), (cx, cy + a), lw)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            tip = (cx + dx * a, cy + dy * a)
            pygame.draw.polygon(surf, col, [tip, (tip[0] - dx * h * 1.4 - dy * h, tip[1] - dy * h * 1.4 - dx * h),
                                            (tip[0] - dx * h * 1.4 + dy * h, tip[1] - dy * h * 1.4 + dx * h)])


RELIC_COLOR = (255, 214, 90)


def _relic_icon(surf, cx, cy, r, opened: bool = False) -> None:
    """Реликвия: жёлтая двойная пирамида (тетраэдр сверху и его зеркало снизу) со свечением."""
    from .ships_view import draw_relic
    draw_relic(surf, cx, cy, r, opened)


def fmt_time(seconds: float) -> str:
    """Оставшееся время: «3d 04h», «2h 05m», «14m 05s» или «45s»."""
    t = max(0, int(math.ceil(seconds)))
    d, rest = divmod(t, 86400)
    hh, rest = divmod(rest, 3600)
    m, sec = divmod(rest, 60)
    if d:
        return f"{d}d {hh:02d}h"
    if hh:
        return f"{hh}h {m:02d}m"
    return f"{m}m {sec:02d}s" if m else f"{sec}s"


def fmt_duration(seconds: float) -> str:
    """Длительность для цен: «4h», «1d», «3d 12h», «45m»."""
    t = max(0, int(round(seconds)))
    d, rest = divmod(t, 86400)
    hh, rest = divmod(rest, 3600)
    m, sec = divmod(rest, 60)
    parts = [f"{d}d" if d else "", f"{hh}h" if hh else "", f"{m}m" if m else "", f"{sec}s" if sec and not d else ""]
    return " ".join(p for p in parts if p) or "0s"


def _fmt_short(n: int) -> str:
    """10000 → «10K», 1500000 → «1.5M»."""
    if n >= 1_000_000:
        v = n / 1_000_000
        return f"{v:.1f}".rstrip("0").rstrip(".") + "M"
    if n >= 10_000:
        v = n / 1000
        return f"{v:.1f}".rstrip("0").rstrip(".") + "K"
    return _fmt(n)


def star_spec(kind: str) -> dict:
    if kind == "home":
        return {"color": config.STAR_COLOR, "glow": config.STAR_GLOW_COLOR}
    return config.STAR_TYPES[kind]


class HudInfo:
    """Что показать в интерфейсе (собирает игра каждый кадр)."""

    def __init__(self, star_time=None, row="stations", white=None, stations=None, scanner=None, placing=None,
                 relics=None, ship=None, research=None, sector_scanner=None, shipyard=None, fleet=None,
                 picking=False, speedups=None, modules=None):
        self.star_time = star_time    # сколько осталось жить звезде текущей системы (БЗ) или None
        self.row = row                # "stations" — значок станций, "home" — кнопка домой, None
        self.white = white            # (название, осталось секунд) — найденная БЗ, или None
        self.stations = stations or {}   # built, limit, cost, build_time, affordable
        self.scanner = scanner        # панель сканера: state, level, таймеры, цены …
        self.placing = placing        # идёт выбор места для сканера: "build" / "move" / None
        self.relics = relics          # окно реликвий: (планета, строки реликвий, подсказка)
        self.ship = ship              # нижняя панель выделенного корабля (dict) или None
        self.research = research      # окно исследовательской станции (dict) или None
        self.sector_scanner = sector_scanner   # окно сканера секторов (dict) или None
        self.shipyard = shipyard      # окно верфи (dict) или None
        self.fleet = fleet            # (кораблей, вместимость верфи или None) — счётчик справа вверху
        self.picking = picking        # выбираем на карте сектор для сканера секторов
        self.speedups = speedups or {}  # ускорения за кристаллы: ключ таймера → (цена, хватает ли)
        self.modules = modules or []    # все модули игрока (окно Modules)


WINDOWS = ("player_dialog", "rename_dialog", "stations_window", "scanner_window", "place_panel", "relics_window",
           "ship_panel", "research_window", "sector_scanner_window", "shipyard_window", "modules_window",
           "module_row")
SHIP_ABOUT = {
    "battleship": "Heavy warship. Guards your fleet and stations.",
    "transport": "Carries cargo. Can load one relic from a White Star planet.",
    "miner": "Mines hydrogen from asteroids.",
}
SCANNER_TABS = ("about", "scan", "upgrade", "move")
ABOUT_TEXT = (
    "The White Star Scanner searches the nearby space for White Stars.",
    "A found star lives for a limited time and then turns into a supernova.",
    "Ships at the scanner can jump to the star's gate and back.",
    "Higher scanner levels find bigger stars: more sector rings.",
    "Crumbling ice planets of a White Star hold ancient relics.",
)


class UI:
    def __init__(self) -> None:
        self._fonts: dict[int, pygame.font.Font] = {}
        self.player_open = False
        self.rename_open = False
        self.rename_text = ""
        self.rename_error = False
        self.stations_open = False             # окно SPACE STATIONS
        self.scanner_open = False              # панель сканера БЗ
        self.scanner_tab = "scan"              # вкладка панели: about / scan / upgrade
        self.relics_open = None                # название планеты, чьи реликвии показаны, или None
        self.research_open = False             # окно исследовательской станции
        self.ship_about = False                # в панели корабля раскрыт About
        self.rects: dict[str, pygame.Rect] = {}
        self.star_slot = None                  # (cx, cy, r_inner) — звезда текущей системы
        # Значки, которые рисует видеокарта поверх интерфейса:
        # (что: "star"/"station", тип звезды, cx, cy, r, хозяин: имя окна или None)
        self.gl_items: list[tuple] = []
        self._gl_ok: dict = {}                 # с прошлого кадра: можно ли рисовать значок на видеокарте
        self._gl_pending: dict = {}
        self.on_rename = None                  # колбэк: on_rename(new_name)
        self.on_build = None                   # колбэк: выбрана станция для постройки
        self.on_cancel_place = None            # колбэк: отмена выбора места
        self.on_scan = None                    # колбэк: START SCANNING
        self.on_upgrade = None                 # колбэк: UPGRADE
        self.on_speedup = None                 # колбэк: ускорить улучшение за кристаллы
        self.on_move = None                    # колбэк: Move — перенести сканер
        self.on_leave = None                   # колбэк: Leave White Star — досрочный выход
        self.on_ship_move = None               # колбэк: Move в панели корабля
        self.on_ship_move_cancel = None        # колбэк: отмена Move
        self.on_relic = None                   # колбэк: клик по реликвии (индекс) в окне планеты
        self._leave_armed = 0                  # до какого момента (мс) ждём подтверждения выхода
        self.on_ship_jump = None               # колбэк: Jump в панели корабля (после подтверждения)
        self.on_ship_load = None               # колбэк: Load — окно реликвий планеты для этого корабля
        self._jump_armed = (None, 0)           # (id корабля, до какого момента мс) — ждём подтверждения
        self._ship_id = None                   # id корабля в нижней панели
        self.on_research_open = None           # колбэк: Open изученной реликвии (индекс места)
        self.on_research_add_slot = None       # колбэк: докупить место в очереди
        self.research_sel = None               # выбранное место очереди (индекс) в окне станции
        self.sector_scanner_open = None        # id сканера секторов, чьё окно открыто, или None
        self.shipyard_open = False             # окно верфи
        self.on_sector_pick = None             # колбэк: Scan в окне сканера секторов (id сканера)
        self.on_shipyard_upgrade = None        # колбэк: Upgrade в окне верфи
        self.on_sector_speedup = None          # колбэк: ускорить открытие сектора за кристаллы (id)
        self.on_speedup_key = None             # колбэк: ускорить любой таймер за кристаллы (ключ)
        self.on_produce_ship = None            # колбэк: заложить корабль на верфи (тип)
        self.ship_view = None                  # спрайты кораблей (для окна верфи)
        self.modules_open = False              # окно Modules (кнопка слева внизу)
        self._speedups = {}
        self.on_home = None                    # колбэк: кнопка «домой»
        self.on_white = None                   # колбэк: клик по значку найденной БЗ

    @property
    def gl_star_ok(self) -> bool:
        """Звезду текущей системы можно рисовать на видеокарте (её не закрывает окно)."""
        return all(ok for key, ok in self._gl_ok.items() if key[:2] == ("star", "current"))

    def end_frame(self) -> None:
        """Конец кадра (после всех отрисовок интерфейса): запомнить, какие значки закрыты окнами.
        Интерфейс рисуется за кадр дважды (режим OpenGL) — решение должно быть одинаковым."""
        self._gl_ok = self._gl_pending

    # --- вспомогательное --------------------------------------------------------------
    def font(self, size: float) -> pygame.font.Font:
        size = max(10, int(size))
        if size not in self._fonts:
            try:
                self._fonts[size] = pygame.font.Font(FONT_PATH, size)
            except (OSError, FileNotFoundError):
                self._fonts[size] = pygame.font.Font(None, size)   # шрифта нет — встроенный
        return self._fonts[size]

    def text(self, surf, txt, size, color, pos, anchor="topleft") -> pygame.Rect:
        img = self.font(size).render(txt, True, color)
        rect = img.get_rect(**{anchor: (round(pos[0]), round(pos[1]))})
        surf.blit(img, rect)
        return rect

    @staticmethod
    def scale(size) -> float:
        return max(0.75, min(2.2, min(size) / 1000))

    def _panel(self, surf, rect: pygame.Rect, s: float) -> None:
        panel = pygame.Surface(rect.size, pygame.SRCALPHA)
        rad = round(12 * s)
        pygame.draw.rect(panel, config.UI_PANEL_BG, panel.get_rect(), border_radius=rad)
        pygame.draw.rect(panel, (*config.UI_ACCENT, 200), panel.get_rect(), max(1, round(1.5 * s)),
                         border_radius=rad)
        surf.blit(panel, rect)

    # --- отрисовка ---------------------------------------------------------------------
    def draw(self, surf, player: Player, system, skin, renderer, time_s: float, mouse,
             info: HudInfo | None = None) -> None:
        if not config.SHOW_PLAYER_HUD:
            return
        info = info or HudInfo()
        self._speedups = info.speedups
        w, h = surf.get_size()
        s = self.scale((w, h))
        self.rects = {}
        self.gl_items = []
        gl = getattr(skin, "draws_hud_star", False)
        m = 18 * s
        r = 30 * s
        bw = max(2, round(2.5 * s))
        step = 2 * r + 12 * s

        # Кружок уровня + ник
        cx, cy = round(m + r), round(m + r)
        self._circle_base(surf, cx, cy, r, bw)
        lvl = str(player.level)
        self.text(surf, lvl, (30 if len(lvl) < 3 else 25) * s, config.UI_ACCENT, (cx, cy + 1), "center")
        name_rect = self.text(surf, player.nickname, 34 * s, config.UI_ACCENT, (cx + r + 12 * s, cy), "midleft")
        self.rects["level"] = pygame.Rect(cx - r, cy - r, 2 * r, 2 * r)
        self.rects["nickname"] = name_rect.inflate(8 * s, 8 * s)

        # Кружок звезды текущей системы + название (у БЗ — и время до сверхновой)
        y = round(cy + step)
        (scx, scy), r_in = self._star_circle(surf, renderer, system.kind, cx, y, r, bw, gl, "current")
        self.star_slot = (scx, scy, r_in)
        self.rects["star"] = pygame.Rect(cx - r, y - r, 2 * r, 2 * r)
        if info.star_time is None:
            self.text(surf, system.star.name, 27 * s, config.UI_STAR_NAME, (cx + r + 12 * s, y), "midleft")
        else:
            self._two_lines(surf, s, system.star.name, fmt_time(info.star_time), cx + r + 12 * s, y)

        # Станции (дома) или кнопка домой (в системе БЗ)
        y = round(y + step)
        if info.row in ("stations", "home"):
            key = "stations" if info.row == "stations" else "home_btn"
            draw_icon(surf, "stations" if info.row == "stations" else "home", cx, y, r)
            self.rects[key] = pygame.Rect(cx - r, y - r, 2 * r, 2 * r)
            stations_y = y
            # Найденная БЗ (пока жива): значок, название, время
            if info.white is not None and info.row == "stations":
                y = round(y + step)
                self._star_circle(surf, renderer, "white", cx, y, r, bw, gl, "white_row")
                t = self._two_lines(surf, s, info.white[0], fmt_time(info.white[1]), cx + r + 12 * s, y)
                self.rects["white_row"] = pygame.Rect(cx - r, y - r, 2 * r, 2 * r).union(t)

        # Валюты справа: «число значок»
        ir = 22 * s
        for i, key in enumerate(("credits", "hydrogen", "crystals")):
            icy = m + ir + i * (2 * ir + 12 * s)
            icx = w - m - ir
            draw_icon(surf, key, icx, icy, ir)
            t = self.text(surf, _fmt(player.currencies[key]), 32 * s, config.CURRENCY_COLORS[key],
                          (icx - ir - 12 * s, icy + 1), "midright")
            self.rects[key] = t.union(pygame.Rect(icx - ir, icy - ir, 2 * ir, 2 * ir))
        # Корабли: «есть / вмещает верфь» под кристаллами
        if info.fleet is not None:
            n, cap = info.fleet
            icy = m + ir + 3 * (2 * ir + 12 * s)
            icx = w - m - ir
            draw_icon(surf, "ships", icx, icy, ir)
            label = f"{n}/{cap}" if cap is not None else f"{n}/—"
            col = config.UI_DANGER if (cap is not None and n > cap) else config.UI_ACCENT
            t = self.text(surf, label, 32 * s, col, (icx - ir - 12 * s, icy + 1), "midright")
            self.rects["fleet"] = t.union(pygame.Rect(icx - ir, icy - ir, 2 * ir, 2 * ir))

        # Модули: кнопка слева внизу
        mby = round(h - m - r)
        draw_icon(surf, "modules", cx, mby, r)
        self.rects["modules_btn"] = pygame.Rect(cx - r, mby - r, 2 * r, 2 * r)
        self.text(surf, "Modules", 22 * s, config.UI_ACCENT, (cx + r + 12 * s, mby), "midleft")

        # Окна
        if info.row != "stations":
            self.stations_open = False
        if info.scanner is None:
            self.scanner_open = False
        if self.stations_open:
            self._draw_stations(surf, renderer, s, (cx + r + 14 * s, stations_y - r), info, mouse, gl)
        if info.relics is None:
            self.relics_open = None
        if info.research is None:
            self.research_open = False
        if info.ship is not None and not info.placing and not info.picking:
            self._draw_ship_panel(surf, s, info.ship, mouse)
        if self.scanner_open:
            self._draw_scanner(surf, renderer, s, info.scanner, mouse, gl)
        if self.relics_open is not None:
            self._draw_relics(surf, s, info.relics, mouse)
        if self.research_open:
            self._draw_research(surf, s, info.research, mouse)
        if info.sector_scanner is None:
            self.sector_scanner_open = None
        if info.shipyard is None:
            self.shipyard_open = False
        if self.sector_scanner_open is not None:
            self._draw_sector_scanner(surf, s, info.sector_scanner, mouse)
        if self.shipyard_open:
            self._draw_shipyard(surf, s, info.shipyard, mouse)
        if info.placing:
            self._draw_place_panel(surf, s, mouse, info.placing)
        elif info.picking:
            self._draw_place_panel(surf, s, mouse, "sector")
        if self.modules_open:
            self._draw_modules(surf, s, info.modules, (m, mby - r - 12 * s), mouse)
        if self.player_open:
            self._draw_player_dialog(surf, player, s, (m, self.rects["star"].bottom + 14 * s), mouse)
        if self.rename_open:
            self._draw_rename(surf, s, time_s, mouse)

        # Значки на видеокарте рисуются поверх интерфейса — только не закрытые чужим окном.
        self._gl_pending = {}
        for item in self.gl_items:
            kind_, star_kind, x, y_, rr, owner = item
            if star_kind == "black" and kind_ == "star":   # диск дыры вылезает за кружок
                rr *= config.BLACK_HOLE.get("hud_overflow", 1.0)
            box = pygame.Rect(0, 0, 2 * rr, 2 * rr)
            box.center = (x, y_)
            in_window = owner in WINDOWS
            blocked = any(self.rects.get(k) and k != owner and self.rects[k].colliderect(box)
                          for k in WINDOWS)
            # окно, открытое поверх своего значка (например, переименование над окном станций)
            if in_window and "rename_dialog" in self.rects and self.rects["rename_dialog"].colliderect(box):
                blocked = True
            self._gl_pending[self._gl_key(item)] = not blocked

    @staticmethod
    def _gl_key(item) -> tuple:
        return item[0], item[5], item[1]       # (что, хозяин/метка, тип звезды)

    def gl_visible(self, item) -> bool:
        return self._gl_ok.get(self._gl_key(item), True)

    def _gl_or_software(self, surf, renderer, what, kind, cx, cy, r, owner, gl, tag=None) -> None:
        """Значок на видеокарте (если скин умеет и его не перекрывает окно) или программно.
        owner — окно, которому принадлежит значок (его это окно не «перекрывает»);
        tag — метка значка вне окон (например, "current")."""
        key_owner = tag if tag is not None else owner
        item = (what, kind, cx, cy, r, key_owner)
        use_gl = gl and self._gl_ok.get(self._gl_key(item), True)
        self.gl_items.append(item)
        if not use_gl:
            if what == "star":
                self._software_star(surf, renderer, kind, cx, cy, r)
            else:
                self._software_station(surf, renderer, kind, cx, cy, r)

    def _star_circle(self, surf, renderer, kind, cx, cy, r, bw, gl, tag):
        """Кружок (info.svg) со звездой типа kind внутри. Возвращает (центр, внутренний радиус)."""
        center = self._circle_base(surf, cx, cy, r, bw)
        if center is not None:
            cx, cy = center                       # звезда — ровно в центр кольца, куда оно легло
            r_in = int(round(r)) * INFO_RING_INNER
        else:
            r_in = r - bw
        self._gl_or_software(surf, renderer, "star", kind, cx, cy, r_in, None, gl, tag=tag)
        if center is None:
            _aa_circle(surf, cx, cy, r, config.UI_ACCENT, bw)
        return (cx, cy), r_in

    def _two_lines(self, surf, s, top: str, bottom: str, x, cy) -> pygame.Rect:
        """Название и время друг под другом — вместе не выше кружка значка."""
        f1, f2 = self.font(24 * s), self.font(20 * s)
        h1, h2 = f1.get_ascent() + 2, f2.get_ascent() + 2
        y0 = cy - (h1 + h2) / 2
        a = self.text(surf, top, 24 * s, config.UI_STAR_NAME, (x, y0 - (f1.get_height() - h1) * 0.35))
        b = self.text(surf, bottom, 20 * s, config.UI_STAR_NAME, (x, y0 + h1 - (f2.get_height() - h2) * 0.35))
        return a.union(b)

    @staticmethod
    def _circle_base(surf, cx, cy, r, bw):
        """Подложка кружка: info.svg (возвращает его центр), а без него — заливка и обводка
        из кода (возвращает None)."""
        center = ICONS.draw(surf, "info", cx, cy, r)
        if center is not None:
            return center
        _filled_circle(surf, cx, cy, r, config.UI_CIRCLE_FILL)
        _aa_circle(surf, cx, cy, r, config.UI_ACCENT, bw)
        return None

    def _software_star(self, surf, renderer, kind, cx, cy, r_in) -> None:
        """Звезда в кружке без видеокарты: свечение + диск, обрезанные по кругу."""
        size = int(r_in * 2) + 2
        tmp = pygame.Surface((size, size), pygame.SRCALPHA)
        c = size / 2
        spec = star_spec(kind)
        sr = r_in * (0.45 if kind == "purple" else 0.62)
        renderer.blit_glow(tmp, spec["glow"], c, c, r_in * 1.4)
        renderer.circle(tmp, c, c, sr, spec["color"])
        mask = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.circle(mask, (255, 255, 255, 255), (c, c), r_in)
        tmp.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surf.blit(tmp, (cx - c, cy - c))

    @staticmethod
    def _hex(cx, cy, r):
        return [(cx + r * math.cos(math.radians(60 * i)), cy + r * math.sin(math.radians(60 * i)))
                for i in range(6)]

    def _software_station(self, surf, renderer, kind, cx, cy, r) -> None:
        pts = self._hex(cx, cy, r)
        pygame.draw.polygon(surf, config.STATION_FILL, pts)
        spec = star_spec(kind)
        renderer.blit_glow(surf, spec["glow"], cx, cy, r * 0.82)
        renderer.circle(surf, cx, cy, r * config.STATION_STAR_SIZE, spec["color"])

    def _station_icon(self, surf, renderer, kind, cx, cy, r, owner, gl) -> None:
        """Мини-станция (как на карте): корпус и звезда — видеокарта, рамка — здесь."""
        self._gl_or_software(surf, renderer, "station", kind, cx, cy, r * 0.94, owner, gl)
        pygame.draw.aalines(surf, config.STATION_OUTLINE, True, self._hex(cx, cy, r))

    def _speedup_btn(self, surf, s, rect, key: str, mouse, label: str = "SPEED UP") -> bool:
        """Кнопка ускорения таймера key за кристаллы. Рисует, только если таймер идёт;
        возвращает, нарисована ли."""
        sp = self._speedups.get(key)
        if sp is None:
            return False
        cost, ok = sp
        self._button(surf, s, rect, label, mouse, enabled=ok, icon="crystals", value=_fmt(cost))
        if ok:
            self.rects[f"speedup:{key}"] = rect
        return True

    def _button(self, surf, s, rect, label, mouse, enabled=True, icon=None, value=None, progress=None,
                danger=False):
        """Кнопка с рамкой: текст (и значок с числом справа). progress — заливка 0..1.
        danger — красноватая (необратимое действие)."""
        rad = round(8 * s)
        hover = enabled and mouse is not None and rect.collidepoint(mouse)
        col = (config.UI_DANGER if danger else config.UI_ACCENT) if enabled else (90, 110, 120)
        if hover:
            pygame.draw.rect(surf, (52, 26, 30) if danger else (30, 44, 52), rect, border_radius=rad)
        if progress is not None:
            fill = rect.copy()
            fill.width = max(0, round(rect.width * max(0.0, min(1.0, progress))))
            if fill.width > 0:
                pygame.draw.rect(surf, (26, 52, 64), fill, border_radius=rad)
        pygame.draw.rect(surf, col, rect, max(1, round(2 * s)), border_radius=rad)
        f = self.font(22 * s)
        parts = [f.render(label, True, WHITE if enabled else DIM)]
        ir = 11 * s
        total = parts[0].get_width()
        vimg = None
        if icon is not None:
            vimg = f.render(str(value), True, WHITE if enabled else DIM)
            total += 14 * s + 2 * ir + 6 * s + vimg.get_width()
        x = rect.centerx - total / 2
        surf.blit(parts[0], parts[0].get_rect(midleft=(round(x), rect.centery)))
        if icon is not None:
            x += parts[0].get_width() + 14 * s
            draw_icon(surf, icon, x + ir, rect.centery, ir)
            x += 2 * ir + 6 * s
            surf.blit(vimg, vimg.get_rect(midleft=(round(x), rect.centery)))

    def _draw_stations(self, surf, renderer, s, topleft, info: HudInfo, mouse, gl) -> None:
        """Окно SPACE STATIONS: станции для постройки (больше трёх — в две колонки)."""
        entries = info.stations or []
        pad = 20 * s
        hex_r = 34 * s
        title_f = self.font(26 * s)
        name_f, line_f = self.font(24 * s), self.font(19 * s)
        ir = 11 * s
        lh = line_f.get_linesize()
        right_w = 0
        for e in entries:
            lines = [f"time: {fmt_duration(e.get('build_time', 0))}", e.get("text", "")]
            right_w = max([right_w, name_f.size(e["title"])[0]] + [line_f.size(t)[0] for t in lines]
                          + [2 * ir + 8 * s + line_f.size(_fmt(e.get("cost", 0)))[0]])
        left_w = 2 * hex_r
        right_h = name_f.get_linesize() + 4 * s + lh * 3
        left_h = 2 * hex_r + 8 * s + line_f.get_linesize() + self.font(22 * s).get_linesize()
        entry_h = max(right_h, left_h)
        gap = 18 * s
        cols = 2 if len(entries) > 3 else 1
        rows = math.ceil(len(entries) / cols) if entries else 0
        col_w = left_w + 22 * s + right_w
        col_gap = 30 * s
        width = pad * 2 + max(cols * col_w + (cols - 1) * col_gap, title_f.size("SPACE STATIONS")[0])
        height = pad + title_f.get_linesize() + 16 * s + rows * (entry_h + gap) - gap + pad
        rect = pygame.Rect(round(topleft[0]), round(topleft[1]), round(width), round(height))
        sw, sh = surf.get_size()
        rect.bottom = min(rect.bottom, sh - round(10 * s))
        self.rects["stations_window"] = rect
        self._panel(surf, rect, s)
        self.text(surf, "SPACE STATIONS", 26 * s, WHITE, (rect.centerx, rect.y + pad), "midtop")
        top = rect.y + pad + title_f.get_linesize() + 16 * s
        from .render import CUSTOM_STATIONS, draw_custom_station
        for i, e in enumerate(entries):
            row, col = divmod(i, cols)
            x0 = rect.x + pad + col * (col_w + col_gap)
            y0 = top + row * (entry_h + gap)
            entry = pygame.Rect(round(x0 - pad * 0.5), round(y0 - 6 * s), round(col_w + pad),
                                round(entry_h + 12 * s))
            built, limit = e.get("built", 0), e.get("limit", 1)
            if built < limit and e.get("affordable", False):
                self.rects[f"build_{e['key']}"] = entry
                if mouse is not None and entry.collidepoint(mouse):
                    pygame.draw.rect(surf, (30, 44, 52), entry, border_radius=round(8 * s))
            hx, hy = x0 + hex_r, y0 + hex_r
            if e.get("icon") in CUSTOM_STATIONS:
                draw_custom_station(surf, e["icon"], hx, hy, hex_r * 0.94)
                pygame.draw.aalines(surf, config.STATION_OUTLINE, True, self._hex(hx, hy, hex_r))
            else:
                self._station_icon(surf, renderer, e.get("icon", "white"), hx, hy, hex_r, "stations_window", gl)
            yy = y0 + 2 * hex_r + 8 * s
            t = self.text(surf, "BUILT", 19 * s, DIM, (hx, yy), "midtop")
            self.text(surf, f"{built}/{limit}", 22 * s, WHITE, (hx, t.bottom), "midtop")
            x = x0 + left_w + 22 * s
            yy = y0
            self.text(surf, e["title"], 24 * s, WHITE, (x, yy))
            yy += name_f.get_linesize() + 4 * s
            for line in (f"time: {fmt_duration(e.get('build_time', 0))}", e.get("text", "")):
                self.text(surf, line, 19 * s, config.UI_ACCENT, (x, yy))
                yy += lh
            if built >= limit:
                self.text(surf, "MAX", 19 * s, DIM, (x, yy + lh / 2), "midleft")
                continue
            draw_icon(surf, "credits", x + ir, yy + lh / 2, ir)
            cost_col = config.UI_ACCENT if e.get("affordable", False) else (255, 120, 120)
            self.text(surf, _fmt(e.get("cost", 0)), 19 * s, cost_col, (x + 2 * ir + 8 * s, yy + lh / 2), "midleft")

    def _draw_place_panel(self, surf, s, mouse, mode="build") -> None:
        """Внизу экрана: «SELECT PLACEMENT SITE FOR THE / WHITE STAR SCANNER» и Cancel."""
        w, h = surf.get_size()
        f = self.font(24 * s)
        first = "SELECT A NEW SITE FOR THE" if mode == "move" else "SELECT PLACEMENT SITE FOR THE"
        names = {"research": "RESEARCH STATION", "sr_scanner": "SHORT RANGE SCANNER",
                 "lr_scanner": "LARGE RANGE SCANNER", "shipyard": "SHIPYARD"}
        lines = [first, names.get(mode, "WHITE STAR SCANNER")]
        if mode == "sector":
            lines = ["SELECT A SECTOR", "TO EXPLORE"]
        pad = 18 * s
        btn_w, btn_h = 130 * s, 40 * s
        width = max(f.size(t)[0] for t in lines) + 2 * pad
        height = pad + f.get_linesize() * 2 + 14 * s + btn_h + pad
        rect = pygame.Rect(0, 0, round(width), round(height))
        rect.midbottom = (w // 2, round(h - 24 * s))
        self.rects["place_panel"] = rect
        self._panel(surf, rect, s)
        y = rect.y + pad
        for t in lines:
            self.text(surf, t, 24 * s, WHITE, (rect.centerx, y), "midtop")
            y += f.get_linesize()
        btn = pygame.Rect(0, 0, round(btn_w), round(btn_h))
        btn.midtop = (rect.centerx, round(y + 14 * s))
        self._button(surf, s, btn, "Cancel", mouse)
        self.rects["place_cancel"] = btn

    def _wrap(self, text: str, size: float, width: float) -> list[str]:
        f = self.font(size)
        lines, cur = [], ""
        for word in text.split():
            t = f"{cur} {word}".strip()
            if f.size(t)[0] <= width or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines

    @staticmethod
    def _float_rect(surf, width, height) -> pygame.Rect:
        """Всплывающее окно: в фиксированном месте экрана (по центру), к объекту не привязано."""
        w, h = surf.get_size()
        rect = pygame.Rect(0, 0, round(width), round(height))
        rect.center = (w // 2, h // 2)
        return rect

    def open_scanner(self, tab: str = "scan") -> None:
        """Клик по сканеру БЗ: панель с вкладками About / Scan / Upgrade (и кнопкой Move)."""
        self.stations_open = self.player_open = self.research_open = self.shipyard_open = False
        self.relics_open = self.sector_scanner_open = None
        self.scanner_open = True
        self.scanner_tab = tab

    def open_relics(self, planet_name: str) -> None:
        """Клик по планете с реликвиями: всплывающее окно со списком."""
        self.stations_open = self.player_open = self.scanner_open = self.research_open = False
        self.shipyard_open = False
        self.sector_scanner_open = None
        self.relics_open = planet_name

    def _draw_scanner(self, surf, renderer, s, sc: dict, mouse, gl) -> None:
        """Плавающая панель сканера БЗ: заголовок с уровнем, 4 кнопки-значка
        (About, Scan, Upgrade, Move) и содержимое выбранной вкладки."""
        pad = 20 * s
        width = 440 * s
        inner = width - 2 * pad
        f_title, f_small, f_text = self.font(25 * s), self.font(17 * s), self.font(18 * s)
        tab = self.scanner_tab if self.scanner_tab in SCANNER_TABS[:3] else "scan"
        state = sc.get("state")
        icon_r = 23 * s
        star_r = 40 * s
        btn_h = 44 * s
        # высота содержимого
        if tab == "about":
            about = [ln for par in ABOUT_TEXT for ln in self._wrap(par, 18 * s, inner)]
            body_h = len(about) * f_text.get_linesize()
        elif tab == "scan":
            hint = "Select a ship at the scanner and press Jump in its panel" if state == "found" else None
            hint_lines = self._wrap(hint, 16 * s, inner) if hint else []
            sp_key = {"building": "ws_build", "scanning": "ws_scan", "upgrading": "ws_upgrade"}.get(state)
            sp_key = sp_key if sp_key in self._speedups else None
            body_h = (2 * star_r + 8 * s + f_small.get_linesize() * 2 + 14 * s + btn_h
                      + (8 * s + len(hint_lines) * self.font(16 * s).get_linesize() if hint_lines else 0)
                      + (12 * s + btn_h if state == "found" else 0) + (10 * s + btn_h if sp_key else 0))
        else:
            body_h = f_text.get_linesize() * 5 + 16 * s + btn_h + (10 * s + btn_h if sc.get("upgrading") else 0)
        height = (pad + f_title.get_linesize() + f_small.get_linesize() + 14 * s + 2 * icon_r + 6 * s
                  + f_small.get_linesize() + 14 * s + 1 + 14 * s + body_h + pad)
        rect = self._float_rect(surf, width, height)
        self.rects["scanner_window"] = rect
        self._panel(surf, rect, s)
        y = rect.y + pad
        self.text(surf, "WHITE STAR SCANNER", 25 * s, WHITE, (rect.centerx, y), "midtop")
        y += f_title.get_linesize()
        lvl = f"LEVEL {sc.get('level', 1)}" + ("  ·  MAX" if sc.get("level", 1) >= sc.get("max_level", 10) else "")
        self.text(surf, lvl, 17 * s, config.UI_ACCENT, (rect.centerx, y), "midtop")
        y += f_small.get_linesize() + 14 * s
        # кнопки-значки
        n = len(SCANNER_TABS)
        step = inner / n
        cy_ = y + icon_r
        for i, name in enumerate(SCANNER_TABS):
            cx_ = rect.x + pad + step * (i + 0.5)
            hit = pygame.Rect(0, 0, round(step - 6 * s), round(2 * icon_r + 6 * s + f_small.get_linesize()))
            hit.midtop = (round(cx_), round(y))
            enabled = name != "move" or sc.get("can_move", False)
            active = name == tab
            hover = enabled and mouse is not None and hit.collidepoint(mouse)
            fill = (34, 58, 70) if active else ((26, 40, 48) if hover else (0, 0, 0))
            _filled_circle(surf, cx_, cy_, icon_r, fill)
            _aa_circle(surf, cx_, cy_, icon_r, config.UI_ACCENT if enabled else (90, 110, 120),
                       max(1, round((2.5 if active else 1.5) * s)))
            draw_icon(surf, name, cx_, cy_, icon_r)
            self.text(surf, name.capitalize(), 16 * s, WHITE if active else (DIM if enabled else (90, 96, 104)),
                      (cx_, cy_ + icon_r + 6 * s), "midtop")
            if enabled:
                self.rects[f"tab_{name}"] = hit
        y = cy_ + icon_r + 6 * s + f_small.get_linesize() + 14 * s
        pygame.draw.line(surf, (60, 80, 92), (rect.x + pad, round(y)), (rect.right - pad, round(y)), 1)
        y += 14 * s
        btn = pygame.Rect(0, 0, round(inner), round(btn_h))
        if tab == "about":
            for ln in about:
                self.text(surf, ln, 18 * s, (200, 208, 218), (rect.x + pad, y))
                y += f_text.get_linesize()
        elif tab == "scan":
            self._gl_or_software(surf, renderer, "star", "white", rect.centerx, round(y + star_r), star_r,
                                 "scanner_window", gl)
            y += 2 * star_r + 8 * s
            label = "WHITE STAR" if state != "found" else \
                f"WHITE STAR  {sc.get('star_name', '')}  ·  LEVEL {sc.get('star_level', 1)}"
            self.text(surf, label, 17 * s, DIM, (rect.centerx, y), "midtop")
            y += f_small.get_linesize()
            rings, planets = sc.get("rings", 1), sc.get("planets", 2)
            self.text(surf, f"Finds stars: {rings} sector ring{'s' if rings > 1 else ''}, {planets} planets", 17 * s,
                      config.UI_ACCENT, (rect.centerx, y), "midtop")
            y += f_small.get_linesize() + 14 * s
            btn.midtop = (rect.centerx, round(y))
            if state == "building":
                self._button(surf, s, btn, f"BUILDING  {fmt_time(sc.get('build_left', 0))}", mouse, enabled=False)
            elif state == "scanning":
                left = sc.get("scan_left", 0)
                total = max(1e-6, sc.get("scan_time", 1))
                self._button(surf, s, btn, f"SCANNING  {fmt_time(left)}", mouse, enabled=False,
                             progress=1 - left / total)
            elif state == "found":
                self._button(surf, s, btn, f"FOUND  ·  {fmt_time(sc.get('life_left', 0))}", mouse, enabled=False)
            elif state == "upgrading":
                self._button(surf, s, btn, f"UPGRADING  {fmt_time(sc.get('upgrade_left', 0))}", mouse,
                             enabled=False)
            else:
                enough = sc.get("affordable", True)
                self._button(surf, s, btn, "START SCANNING", mouse, enabled=enough, icon="hydrogen",
                             value=_fmt(sc.get("cost", 0)))
                if enough:
                    self.rects["scan_btn"] = btn
            y = btn.bottom
            if sp_key:
                sb = btn.copy()
                sb.top = round(y + 10 * s)
                self._speedup_btn(surf, s, sb, sp_key, mouse)
                y = sb.bottom
            if hint_lines:
                y += 8 * s
                for ln in hint_lines:
                    self.text(surf, ln, 16 * s, DIM, (rect.centerx, y), "midtop")
                    y += self.font(16 * s).get_linesize()
            if state == "found":                         # досрочный выход (по второму клику)
                lb = btn.copy()
                lb.top = round(y + 12 * s)
                armed = pygame.time.get_ticks() < self._leave_armed
                self._button(surf, s, lb, "CLICK AGAIN TO LEAVE" if armed else "LEAVE WHITE STAR", mouse,
                             danger=True)
                self.rects["leave_btn"] = lb
        else:
            self._draw_upgrade_tab(surf, s, sc, rect, y, inner, btn, mouse)

    def _draw_upgrade_tab(self, surf, s, sc, rect, y, inner, btn, mouse) -> None:
        f_text = self.font(18 * s)
        lh = f_text.get_linesize()
        level = sc.get("level", 1)
        x0, x1 = rect.x + (rect.width - inner) / 2, rect.x + (rect.width + inner) / 2
        if sc.get("next_cost") is None:
            self.text(surf, f"Level {level} — maximum", 18 * s, WHITE, (x0, y))
            self.text(surf, f"Sector rings of found stars: {sc.get('rings', 1)}", 18 * s, DIM, (x0, y + lh))
            self.text(surf, f"Planets: {sc.get('planets', 2)}", 18 * s, DIM, (x0, y + 2 * lh))
            self.text(surf, f"Scan cost: {_fmt(sc.get('cost', 0))} hydrogen", 18 * s, DIM, (x0, y + 3 * lh))
            y += lh * 5 + 16 * s
            btn.midtop = (rect.centerx, round(y))
            self._button(surf, s, btn, "MAX LEVEL", mouse, enabled=False)
            return
        rows = [("Level", f"{level}  →  {level + 1}"),
                ("Sector rings", f"{sc.get('rings', 1)}  →  {sc.get('next_rings', 1)}"),
                ("Planets", f"{sc.get('planets', 2)}  →  {sc.get('next_planets', 2)}"),
                ("Scan cost (hydrogen)", f"{_fmt(sc.get('cost', 0))}  →  {_fmt(sc.get('next_scan_cost') or 0)}"),
                ("Upgrade time", fmt_duration(sc.get("upgrade_time", 0)))]
        for k, v in rows:
            self.text(surf, k, 18 * s, DIM, (x0, y))
            self.text(surf, v, 18 * s, WHITE, (x1, y), "topright")
            y += lh
        y += 16 * s
        btn.midtop = (rect.centerx, round(y))
        if sc.get("upgrading"):
            left, total = sc.get("upgrade_left", 0), max(1e-6, sc.get("upgrade_time", 1))
            self._button(surf, s, btn, f"UPGRADING  {fmt_time(left)}", mouse, enabled=False,
                         progress=1 - left / total)
            sp = btn.copy()
            sp.top = round(btn.bottom + 10 * s)
            ok = sc.get("can_speedup", False)
            self._button(surf, s, sp, "SPEED UP", mouse, enabled=ok, icon="crystals",
                         value=_fmt(sc.get("speedup_cost", 0)))
            if ok:
                self.rects["speedup_btn"] = sp
        else:
            ok = sc.get("can_upgrade", False)
            busy = sc.get("state") in ("building", "scanning")
            label = "UPGRADE" if not busy else ("SCANNING…" if sc.get("state") == "scanning" else "BUILDING…")
            self._button(surf, s, btn, label, mouse, enabled=ok, icon=None if busy else "credits",
                         value=_fmt_short(int(sc.get("next_cost", 0))))
            if ok:
                self.rects["upgrade_btn"] = btn

    def _draw_relics(self, surf, s, rel, mouse) -> None:
        """Окно планеты: название и список реликвий. Клик по реликвии — погрузить на транспорт
        на орбите; под реликвией, которую грузят, — полоса и таймер."""
        if rel is None:
            return
        name, rows, hint = rel
        pad = 18 * s
        f_title, f_small, f_text = self.font(24 * s), self.font(16 * s), self.font(20 * s)
        ir = 13 * s
        row_h = max(f_text.get_linesize(), 2 * ir) + 18 * s
        hint_lines = self._wrap(hint, 16 * s, 320 * s) if hint else []
        width = max(360 * s, f_title.size(name)[0] + 2 * pad,
                    max((f_text.size(r["name"])[0] for r in rows), default=0) + 2 * ir + 160 * s + 2 * pad)
        height = (pad + f_title.get_linesize() + f_small.get_linesize() + 12 * s + row_h * max(1, len(rows))
                  + (10 * s + len(hint_lines) * f_small.get_linesize() if hint_lines else 0) + pad)
        rect = self._float_rect(surf, width, height)
        self.rects["relics_window"] = rect
        self._panel(surf, rect, s)
        y = rect.y + pad
        self.text(surf, name, 24 * s, WHITE, (rect.centerx, y), "midtop")
        y += f_title.get_linesize()
        self.text(surf, f"RELICS  {len(rows)}", 16 * s, RELIC_COLOR, (rect.centerx, y), "midtop")
        y += f_small.get_linesize() + 12 * s
        if not rows:
            self.text(surf, "No relics", 20 * s, DIM, (rect.centerx, y + row_h / 2), "center")
            y += row_h
        for i, r_ in enumerate(rows):
            row = pygame.Rect(round(rect.x + pad * 0.5), round(y), round(rect.width - pad), round(row_h - 4 * s))
            if not r_["loading"]:
                self.rects[f"relic_{i}"] = row
                if mouse is not None and row.collidepoint(mouse):
                    pygame.draw.rect(surf, (30, 44, 52), row, border_radius=round(8 * s))
            cy = y + (row_h - 4 * s) / 2 - (5 * s if r_["loading"] else 0)
            draw_icon(surf, "relic", rect.x + pad + ir, cy, ir)
            self.text(surf, r_["name"], 20 * s, (236, 230, 210), (rect.x + pad + 2 * ir + 14 * s, cy), "midleft")
            if r_["loading"]:
                self.text(surf, f"LOADING  {fmt_time(r_['left'])}", 16 * s, config.UI_ACCENT,
                          (rect.right - pad, cy), "midright")
                bar = pygame.Rect(round(rect.x + pad + 2 * ir + 14 * s), round(cy + ir + 2 * s),
                                  round(rect.right - pad - (rect.x + pad + 2 * ir + 14 * s)), max(3, round(4 * s)))
                self._bar(surf, bar, r_["frac"], RELIC_COLOR)
            y += row_h
        if hint_lines:
            y += 10 * s
            for ln in hint_lines:
                self.text(surf, ln, 16 * s, DIM, (rect.centerx, y), "midtop")
                y += f_small.get_linesize()

    @staticmethod
    def _bar(surf, rect, frac, color) -> None:
        """Полоса прогресса: тёмная подложка и заливка frac (0..1)."""
        rad = rect.height // 2
        pygame.draw.rect(surf, (40, 52, 60), rect, border_radius=rad)
        fill = rect.copy()
        fill.width = max(0, round(rect.width * max(0.0, min(1.0, frac))))
        if fill.width > 0:
            pygame.draw.rect(surf, color, fill, border_radius=rad)

    def open_research(self) -> None:
        self.stations_open = self.player_open = self.scanner_open = self.shipyard_open = False
        self.relics_open = self.sector_scanner_open = None
        self.research_open = True

    def open_sector_scanner(self, sid: str) -> None:
        self.stations_open = self.player_open = self.scanner_open = self.research_open = False
        self.shipyard_open = False
        self.relics_open = None
        self.sector_scanner_open = sid

    def open_shipyard(self) -> None:
        self.stations_open = self.player_open = self.scanner_open = self.research_open = False
        self.relics_open = self.sector_scanner_open = None
        self.shipyard_open = True

    def _station_head(self, surf, s, rect, y, title, sub, kind, sub_color=None) -> float:
        """Шапка окна станции: заголовок, подзаголовок, крупный значок станции. Возвращает y под ним."""
        from .render import draw_custom_station
        f_title, f_small = self.font(25 * s), self.font(16 * s)
        self.text(surf, title, 25 * s, WHITE, (rect.centerx, y), "midtop")
        y += f_title.get_linesize()
        self.text(surf, sub, 16 * s, sub_color or config.UI_ACCENT, (rect.centerx, y), "midtop")
        y += f_small.get_linesize() + 12 * s
        hr = 40 * s
        draw_custom_station(surf, kind, rect.centerx, y + hr, hr)
        pygame.draw.aalines(surf, config.STATION_OUTLINE, True, self._hex(rect.centerx, y + hr, hr))
        return y + 2 * hr + 14 * s

    def _draw_sector_scanner(self, surf, s, sc: dict | None, mouse) -> None:
        """Окно сканера секторов: состояние (постройка / открытие сектора / свободен) и кнопка Scan."""
        if sc is None:
            return
        pad = 20 * s
        width = 420 * s
        inner = width - 2 * pad
        f_text, f_small = self.font(19 * s), self.font(16 * s)
        long = sc["kind"] == "long"
        about = ("Explores any closed sector of the system." if long else
                 "Explores any closed sector around its own (inside its range circle). Belts rotate, "
                 "so the sectors in range change over time.")
        about += f" One sector at a time, {fmt_duration(sc.get('scan_time', 0))} each."
        text = self._wrap(about, 16 * s, inner)
        extra = 46 * s + 10 * s if sc["state"] in ("scanning", "building") else 0      # кнопка SPEED UP
        height = pad + self.font(25 * s).get_linesize() + f_small.get_linesize() + 12 * s + 80 * s + 14 * s \
            + f_text.get_linesize() + 10 * s + 46 * s + extra + 14 * s + len(text) * f_small.get_linesize() + pad
        rect = self._float_rect(surf, width, height)
        self.rects["sector_scanner_window"] = rect
        self._panel(surf, rect, s)
        title = "LARGE RANGE SCANNER" if long else f"SHORT RANGE SCANNER #{sc.get('number', 1)}"
        sub = "ANY SECTOR" if long else "SECTORS AROUND"
        from .render import LR_SCANNER_COLOR, SCANNER_COLOR
        y = self._station_head(surf, s, rect, rect.y + pad, title, sub, "lrscan" if long else "srscan",
                               LR_SCANNER_COLOR if long else SCANNER_COLOR)
        btn = pygame.Rect(0, 0, round(inner), round(46 * s))
        state = sc["state"]
        if state == "building":
            self.text(surf, "BUILDING", 19 * s, WHITE, (rect.centerx, y), "midtop")
            y += f_text.get_linesize() + 10 * s
            btn.midtop = (rect.centerx, round(y))
            self._button(surf, s, btn, fmt_time(sc["build_left"]), mouse, enabled=False,
                         progress=1.0 - sc["build_left"] / max(1.0, sc.get("build_time", 60.0)))
            y += 46 * s + 10 * s
            sp = pygame.Rect(0, 0, round(inner), round(46 * s))
            sp.midtop = (rect.centerx, round(y))
            self._speedup_btn(surf, s, sp, f"sbuild:{sc['id']}", mouse)
        elif state == "scanning":
            self.text(surf, f"EXPLORING SECTOR {sc['target']}", 19 * s, WHITE, (rect.centerx, y), "midtop")
            y += f_text.get_linesize() + 10 * s
            btn.midtop = (rect.centerx, round(y))
            frac = 1.0 - sc["scan_left"] / max(1.0, sc["scan_time"])
            self._button(surf, s, btn, fmt_time(sc["scan_left"]), mouse, enabled=False, progress=frac)
            y += 46 * s + 10 * s
            sp = pygame.Rect(0, 0, round(inner), round(46 * s))
            sp.midtop = (rect.centerx, round(y))
            self._speedup_btn(surf, s, sp, f"sscan:{sc['id']}", mouse)
        else:
            ok = sc.get("can_scan", False)
            self.text(surf, "READY" if ok else "NO CLOSED SECTORS IN RANGE", 19 * s, WHITE if ok else DIM,
                      (rect.centerx, y), "midtop")
            y += f_text.get_linesize() + 10 * s
            btn.midtop = (rect.centerx, round(y))
            self._button(surf, s, btn, "SELECT SECTOR", mouse, enabled=ok)
            if ok:
                self.rects["sector_scan_btn"] = btn
        y += 46 * s + 14 * s
        for ln in text:
            self.text(surf, ln, 16 * s, DIM, (rect.centerx, y), "midtop")
            y += f_small.get_linesize()

    def _draw_shipyard(self, surf, s, sy: dict | None, mouse) -> None:
        """Окно верфи: уровень, корабли / вместимость, улучшение и производство кораблей."""
        if sy is None:
            return
        pad = 20 * s
        width = 460 * s
        inner = width - 2 * pad
        f_text, f_small, f_big = self.font(19 * s), self.font(16 * s), self.font(30 * s)
        state = sy["state"]
        btn_h = 44 * s
        row_h = 54 * s
        builds = sy.get("builds", [])
        prod = sy.get("production")
        sp_top = {"building": "sy_build", "upgrading": "sy_upgrade"}.get(state)
        sp_top = sp_top if sp_top in self._speedups else None
        sp_ship = "sy_ship" in self._speedups
        head_h = self.font(25 * s).get_linesize() + f_small.get_linesize() + 12 * s + 64 * s + 12 * s
        height = pad + head_h + f_small.get_linesize() + f_big.get_linesize() + 8 * s \
            + f_text.get_linesize() + 8 * s + btn_h + (10 * s + btn_h if sp_top else 0) \
            + 16 * s + 1 + 12 * s + f_small.get_linesize() + 6 * s + len(builds) * row_h \
            + (8 * s + btn_h if sp_ship else 0) + 8 * s + f_small.get_linesize() + pad
        rect = self._float_rect(surf, width, height)
        self.rects["shipyard_window"] = rect
        self._panel(surf, rect, s)
        from .render import SHIPYARD_COLOR, draw_custom_station
        y = rect.y + pad
        self.text(surf, "SHIPYARD", 25 * s, WHITE, (rect.centerx, y), "midtop")
        y += self.font(25 * s).get_linesize()
        self.text(surf, f"LEVEL {sy['level']}/{sy['max_level']}", 16 * s, SHIPYARD_COLOR, (rect.centerx, y), "midtop")
        y += f_small.get_linesize() + 12 * s
        hr = 32 * s
        draw_custom_station(surf, "shipyard", rect.centerx, y + hr, hr)
        pygame.draw.aalines(surf, config.STATION_OUTLINE, True, self._hex(rect.centerx, y + hr, hr))
        y += 2 * hr + 12 * s
        self.text(surf, "SHIPS", 16 * s, DIM, (rect.centerx, y), "midtop")
        y += f_small.get_linesize()
        cap = sy["capacity"]
        self.text(surf, f"{sy['ships']} / {cap}", 30 * s, config.UI_DANGER if sy["ships"] > cap else WHITE,
                  (rect.centerx, y), "midtop")
        y += f_big.get_linesize() + 8 * s
        btn = pygame.Rect(0, 0, round(inner), round(btn_h))
        if state == "building":
            self.text(surf, "BUILDING", 19 * s, WHITE, (rect.centerx, y), "midtop")
            y += f_text.get_linesize() + 8 * s
            btn.midtop = (rect.centerx, round(y))
            self._button(surf, s, btn, fmt_time(sy["build_left"]), mouse, enabled=False,
                         progress=1.0 - sy["build_left"] / max(1.0, config.SHIPYARD_BUILD_TIME))
        elif state == "upgrading":
            self.text(surf, f"UPGRADING TO LEVEL {sy['level'] + 1}", 19 * s, WHITE, (rect.centerx, y), "midtop")
            y += f_text.get_linesize() + 8 * s
            btn.midtop = (rect.centerx, round(y))
            self._button(surf, s, btn, fmt_time(sy["upgrade_left"]), mouse, enabled=False,
                         progress=1.0 - sy["upgrade_left"] / max(1.0, sy["upgrade_time"]))
        elif sy.get("next_cost") is None:
            self.text(surf, "MAX LEVEL", 19 * s, RELIC_COLOR, (rect.centerx, y), "midtop")
            y += f_text.get_linesize() + 8 * s
            btn.midtop = (rect.centerx, round(y))
            self._button(surf, s, btn, "UPGRADE", mouse, enabled=False)
        else:
            self.text(surf, f"Level {sy['level'] + 1}: {sy['next_capacity']} ships   ·   "
                            f"time: {fmt_duration(sy['upgrade_time'])}", 19 * s, config.UI_ACCENT,
                      (rect.centerx, y), "midtop")
            y += f_text.get_linesize() + 8 * s
            btn.midtop = (rect.centerx, round(y))
            ok = sy.get("can_upgrade", False)
            self._button(surf, s, btn, "UPGRADE", mouse, enabled=ok, icon="credits", value=_fmt(sy["next_cost"]))
            if ok:
                self.rects["shipyard_upgrade_btn"] = btn
        y = btn.bottom
        if sp_top:
            sb = btn.copy()
            sb.top = round(y + 10 * s)
            self._speedup_btn(surf, s, sb, sp_top, mouse)
            y = sb.bottom
        # --- производство -----------------------------------------------------------------
        y += 16 * s
        pygame.draw.line(surf, (60, 80, 92), (rect.x + pad, round(y)), (rect.right - pad, round(y)), 1)
        y += 12 * s
        self.text(surf, "BUILD SHIPS", 16 * s, DIM, (rect.centerx, y), "midtop")
        y += f_small.get_linesize() + 6 * s
        bw = 128 * s
        for b in builds:
            t = b["type"]
            row = pygame.Rect(round(rect.x + pad), round(y), round(inner), round(row_h - 6 * s))
            icon_box = 44 * s
            if self.ship_view is not None:                   # спрайт корабля (носом вверх-вправо)
                img = self.ship_view.sprite(t, max(8, round(icon_box)), 45.0)
                surf.blit(img, img.get_rect(center=(round(row.x + icon_box / 2), row.centery)))
            x = row.x + icon_box + 12 * s
            self.text(surf, t.upper(), 19 * s, WHITE, (x, row.y + 2 * s))
            ir = 8 * s
            ly = row.y + 2 * s + f_text.get_linesize() + f_small.get_linesize() / 2
            draw_icon(surf, "credits", x + ir, ly, ir)
            self.text(surf, f"{_fmt(b['credits'])}   ·   {fmt_duration(b['time'])}", 16 * s, config.UI_ACCENT,
                      (x + 2 * ir + 6 * s, ly), "midleft")
            bb = pygame.Rect(0, 0, round(bw), round(38 * s))
            bb.midright = (row.right, row.centery)
            if prod is not None and prod["type"] == t:
                self._button(surf, s, bb, fmt_time(prod["left"]), mouse, enabled=False,
                             progress=1.0 - prod["left"] / max(1.0, prod["total"]))
            else:
                ok = b.get("can", False)
                self._button(surf, s, bb, "BUILD", mouse, enabled=ok)
                if ok:
                    self.rects[f"produce_{t}"] = bb
            y += row_h
        if sp_ship:
            sb = pygame.Rect(0, 0, round(inner), round(btn_h))
            sb.midtop = (rect.centerx, round(y + 8 * s))
            self._speedup_btn(surf, s, sb, "sy_ship", mouse, f"SPEED UP {prod['type'].upper()}" if prod else "SPEED UP")
            y = sb.bottom
        y += 8 * s
        if prod is not None:
            note = "One ship at a time"
        elif state == "building":
            note = "Ships can be built when the shipyard is ready"
        elif sy.get("full"):
            note = "No room for more ships — upgrade the shipyard"
        else:
            note = "New ships appear at the shipyard"
        self.text(surf, note, 16 * s, DIM, (rect.centerx, y), "midtop")

    def _draw_modules(self, surf, s, modules: list, bottomleft, mouse) -> None:
        """Окно Modules: все модули игрока (значок, урон, радиус, на скольких кораблях стоит)."""
        pad = 20 * s
        width = 440 * s
        inner = width - 2 * pad
        f_title, f_text, f_small = self.font(26 * s), self.font(21 * s), self.font(16 * s)
        icon = 26 * s
        rows = []
        for md in modules:
            text = self._wrap(md.get("text", ""), 16 * s, inner - 2 * icon - 16 * s)
            rows.append((md, text))
        row_h = [max(2 * icon, f_text.get_linesize() + f_small.get_linesize() * (1 + len(t))) + 16 * s for _, t in rows]
        height = pad + f_title.get_linesize() + 12 * s + sum(row_h) + pad
        rect = pygame.Rect(0, 0, round(width), round(height))
        rect.bottomleft = (round(bottomleft[0]), round(bottomleft[1]))
        self.rects["modules_window"] = rect
        self._panel(surf, rect, s)
        y = rect.y + pad
        self.text(surf, "MODULES", 26 * s, WHITE, (rect.centerx, y), "midtop")
        y += f_title.get_linesize() + 12 * s
        for (md, text), rh in zip(rows, row_h):
            box = pygame.Rect(round(rect.x + pad), round(y), round(2 * icon), round(2 * icon))
            pygame.draw.rect(surf, (10, 18, 22), box, border_radius=round(8 * s))
            pygame.draw.rect(surf, config.UI_ACCENT, box, max(1, round(1.5 * s)), border_radius=round(8 * s))
            draw_icon(surf, md["key"], box.centerx, box.centery, icon * 0.8)
            x = box.right + 16 * s
            self.text(surf, md["name"].upper(), 21 * s, WHITE, (x, y))
            yy = y + f_text.get_linesize()
            stats = f"DPS {md['dps']:g}   ·   Range {md['range']:g}   ·   Installed: {md.get('installed', 0)}"
            self.text(surf, stats, 16 * s, config.UI_ACCENT, (x, yy))
            yy += f_small.get_linesize()
            for ln in text:
                self.text(surf, ln, 16 * s, DIM, (x, yy))
                yy += f_small.get_linesize()
            y += rh

    def _draw_module_row(self, surf, s, mods: list, panel: pygame.Rect, enemy: bool) -> None:
        """Поставленные модули — ячейками над нижней панелью корабля."""
        if not mods:
            return
        f12 = self.font(12 * s)
        size, gap = max([58 * s] + [f12.size(md["name"])[0] + 12 * s for md in mods]), 10 * s
        total = len(mods) * size + (len(mods) - 1) * gap
        x = panel.centerx - total / 2
        y = panel.top - 10 * s - 58 * s
        row = pygame.Rect(round(x), round(y), round(total), round(58 * s))
        self.rects["module_row"] = row
        col = (255, 100, 80) if enemy else config.UI_ACCENT
        for md in mods:
            box = pygame.Rect(round(x), round(y), round(size), round(58 * s))
            bg = pygame.Surface(box.size, pygame.SRCALPHA)
            pygame.draw.rect(bg, config.UI_PANEL_BG, bg.get_rect(), border_radius=round(8 * s))
            surf.blit(bg, box)
            pygame.draw.rect(surf, col, box, max(1, round(1.5 * s)), border_radius=round(8 * s))
            draw_icon(surf, md["key"], box.centerx, box.y + 58 * s * 0.42, 58 * s * 0.3)
            self.text(surf, md["name"], 12 * s, WHITE, (box.centerx, box.bottom - 4 * s), "midbottom")
            x += size + gap

    def _hp_bar(self, surf, s, x, y, width, sh: dict, enemy: bool) -> float:
        """Строка «HP  3 200 / 4 000» и полоса. Возвращает высоту."""
        f_small = self.font(16 * s)
        hp, mx = sh.get("hp", 0), max(1.0, sh.get("max_hp") or 1)
        col = config.HP_BAR_COLORS["abaddon" if enemy else "player"]
        self.text(surf, "HP", 16 * s, DIM, (x, y))
        self.text(surf, f"{_fmt(int(math.ceil(hp)))} / {_fmt(int(mx))}", 16 * s, WHITE, (x + width, y), "topright")
        y2 = y + f_small.get_linesize() + 3 * s
        self._bar(surf, pygame.Rect(round(x), round(y2), round(width), max(4, round(6 * s))), hp / mx, col)
        return f_small.get_linesize() + 3 * s + 6 * s

    def _draw_ship_panel(self, surf, s, sh: dict, mouse) -> None:
        """Нижняя фиксированная панель выделенного корабля: название, где стоит / куда летит,
        полоса отсчёта до вылета или оставшегося полёта, кнопки About и Move."""
        w, h = surf.get_size()
        self._ship_id = sh.get("id")
        pad = 18 * s
        f_title, f_text, f_small = self.font(26 * s), self.font(19 * s), self.font(16 * s)
        width = 460 * s
        inner = width - 2 * pad
        icon_r = 21 * s
        state = sh.get("state")
        status = None                                  # (подпись, доля 0..1)
        if state == "pending":
            left = sh.get("countdown", 0)
            status = (f"LAUNCH IN  {fmt_time(left)}", 1.0 - left / max(1e-6, sh.get("launch_total", 1)))
        elif state == "flying":
            status = (f"ARRIVAL IN  {fmt_time(sh.get('flight_left', 0))}", sh.get("flight_progress", 0))
        elif sh.get("loading_left") is not None:
            left = sh["loading_left"]
            status = (f"LOADING RELIC  {fmt_time(left)}", 1.0 - left / max(1e-6, config.RELIC_LOAD_TIME))
        elif sh.get("repair_left") is not None:
            status = (f"REPAIRING  {fmt_time(sh['repair_left'])}", None)      # полоса — это HP выше
        enemy = bool(sh.get("enemy"))
        about = []
        if self.ship_about and enemy:
            about = self._wrap(sh.get("about", ""), 17 * s, inner)
            about += [f"DPS: {sh.get('dps', 0):g}   ·   Range: {sh.get('range', 0):g}"]
        elif self.ship_about:
            about = self._wrap(SHIP_ABOUT.get(sh.get("type"), ""), 17 * s, inner)
            about += [f"Speed: {sh.get('speed', 0):g}", f"System: {sh.get('system', '')}"]
            if sh.get("hp") is not None:
                about.append(f"DPS: {sh.get('dps', 0):g}   ·   Range: {sh.get('range', 0):g}")
            if sh.get("capacity", 0):
                cargo = "Relic" if sh.get("relics", 0) else "empty"
                about.append(f"Cargo ({sh.get('relics', 0)}/{sh.get('capacity', 0)}): {cargo}")
        moving = sh.get("moving")
        hint = self._wrap("Select destination: click a planet, station or asteroid", 17 * s, inner) if moving else []
        height = pad + f_title.get_linesize() + f_text.get_linesize()
        if sh.get("hp") is not None:
            height += 10 * s + f_small.get_linesize() + 9 * s
        if status:
            height += 10 * s + f_small.get_linesize() + (8 * s if status[1] is not None else 0)
        if about:
            height += 10 * s + len(about) * f_small.get_linesize()
        height += 14 * s + (len(hint) * f_small.get_linesize() + 10 * s + 40 * s if moving
                            else 2 * icon_r + 6 * s + f_small.get_linesize()) + pad
        rect = pygame.Rect(0, 0, round(width), round(height))
        rect.midbottom = (w // 2, round(h - 18 * s))
        self.rects["ship_panel"] = rect
        self._panel(surf, rect, s)
        self._draw_module_row(surf, s, sh.get("modules") or [], rect, enemy)
        y = rect.y + pad
        self.text(surf, sh.get("title", ""), 26 * s, (255, 120, 100) if enemy else WHITE, (rect.centerx, y), "midtop")
        y += f_title.get_linesize()
        if enemy:
            self.text(surf, sh.get("status", ""), 19 * s, (255, 150, 130), (rect.centerx, y), "midtop")
            y += f_text.get_linesize()
            y += 10 * s
            y += self._hp_bar(surf, s, rect.x + pad, y, inner, sh, True)
            if about:
                y += 10 * s
                for ln in about:
                    self.text(surf, ln, 16 * s, (200, 208, 218), (rect.x + pad, y))
                    y += f_small.get_linesize()
            y += 14 * s
            cx_, cy_ = rect.centerx, y + icon_r
            active = self.ship_about
            hit = pygame.Rect(0, 0, round(100 * s), round(2 * icon_r + 6 * s + f_small.get_linesize()))
            hit.midtop = (round(cx_), round(cy_ - icon_r))
            hover = mouse is not None and hit.collidepoint(mouse)
            pygame.draw.circle(surf, (30, 44, 52) if (hover or active) else (8, 12, 16), (round(cx_), round(cy_)),
                               round(icon_r))
            pygame.draw.circle(surf, WHITE if active else config.UI_ACCENT, (round(cx_), round(cy_)), round(icon_r),
                               max(1, round((2.5 if active else 1.5) * s)))
            draw_icon(surf, "about", cx_, cy_, icon_r)
            self.text(surf, "About", 16 * s, WHITE if active else DIM, (cx_, cy_ + icon_r + 6 * s), "midtop")
            self.rects["ship_about"] = hit
            return
        if state == "flying":
            line = f"Flying to {sh.get('target') or '—'}"
        elif state == "pending":
            line = f"Stationed at {sh.get('at')}  →  {sh.get('target') or '—'}"
        else:
            line = f"Stationed at {sh.get('at')}"
        if sh.get("relics"):
            line += "   ·   Relic aboard"
        jid, jdeadline = self._jump_armed
        if jid == sh.get("id") and pygame.time.get_ticks() < jdeadline:
            line = f"Jump to {sh.get('jump_to') or '—'}? Click Jump again"
        if sh.get("attacking"):
            line += "   ·   In combat"
        self.text(surf, line, 19 * s, config.UI_ACCENT, (rect.centerx, y), "midtop")
        y += f_text.get_linesize()
        if sh.get("hp") is not None:
            y += 10 * s
            y += self._hp_bar(surf, s, rect.x + pad, y, inner, sh, False)
        if status:
            y += 10 * s
            self.text(surf, status[0], 16 * s, WHITE, (rect.x + pad, y))
            key = f"load:{sh.get('id')}" if sh.get("loading_left") is not None else f"repair:{sh.get('id')}"
            if key in self._speedups:                     # ускорить погрузку / ремонт
                cost, ok = self._speedups[key]
                f_chip = self.font(14 * s)
                ir = 7 * s
                label, val = "SPEED UP", _fmt(cost)
                cw = f_chip.size(label)[0] + 8 * s + 2 * ir + 4 * s + f_chip.size(val)[0] + 20 * s
                chip = pygame.Rect(0, 0, round(cw), round(f_chip.get_linesize() + 6 * s))
                chip.midright = (round(rect.right - pad), round(y + f_small.get_linesize() / 2))
                hover = ok and mouse is not None and chip.collidepoint(mouse)
                pygame.draw.rect(surf, (30, 48, 58) if hover else (10, 18, 22), chip, border_radius=round(6 * s))
                pygame.draw.rect(surf, config.UI_ACCENT if ok else (70, 84, 92), chip, max(1, round(1.2 * s)),
                                 border_radius=round(6 * s))
                x = chip.x + 10 * s
                self.text(surf, label, 14 * s, WHITE if ok else DIM, (x, chip.centery), "midleft")
                x += f_chip.size(label)[0] + 8 * s
                draw_icon(surf, "crystals", x + ir, chip.centery, ir)
                self.text(surf, val, 14 * s, WHITE if ok else DIM, (x + 2 * ir + 4 * s, chip.centery), "midleft")
                if ok:
                    self.rects[f"speedup:{key}"] = chip
            y += f_small.get_linesize() + 3 * s
            if status[1] is not None:
                self._bar(surf, pygame.Rect(round(rect.x + pad), round(y), round(inner), max(4, round(5 * s))),
                          status[1], config.UI_ACCENT)
                y += 5 * s
        if about:
            y += 10 * s
            for ln in about:
                self.text(surf, ln, 16 * s, (200, 208, 218), (rect.x + pad, y))
                y += f_small.get_linesize()
        y += 14 * s
        if moving:
            for ln in hint:
                self.text(surf, ln, 17 * s, WHITE, (rect.centerx, y), "midtop")
                y += f_small.get_linesize()
            btn = pygame.Rect(0, 0, round(130 * s), round(40 * s))
            btn.midtop = (rect.centerx, round(y + 10 * s))
            self._button(surf, s, btn, "Cancel", mouse)
            self.rects["ship_cancel"] = btn
            return
        names = ["about", "move"]
        if sh.get("can_jump"):
            names.append("jump")
        if sh.get("can_load"):
            names.append("load")
        jid, jdeadline = self._jump_armed
        jump_armed = jid == sh.get("id") and pygame.time.get_ticks() < jdeadline
        for i, name in enumerate(names):
            cx_ = rect.centerx + (i - (len(names) - 1) / 2) * 120 * s
            cy_ = y + icon_r
            enabled = name in ("about", "jump", "load") or sh.get("can_move", False)
            active = (name == "about" and self.ship_about) or (name == "jump" and jump_armed)
            hit = pygame.Rect(0, 0, round(100 * s), round(2 * icon_r + 6 * s + f_small.get_linesize()))
            hit.midtop = (round(cx_), round(y))
            hover = enabled and mouse is not None and hit.collidepoint(mouse)
            _filled_circle(surf, cx_, cy_, icon_r, (34, 58, 70) if active else ((26, 40, 48) if hover else (0, 0, 0)))
            _aa_circle(surf, cx_, cy_, icon_r, config.UI_ACCENT if enabled else (90, 110, 120),
                       max(1, round((2.5 if active else 1.5) * s)))
            draw_icon(surf, name, cx_, cy_, icon_r)
            label = "Confirm?" if (name == "jump" and jump_armed) else name.capitalize()
            col = config.UI_DANGER if (name == "jump" and jump_armed) else \
                (WHITE if active else (DIM if enabled else (90, 96, 104)))
            self.text(surf, label, 16 * s, col, (cx_, cy_ + icon_r + 6 * s), "midtop")
            if enabled:
                self.rects[f"ship_{name}"] = hit

    def _draw_research(self, surf, s, rs: dict | None, mouse) -> None:
        """Окно исследовательской станции: очередь изучения (2 ряда по 4 места). Изученная
        реликвия ждёт, пока её откроют (клик по месту → Open); докупка мест за кристаллы."""
        if rs is None:
            return
        pad = 20 * s
        f_title, f_small = self.font(25 * s), self.font(16 * s)
        slot = 86 * s
        gap = 14 * s
        per_row = 4
        slots = rs.get("slots", [])
        n = len(slots)
        if self.research_sel is not None and (self.research_sel >= n or slots[self.research_sel]["state"] != "done"):
            self.research_sel = None
        can_grow = n < rs.get("slots_max", n)
        cells = max(n + (1 if can_grow else 0), rs.get("slots_max", n))   # «+» докупки и закрытые места
        rows = max(1, math.ceil(cells / per_row))
        cell_h = slot + 10 * s + 2 * f_small.get_linesize() + 8 * s
        row_w = per_row * slot + (per_row - 1) * gap
        text = self._wrap("Transports with a relic unload it here automatically. One relic is researched at a "
                          f"time ({fmt_duration(rs.get('research_time', 3600))}); open researched relics for "
                          "a reward.", 16 * s, row_w)
        sel = self.research_sel
        width = max(2 * pad + row_w, f_title.size("RESEARCH STATION")[0] + 2 * pad)
        height = pad + f_title.get_linesize() + f_small.get_linesize() + 16 * s + rows * cell_h \
            + 6 * s + 44 * s + 14 * s + len(text) * f_small.get_linesize() + pad
        rect = self._float_rect(surf, width, height)
        self.rects["research_window"] = rect
        self._panel(surf, rect, s)
        y = rect.y + pad
        self.text(surf, "RESEARCH STATION", 25 * s, WHITE, (rect.centerx, y), "midtop")
        y += f_title.get_linesize()
        if rs.get("state") == "building":
            sub = f"BUILDING  {fmt_time(rs.get('build_left', 0))}"
        else:
            sub = f"OPENED  {rs.get('researched', 0)}     SLOTS  {n}/{rs.get('slots_max', n)}"
        self.text(surf, sub, 16 * s, RELIC_COLOR, (rect.centerx, y), "midtop")
        y += f_small.get_linesize() + 16 * s
        x0 = rect.centerx - row_w / 2
        rad = round(10 * s)
        for i in range(cells):
            r_, c_ = divmod(i, per_row)
            box = pygame.Rect(round(x0 + c_ * (slot + gap)), round(y + r_ * cell_h), round(slot), round(slot))
            ty = box.bottom + 10 * s
            if i > n or (i == n and not can_grow):         # закрытое место (ещё не куплено)
                pygame.draw.rect(surf, (8, 12, 15), box, border_radius=rad)
                pygame.draw.rect(surf, (38, 46, 52), box, max(1, round(1 * s)), border_radius=rad)
                continue
            if i == n:                                     # докупить место
                ok = rs.get("can_add_slot", False)
                hover = ok and mouse is not None and box.collidepoint(mouse)
                pygame.draw.rect(surf, (30, 44, 52) if hover else (10, 16, 20), box, border_radius=rad)
                pygame.draw.rect(surf, config.UI_ACCENT if ok else (60, 70, 78), box, max(1, round(1.5 * s)),
                                 border_radius=rad)
                col = config.UI_ACCENT if ok else (90, 100, 108)
                lw = max(2, round(3 * s))
                pygame.draw.line(surf, col, (box.centerx - slot * 0.16, box.centery), (box.centerx + slot * 0.16, box.centery), lw)
                pygame.draw.line(surf, col, (box.centerx, box.centery - slot * 0.16), (box.centerx, box.centery + slot * 0.16), lw)
                ir = 9 * s
                cost = _fmt(rs.get("slot_cost", 0))
                tw = 2 * ir + 6 * s + f_small.size(cost)[0]
                draw_icon(surf, "crystals", box.centerx - tw / 2 + ir, ty + f_small.get_linesize() / 2, ir)
                self.text(surf, cost, 16 * s, WHITE if ok else DIM, (box.centerx - tw / 2 + 2 * ir + 6 * s, ty))
                self.text(surf, "New slot", 16 * s, DIM, (box.centerx, ty + f_small.get_linesize()), "midtop")
                if ok:
                    self.rects["research_add_slot"] = box
                continue
            sl = slots[i]
            st = sl["state"]
            chosen = sel == i
            hover = st == "done" and mouse is not None and box.collidepoint(mouse)
            pygame.draw.rect(surf, (40, 34, 18) if (chosen or hover) else (14, 22, 28), box, border_radius=rad)
            border = RELIC_COLOR if st == "done" else (config.UI_ACCENT if st == "researching" else (60, 80, 92))
            pygame.draw.rect(surf, border, box, max(1, round((3 if chosen else (2 if st != "queued" and st != "empty" else 1)) * s)),
                             border_radius=rad)
            if st != "empty":
                draw_icon(surf, "relic_open" if st == "done" else "relic", box.centerx,
                          box.centery + (slot * 0.06 if st == "done" else 0), slot * 0.26)
            if st == "researching":
                self.text(surf, fmt_time(sl["left"]), 16 * s, WHITE, (box.centerx, ty), "midtop")
                self._bar(surf, pygame.Rect(box.x, round(ty + f_small.get_linesize() + 2 * s), box.width,
                                            max(3, round(4 * s))), sl["frac"], RELIC_COLOR)
            elif st == "done":
                self.text(surf, "Researched", 16 * s, RELIC_COLOR, (box.centerx, ty), "midtop")
                self.rects[f"rslot_{i}"] = box
            elif st == "queued":
                self.text(surf, "Queued", 16 * s, DIM, (box.centerx, ty), "midtop")
            else:
                self.text(surf, "Empty", 16 * s, (90, 96, 104), (box.centerx, ty), "midtop")
        y += rows * cell_h + 6 * s
        btn = pygame.Rect(0, 0, round(row_w), round(44 * s))
        btn.midtop = (rect.centerx, round(y))
        if sel is not None:
            rw = rs.get("reward", {})
            self._button(surf, s, btn, "", mouse)
            self.text(surf, "OPEN", 22 * s, WHITE, (btn.x + 18 * s, btn.centery), "midleft")
            self.rects["research_open_btn"] = btn
            ir = 10 * s
            x = btn.right - 14 * s
            for cur in ("hydrogen", "credits"):            # награда справа: значок + число
                val = f"+{_fmt(rw.get(cur, 0))}"
                x -= f_small.size(val)[0]
                self.text(surf, val, 16 * s, WHITE, (x, btn.centery), "midleft")
                x -= 4 * s + ir
                draw_icon(surf, cur, x, btn.centery, ir)
                x -= ir + 14 * s
        elif "rs_build" in self._speedups:
            self._speedup_btn(surf, s, btn, "rs_build", mouse, "SPEED UP BUILDING")
        elif "rs_research" in self._speedups:
            self._speedup_btn(surf, s, btn, "rs_research", mouse, "SPEED UP RESEARCH")
        else:
            done = sum(1 for sl in slots if sl["state"] == "done")
            hint = "Select a researched relic to open it" if done else "No researched relics yet"
            self.text(surf, hint, 16 * s, DIM, btn.center, "center")
        y += 44 * s + 14 * s
        for ln in text:
            self.text(surf, ln, 16 * s, DIM, (rect.centerx, y), "midtop")
            y += f_small.get_linesize()

    def _draw_player_dialog(self, surf, player: Player, s, topleft, mouse) -> None:
        pad = 20 * s
        name_img = self.font(36 * s).render(player.nickname, True, config.UI_ACCENT)
        ren_font = self.font(24 * s)
        ren_img = ren_font.render("Rename", True, WHITE)
        row1_w = name_img.get_width() + 18 * s + ren_img.get_width()
        items = [("XP", player.xp)] + [(k, player.scores[k]) for k in ("WS", "BS", "QS")]
        ir = 13 * s
        vfont = self.font(27 * s)
        item_w = [2 * ir + 8 * s + vfont.size(_fmt(v))[0] for _, v in items]
        row2_w = sum(item_w) + 24 * s * (len(items) - 1)
        width = max(row1_w, row2_w) + 2 * pad
        row1_h = name_img.get_height()
        height = pad + row1_h + 14 * s + 1 + 14 * s + 2 * ir + pad
        rect = pygame.Rect(round(topleft[0]), round(topleft[1]), round(width), round(height))
        self.rects["player_dialog"] = rect
        self._panel(surf, rect, s)

        x, y = rect.x + pad, rect.y + pad
        surf.blit(name_img, (x, y))
        ren_rect = ren_img.get_rect(midleft=(x + name_img.get_width() + 18 * s, y + row1_h / 2))
        hover = mouse is not None and ren_rect.inflate(10 * s, 10 * s).collidepoint(mouse)
        color = config.UI_ACCENT if hover else WHITE
        surf.blit(ren_font.render("Rename", True, color), ren_rect)
        pygame.draw.line(surf, color, (ren_rect.left, ren_rect.bottom), (ren_rect.right, ren_rect.bottom), 1)
        self.rects["rename_btn"] = ren_rect.inflate(10 * s, 10 * s)

        y += row1_h + 14 * s
        pygame.draw.line(surf, tuple(c // 3 for c in config.UI_ACCENT), (rect.x + pad, y), (rect.right - pad, y), 1)
        y += 1 + 14 * s + ir
        for (key, val), iw in zip(items, item_w):
            draw_icon(surf, key, x + ir, y, ir)
            self.text(surf, _fmt(val), 27 * s, WHITE, (x + 2 * ir + 8 * s, y + 1), "midleft")
            x += iw + 24 * s

    def _draw_rename(self, surf, s, time_s, mouse) -> None:
        w, h = surf.get_size()
        width, pad = 440 * s, 22 * s
        title_h = self.font(30 * s).get_height()
        box_h, btn_h = 48 * s, 44 * s
        height = pad + title_h + 14 * s + box_h + 18 * s + btn_h + pad
        rect = pygame.Rect(0, 0, round(width), round(height))
        rect.center = (w // 2, h // 2)
        self.rects["rename_dialog"] = rect
        self._panel(surf, rect, s)
        x, y = rect.x + pad, rect.y + pad
        self.text(surf, "Rename", 30 * s, config.UI_ACCENT, (x, y))
        y += title_h + 14 * s
        box = pygame.Rect(round(x), round(y), round(width - 2 * pad), round(box_h))
        pygame.draw.rect(surf, (6, 3, 5), box, border_radius=round(6 * s))
        border = (255, 120, 120) if self.rename_error else config.UI_ACCENT
        pygame.draw.rect(surf, border, box, max(1, round(2 * s)), border_radius=round(6 * s))
        t = self.text(surf, self.rename_text, 32 * s, WHITE, (box.x + 12 * s, box.centery + 1), "midleft")
        if int(time_s * 2) % 2 == 0:   # мигающий курсор
            cx = (t.right if self.rename_text else box.x + 12 * s) + 2
            pygame.draw.line(surf, WHITE, (cx, box.centery - box_h * 0.3), (cx, box.centery + box_h * 0.3), 2)
        counter = f"{len(self.rename_text)}/{config.NICKNAME_MAX_LEN}"
        self.text(surf, counter, 20 * s, DIM, (box.right - 10 * s, box.centery), "midright")
        y += box_h + 18 * s
        bw = 120 * s
        ok = pygame.Rect(0, 0, round(bw), round(btn_h))
        cancel = ok.copy()
        ok.topright = (round(rect.centerx - 7 * s), round(y))
        cancel.topleft = (round(rect.centerx + 7 * s), round(y))
        can_ok = bool(Player.clean_nickname(self.rename_text))
        for r_, label, primary in ((ok, "Ok", True), (cancel, "Cancel", False)):
            hover = mouse is not None and r_.collidepoint(mouse)
            rad = round(8 * s)
            if primary:
                fill = config.UI_ACCENT if can_ok else (70, 90, 100)
                if hover and can_ok:
                    fill = tuple(min(255, c + 25) for c in fill)
                pygame.draw.rect(surf, fill, r_, border_radius=rad)
                self.text(surf, label, 28 * s, config.UI_CIRCLE_FILL, r_.center, "center")
            else:
                if hover:
                    pygame.draw.rect(surf, (40, 30, 36), r_, border_radius=rad)
                pygame.draw.rect(surf, config.UI_ACCENT, r_, max(1, round(2 * s)), border_radius=rad)
                self.text(surf, label, 28 * s, config.UI_ACCENT, r_.center, "center")
        self.rects["ok_btn"], self.rects["cancel_btn"] = ok, cancel

    # --- ввод --------------------------------------------------------------------------
    def close_windows(self) -> bool:
        """Закрыть всплывающие окна (Esc). True — что-то было открыто."""
        was = (self.player_open or self.stations_open or self.scanner_open or self.research_open
               or self.relics_open is not None or self.sector_scanner_open is not None or self.shipyard_open
               or self.modules_open)
        self.player_open = self.stations_open = self.scanner_open = self.research_open = False
        self.shipyard_open = self.modules_open = False
        self.relics_open = self.sector_scanner_open = None
        return was

    def _live_rects(self):
        """Области интерфейса без окон, закрытых после последней отрисовки."""
        closed = set()
        if not self.stations_open:
            closed |= {"stations_window"} | {k for k in self.rects if k.startswith("build_")}
        if self.sector_scanner_open is None:
            closed |= {"sector_scanner_window", "sector_scan_btn", "sector_speedup_btn"}
        if not self.shipyard_open:
            closed |= {"shipyard_window", "shipyard_upgrade_btn"}
        if not self.modules_open:
            closed |= {"modules_window"}
        if not self.research_open:
            closed |= {"research_window", "research_open_btn", "research_add_slot"} | \
                {k for k in self.rects if k.startswith("rslot_")}
        if not self.scanner_open:
            closed |= {"scanner_window", "scan_btn", "upgrade_btn", "speedup_btn", "leave_btn"} | {f"tab_{t}" for t in SCANNER_TABS}
        if self.relics_open is None:
            closed |= {"relics_window"} | {k for k in self.rects if k.startswith("relic_")}
        if not self.player_open:
            closed |= {"player_dialog", "rename_btn"}
        return [r for k, r in self.rects.items() if k not in closed]

    def blocks_mouse(self, pos) -> bool:
        """Мышь над интерфейсом — карта её не получает (без подсветки и кликов)."""
        if pos is None:
            return False
        if self.rename_open:
            return True
        return any(r.collidepoint(pos) for r in self._live_rects())

    def wants_hand(self, pos) -> bool:
        if pos is None:
            return False
        keys = ("ok_btn", "cancel_btn") if self.rename_open else (
            "level", "nickname", "rename_btn", "stations", "home_btn", "white_row", "build_white_scanner",
            "build_research_station", "scan_btn", "upgrade_btn", "speedup_btn", "leave_btn", "place_cancel",
            "ship_about", "ship_move", "ship_cancel", "ship_jump", "ship_load", "research_open_btn",
            "research_add_slot", "sector_scan_btn", "sector_speedup_btn", "shipyard_upgrade_btn", "modules_btn") + tuple(f"tab_{t}" for t in SCANNER_TABS) \
            + tuple(k for k in self.rects if k.startswith(("relic_", "rslot_", "build_", "speedup:", "produce_")))
        return any(self.rects.get(k) and self.rects[k].collidepoint(pos) for k in keys)

    def open_rename(self, player: Player) -> None:
        self.rename_open = True
        self.rename_text = player.nickname
        self.rename_error = False
        try:
            pygame.key.start_text_input()
        except pygame.error:
            pass

    def close_rename(self) -> None:
        self.rename_open = False
        try:
            pygame.key.stop_text_input()
        except pygame.error:
            pass

    def _confirm_rename(self, player: Player) -> None:
        name = Player.clean_nickname(self.rename_text)
        if not name:
            self.rename_error = True
            return
        self.close_rename()
        if self.on_rename:
            self.on_rename(name)

    def handle_event(self, event, player: Player) -> bool:
        """True — событие обработано интерфейсом (карте его не передавать)."""
        if not config.SHOW_PLAYER_HUD:
            return False
        hit = lambda key: self.rects.get(key) is not None and self.rects[key].collidepoint(event.pos)

        if self.rename_open:                                   # модальное окно: забирает всё
            if event.type == pygame.TEXTINPUT:
                room = config.NICKNAME_MAX_LEN - len(self.rename_text)
                if room > 0:
                    self.rename_text += event.text[:room]
                    self.rename_error = False
                return True
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    self._confirm_rename(player)
                elif event.key == pygame.K_ESCAPE:
                    self.close_rename()
                elif event.key == pygame.K_BACKSPACE:
                    if event.mod & pygame.KMOD_CTRL:
                        self.rename_text = ""
                    else:
                        self.rename_text = self.rename_text[:-1]
                return True
            if event.type in (pygame.KEYUP, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL):
                return True
            if event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    if hit("ok_btn"):
                        self._confirm_rename(player)
                    elif hit("cancel_btn"):
                        self.close_rename()
                return True
            return False

        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE and self.close_windows():
            return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            # кнопка Cancel выбора места работает всегда
            if hit("place_cancel"):
                if self.on_cancel_place:
                    self.on_cancel_place()
                return True
            for k in [k for k in self.rects if k.startswith("speedup:")]:
                if hit(k):                                     # ускорение любого таймера
                    if self.on_speedup_key:
                        self.on_speedup_key(k.split(":", 1)[1])
                    return True
            for k in [k for k in self.rects if k.startswith("produce_")]:
                if hit(k):                                     # заложить корабль на верфи
                    if self.on_produce_ship:
                        self.on_produce_ship(k[len("produce_"):])
                    return True
            if self.stations_open:
                for key in ("white_scanner", "research_station", "sr_scanner", "lr_scanner", "shipyard"):
                    if hit(f"build_{key}"):
                        self.stations_open = False
                        if self.on_build:
                            self.on_build(key)
                        return True
                if hit("stations_window"):
                    return True
                self.stations_open = False                     # клик мимо окна — закрыть
                return True
            if self.scanner_open:
                for name in SCANNER_TABS:
                    if hit(f"tab_{name}"):
                        if name == "move":
                            self.scanner_open = False
                            if self.on_move:
                                self.on_move()
                        else:
                            self.scanner_tab = name
                        return True
                if hit("leave_btn"):
                    now = pygame.time.get_ticks()
                    if now < self._leave_armed:              # второй клик — выходим
                        self._leave_armed = 0
                        if self.on_leave:
                            self.on_leave()
                    else:
                        self._leave_armed = now + 3000       # первый — ждём подтверждения 3 с
                    return True
                for key, cb in (("scan_btn", self.on_scan), ("upgrade_btn", self.on_upgrade),
                                ("speedup_btn", self.on_speedup)):
                    if hit(key):
                        if cb:
                            cb()
                        return True
                if hit("scanner_window"):
                    return True
                self.scanner_open = False
                return True
            if self.relics_open is not None:
                for k in [k for k in self.rects if k.startswith("relic_")]:
                    if hit(k):
                        if self.on_relic:
                            self.on_relic(int(k.split("_")[1]))
                        return True
                if hit("relics_window"):
                    return True
                self.relics_open = None                        # клик мимо окна — закрыть (и дальше по карте)
            if self.research_open:
                for k in [k for k in self.rects if k.startswith("rslot_")]:
                    if hit(k):
                        i = int(k.split("_")[1])
                        self.research_sel = None if self.research_sel == i else i
                        return True
                if hit("research_open_btn"):
                    if self.on_research_open and self.research_sel is not None:
                        self.on_research_open(self.research_sel)
                    self.research_sel = None
                    return True
                if hit("research_add_slot"):
                    if self.on_research_add_slot:
                        self.on_research_add_slot()
                    return True
                if hit("research_window"):
                    self.research_sel = None
                    return True
                self.research_open = False                     # клик мимо окна — закрыть (и дальше по карте)
            if self.sector_scanner_open is not None:
                if hit("sector_scan_btn"):
                    sid = self.sector_scanner_open
                    self.sector_scanner_open = None
                    if self.on_sector_pick:
                        self.on_sector_pick(sid)
                    return True
                if hit("sector_scanner_window"):
                    return True
                self.sector_scanner_open = None                # клик мимо окна — закрыть (и дальше по карте)
            if self.shipyard_open:
                if hit("shipyard_upgrade_btn"):
                    if self.on_shipyard_upgrade:
                        self.on_shipyard_upgrade()
                    return True
                if hit("shipyard_window"):
                    return True
                self.shipyard_open = False
            if "ship_panel" in self.rects:
                if hit("ship_about"):
                    self.ship_about = not self.ship_about
                    return True
                if hit("ship_move"):
                    if self.on_ship_move:
                        self.on_ship_move()
                    return True
                if hit("ship_cancel"):
                    if self.on_ship_move_cancel:
                        self.on_ship_move_cancel()
                    return True
                if hit("ship_jump"):
                    now = pygame.time.get_ticks()
                    jid, deadline = self._jump_armed
                    if jid == self._ship_id and now < deadline:     # второй клик — прыгаем
                        self._jump_armed = (None, 0)
                        if self.on_ship_jump:
                            self.on_ship_jump()
                    else:
                        self._jump_armed = (self._ship_id, now + 3000)   # первый — ждём подтверждения 3 с
                    return True
                if hit("ship_load"):
                    if self.on_ship_load:
                        self.on_ship_load()
                    return True
                if hit("ship_panel"):
                    return True
            if hit("modules_btn"):
                self.modules_open = not self.modules_open
                if self.modules_open:
                    self.player_open = self.stations_open = False
                return True
            if self.modules_open:
                if hit("modules_window"):
                    return True
                self.modules_open = False
            if hit("stations"):
                self.player_open = False
                self.stations_open = True
                self.modules_open = False
                return True
            if hit("home_btn"):
                if self.on_home:
                    self.on_home()
                return True
            if hit("white_row"):
                if self.on_white:
                    self.on_white()
                return True
            if self.player_open:
                if hit("rename_btn"):
                    self.open_rename(player)
                    return True
                if hit("player_dialog"):
                    return True
                self.player_open = False                       # клик мимо окна — закрыть
                if hit("level") or hit("nickname"):
                    return True
                return True
            if hit("level") or hit("nickname"):
                self.player_open = True
                return True
            if any(r.collidepoint(event.pos) for r in self._live_rects()):
                return True                                    # клик по интерфейсу — не по карте
        return False
