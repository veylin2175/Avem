"""Модель звёздной системы и её случайная генерация. Не зависит от pygame."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from . import config
from .hexgrid import ORIGIN, Hex, HexLayout, hex_spiral

Color = tuple[int, int, int]


@dataclass(frozen=True)
class PlanetKind:
    name: str                           # он же ключ в config (HOME_PLANETS, planet_kinds)
    colors: tuple[Color, ...]           # цвет кружка в простом рендере (до шейдерных планет)
    radius_range: tuple[float, float]   # мировые единицы
    heat: float                         # 1 — тянется к звезде, 0 — к краю системы
    rings: bool = False                 # у планеты кольца (занимают место вокруг неё)


# Все виды планет. Состав домашней системы — config.HOME_PLANETS (одинаковый при любом зерне).
PLANET_KINDS: tuple[PlanetKind, ...] = (
    PlanetKind("Small Desert", ((214, 160, 90), (196, 132, 72), (230, 190, 120)), (6.0, 7.5), 0.8),
    PlanetKind("Large Desert", ((214, 160, 90), (196, 132, 72), (230, 190, 120)), (9.5, 11.5), 0.8),
    PlanetKind("Small Fire", ((214, 74, 44), (182, 54, 42)), (6.0, 7.5), 0.95),
    PlanetKind("Large Fire", ((214, 74, 44), (182, 54, 42)), (9.5, 11.5), 0.95),
    PlanetKind("Small Water", ((58, 118, 222), (40, 98, 200), (84, 152, 236)), (6.5, 8.0), 0.55),
    PlanetKind("Large Water", ((58, 118, 222), (40, 98, 200), (84, 152, 236)), (10.0, 12.0), 0.55),
    PlanetKind("Small Terran", ((72, 162, 110), (96, 170, 88)), (6.5, 8.0), 0.5),
    PlanetKind("Large Terran", ((72, 162, 110), (96, 170, 88)), (10.0, 12.0), 0.5),
    PlanetKind("Gas Planet", ((212, 172, 122), (200, 140, 92), (172, 122, 204)), (12.0, 14.5), 0.3, rings=True),
    PlanetKind("Large Gas", ((212, 172, 122), (200, 140, 92), (172, 122, 204)), (16.0, 18.5), 0.2, rings=True),
    PlanetKind("Small Rocky", ((150, 140, 132), (122, 114, 108), (176, 164, 150)), (5.0, 6.5), 0.6),
    PlanetKind("Toxic", ((170, 190, 40), (140, 160, 30)), (8.0, 10.0), 0.65),
    PlanetKind("Small Crystal", ((90, 200, 210), (150, 110, 230)), (5.5, 7.0), 0.35),
    PlanetKind("Molten", ((240, 100, 30), (220, 70, 20)), (8.0, 10.0), 1.0),
    PlanetKind("Jungle", ((110, 40, 120), (30, 120, 60), (20, 110, 110)), (8.0, 10.0), 0.5),
    PlanetKind("Bioluminescent", ((30, 70, 140), (40, 160, 150)), (8.0, 10.0), 0.45),
    PlanetKind("Mirror", ((205, 210, 220), (190, 200, 215)), (7.0, 8.5), 0.5),
    # у пояса радиус — внешний край пояса осколков (внутри пусто)
    PlanetKind("Belt", ((120, 220, 235), (170, 140, 240)), (15.0, 17.5), 0.4),
    PlanetKind("Small Ice", ((196, 228, 242), (164, 206, 232)), (5.5, 7.0), 0.15),
    PlanetKind("Large Ice", ((210, 236, 248), (176, 214, 236)), (10.0, 12.0), 0.05),
    # система белой звезды: разрушающиеся ледяные планеты с реликвиями
    PlanetKind("Crumbling Ice", ((200, 226, 240), (176, 210, 232)), (9.5, 9.5), 0.5),
)
_KIND_BY_NAME = {k.name: k for k in PLANET_KINDS}


@dataclass
class Planet:
    name: str
    kind: PlanetKind
    color: Color
    radius: float
    sector: Hex
    x: float
    y: float
    relics: list[str] = field(default_factory=list)   # реликвии на планете (пока — только у БЗ)


@dataclass
class Star:
    name: str
    radius: float
    color: Color
    glow_color: Color
    x: float = 0.0
    y: float = 0.0


@dataclass
class Station:
    """Станция (шестиугольник с мини-звездой внутри).

    kind="scanner" — сканер звезды типа target (ключ STAR_TYPES);
    kind="gate"    — врата в системе БЗ, ведут домой (target="home").
    ready=False — ещё строится (рисуется только контур)."""
    name: str
    radius: float   # радиус описанной окружности шестиугольника
    sector: Hex
    x: float
    y: float
    target: str = "white"
    kind: str = "scanner"
    ready: bool = True
    progress: float = 1.0   # ход постройки 0..1 (пока ready=False)


@dataclass
class Asteroid:
    """Астероид — пока просто голубая точка. К нему тоже можно летать."""
    index: int
    sector: Hex
    x: float
    y: float
    radius: float


@dataclass
class Sector:
    hex: Hex
    ring: int
    label: str
    planets: list[Planet] = field(default_factory=list)
    explored: bool = False   # открыт ли сектор (закрытые скрыты «туманом»)

    @property
    def zone_name(self) -> str:
        return {0: "Центр системы", 1: "Внутренний пояс"}.get(self.ring, "Внешний пояс")


@dataclass
class StarSystem:
    seed: int
    name: str
    layout: HexLayout
    star: Star
    sectors: dict[Hex, Sector]
    planets: list[Planet]
    stations: list[Station] = field(default_factory=list)
    kind: str = "home"   # "home" — домашняя система, иначе ключ из config.STAR_TYPES
    level: int = 0       # уровень звезды (белая: уровень сканера при находке, 1..10); 0 — без уровня
    asteroids: list[Asteroid] = field(default_factory=list)
    # вращение поясов (config.SECTOR_ROTATION): момент времени и исходные позиции объектов
    rot_time: float = 0.0
    _rot_base: dict = field(default_factory=dict, repr=False)

    # --- вращение поясов ------------------------------------------------------------
    # Объекты хранят текущие мировые x, y. Исходные («нулевые») позиции запоминаются при
    # первом повороте; станции, добавленные позже, создаются в исходных координатах.
    @property
    def rotates(self) -> bool:
        return self.kind in config.SECTOR_ROTATION

    def ring_angle(self, ring: int, t: float | None = None) -> float:
        """Угол поворота пояса (радианы; по часовой стрелке на экране)."""
        periods = config.SECTOR_ROTATION.get(self.kind)
        if not periods or ring <= 0:
            return 0.0
        period = periods[min(ring, len(periods)) - 1]
        full = 6 * ring * period                       # полный оборот пояса, с
        t = self.rot_time if t is None else t
        return 2 * math.pi * ((t % full) / full)

    @staticmethod
    def _rot(x: float, y: float, a: float) -> tuple[float, float]:
        c, s = math.cos(a), math.sin(a)
        return c * x - s * y, s * x + c * y

    def _objects(self):
        yield from self.planets
        yield from self.asteroids
        yield from self.stations

    def set_time(self, t: float) -> None:
        """Повернуть пояса к моменту t: обновить x, y всех объектов."""
        if not self.rotates:
            return
        self.rot_time = t
        alive = set()
        for obj in self._objects():
            key = id(obj)
            alive.add(key)
            base = self._rot_base.get(key)
            if base is None or base[0] is not obj:
                base = self._rot_base[key] = (obj, obj.x, obj.y, self.sectors[obj.sector].ring)
            _, bx, by, ring = base
            obj.x, obj.y = self._rot(bx, by, self.ring_angle(ring))
        for key in list(self._rot_base):
            if key not in alive:
                del self._rot_base[key]

    def to_base(self, x: float, y: float) -> tuple[float, float]:
        """Текущая мировая точка → исходные координаты (как если бы пояса не вращались)."""
        sector = self.sector_at(x, y)
        if sector is None or not self.rotates:
            return x, y
        return self._rot(x, y, -self.ring_angle(sector.ring))

    def sector_center(self, sector: Sector) -> tuple[float, float]:
        x, y = self.layout.hex_to_world(sector.hex)
        return self._rot(x, y, self.ring_angle(sector.ring)) if self.rotates else (x, y)

    def sector_corners(self, sector: Sector) -> list[tuple[float, float]]:
        pts = self.layout.corners(sector.hex)
        if not self.rotates:
            return pts
        a = self.ring_angle(sector.ring)
        return [self._rot(x, y, a) for x, y in pts]

    # --- объекты, между которыми летают корабли ------------------------------------
    # У каждого объекта постоянный id (по нему корабль запоминает, где стоит, — в сохранении):
    #   planet:<номер>, station:<тип звезды>, ast:<номер>
    def object_id(self, obj) -> str:
        if isinstance(obj, Planet):
            return f"planet:{self.planets.index(obj)}"
        if isinstance(obj, Station):
            return f"station:{obj.target}"
        if isinstance(obj, Asteroid):
            return f"ast:{obj.index}"
        raise TypeError(obj)

    def get_object(self, oid: str):
        kind, _, key = oid.partition(":")
        try:
            if kind == "planet":
                return self.planets[int(key)]
            if kind == "ast":
                return self.asteroids[int(key)]
            if kind == "station":
                return next(st for st in self.stations if st.target == key)
        except (ValueError, IndexError, StopIteration):
            pass
        return None

    def is_visible(self, obj) -> bool:
        return obj is not None and self.sectors[obj.sector].explored

    @property
    def visible_asteroids(self) -> list[Asteroid]:
        return [a for a in self.asteroids if self.sectors[a.sector].explored]

    def asteroid_at(self, x: float, y: float, tolerance: float = 0.0) -> Asteroid | None:
        best, best_d = None, float("inf")
        for a in self.visible_asteroids:
            d = math.hypot(a.x - x, a.y - y)
            if d <= a.radius + tolerance and d < best_d:
                best, best_d = a, d
        return best

    def object_at(self, x: float, y: float, tolerance: float = 0.0):
        """Видимый объект (станция, планета, астероид) в точке — цель для полёта."""
        return (self.station_at(x, y, tolerance) or self.planet_at(x, y, tolerance)
                or self.asteroid_at(x, y, tolerance))

    @staticmethod
    def orbit_point(obj) -> tuple[float, float]:
        """Точка орбиты — чуть ниже объекта. Корабли выстраиваются вокруг неё в ряд."""
        return obj.x, obj.y + obj.radius + config.ORBIT_OFFSET

    @property
    def radius(self) -> float:
        """Расстояние от центра до самого дальнего угла сетки."""
        return max(
            math.hypot(x, y) for h in self.sectors for x, y in self.layout.corners(h)
        )

    @property
    def visible_planets(self) -> list[Planet]:
        """Планеты в открытых секторах."""
        return [p for p in self.planets if self.sectors[p.sector].explored]

    def base_sector_at(self, x: float, y: float) -> Sector | None:
        """Сектор по исходным (неповёрнутым) координатам."""
        return self.sectors.get(self.layout.world_to_hex(x, y))

    def sector_at(self, x: float, y: float) -> Sector | None:
        """Сектор в текущей мировой точке (с учётом поворота поясов)."""
        if not self.rotates:
            return self.base_sector_at(x, y)
        rings = sorted({s.ring for s in self.sectors.values()})
        for ring in rings:
            ux, uy = self._rot(x, y, -self.ring_angle(ring))
            s = self.base_sector_at(ux, uy)
            if s is not None and s.ring == ring:
                return s
        return None

    def remove_station(self, target: str) -> None:
        self.stations = [st for st in self.stations if st.target != target]

    @property
    def visible_stations(self) -> list[Station]:
        return [st for st in self.stations if self.sectors[st.sector].explored]

    def station_at(self, x: float, y: float, tolerance: float = 0.0) -> Station | None:
        for st in self.visible_stations:
            if math.hypot(st.x - x, st.y - y) <= st.radius + tolerance:
                return st
        return None

    def planet_at(self, x: float, y: float, tolerance: float = 0.0) -> Planet | None:
        """Видимая планета в точке (в закрытых секторах планет «не видно»)."""
        sector = self.sector_at(x, y)
        if sector is None or not sector.explored:
            return None
        best, best_d = None, float("inf")
        for p in sector.planets:
            d = math.hypot(p.x - x, p.y - y)
            if d <= p.radius + tolerance and d < best_d:
                best, best_d = p, d
        return best


# --- генерация -----------------------------------------------------------------

_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _star_name(rng: random.Random) -> str:
    """Каталожное обозначение звезды: три латинские буквы и четыре цифры, например QIE-2175."""
    letters = "".join(rng.choice(_LETTERS) for _ in range(3))
    return f"{letters}-{rng.randrange(10000):04d}"


# Имя планеты = начальный слог + связка согласных + окончание на гласную:
# Me + rct + or = Merctor, Va + ld + ros = Valdros, Ke + ss + ia = Kessia.
# Иногда добавляется средний слог: Ca + l + i + st + on = Caliston.
_ONSETS = ("B", "C", "D", "F", "G", "H", "K", "L", "M", "N", "P", "R", "S", "T", "V", "Z",
           "Br", "Cr", "Dr", "Gr", "Kr", "Pr", "Tr", "Vr", "Th", "St", "Sh", "Ph", "X", "",)
_VOWELS = ("a", "e", "i", "o", "u", "a", "e", "o", "y", "ae", "ei", "au")
_LINKS = ("r", "l", "n", "s", "t", "d", "v", "m", "x", "th", "nd", "nt", "rd", "rn", "rt",
          "rc", "rct", "ld", "lv", "lt", "st", "ss", "ll", "rv", "nth", "sk", "rk")
_SIMPLE_LINKS = ("r", "l", "n", "s", "t", "d", "v", "m", "th")
_MID_VOWELS = ("a", "e", "i", "o", "u")
_ENDINGS = ("or", "on", "us", "is", "ia", "a", "os", "ar", "ex", "ion", "era", "ius", "ara",
            "ea", "ax", "en", "ir", "um", "us", "eth", "ion", "ova", "is", "e", "an")


def _planet_name(rng: random.Random) -> str:
    for _ in range(100):
        onset = rng.choice(_ONSETS)
        vowel = rng.choice(_VOWELS if onset else _MID_VOWELS)   # без согласной в начале — простая гласная
        name = onset + vowel
        if rng.random() < 0.3:   # средний слог
            name += rng.choice(_SIMPLE_LINKS) + rng.choice(_MID_VOWELS)
        name += rng.choice(_LINKS) + rng.choice(_ENDINGS)
        if 4 <= len(name) <= 9:
            return name.capitalize()
    return "Nova"


def _jitter(color: Color, rng: random.Random, amount: int = 14) -> Color:
    return tuple(max(0, min(255, c + rng.randint(-amount, amount))) for c in color)  # type: ignore[return-value]


def _angle_from_top(x: float, y: float) -> float:
    """Угол по часовой стрелке от направления «вверх» (для нумерации секторов)."""
    return math.atan2(x, -y) % (2 * math.pi)


GAS_RING_SPAN = 2.35        # кольца газовой планеты — до 2.35 её радиуса (как в шейдере)


def clearance(kind: PlanetKind, radius: float) -> float:
    """Сколько места планета занимает вокруг центра (с кольцами)."""
    return radius * GAS_RING_SPAN if kind.rings else radius


def ring_bands(layout: HexLayout, sectors: dict, gap: float | None = None) -> dict[int, tuple[float, float]]:
    """Пояс → (от, до): на каком расстоянии от звезды могут быть края его объектов.

    Пояса вращаются по круговым орбитам с разной скоростью, поэтому объекты соседних поясов
    рано или поздно проезжают друг мимо друга. Если их «дорожки» по расстоянию от звезды не
    пересекаются (и между ними зазор config.RING_GAP), наложения не будет никогда."""
    gap = config.RING_GAP if gap is None else gap
    dist: dict[int, list[float]] = {}
    for h, sector in sectors.items():
        if sector.ring > 0:
            dist.setdefault(sector.ring, []).append(math.hypot(*layout.hex_to_world(h)))
    rings = sorted(dist)
    bounds = {k: (max(dist[k]) + min(dist[k + 1])) / 2 for k in rings if k + 1 in dist}
    bands = {}
    for k in rings:
        lo = bounds[k - 1] + gap / 2 if k - 1 in bounds else 0.0
        hi = bounds[k] - gap / 2 if k in bounds else math.inf
        bands[k] = (lo, hi)
    return bands


def in_band(x: float, y: float, ext: float, band: tuple[float, float] | None) -> bool:
    if band is None:
        return True
    d = math.hypot(x, y)
    return d - ext >= band[0] and d + ext <= band[1]


def _place_in_sector(
    rng: random.Random, center: tuple[float, float], limit: float, radii: list[float],
    band: tuple[float, float] | None = None, exts: list[float] | None = None,
) -> list[tuple[float, float]]:
    """Случайно расставляет круги заданных радиусов внутри круга limit без пересечений.
    band — допустимые расстояния от звезды для краёв (с учётом exts — места под кольца)."""
    exts = exts or radii
    order = sorted(range(len(radii)), key=lambda i: -radii[i])  # сначала крупные
    for _ in range(300):
        placed: dict[int, tuple[float, float]] = {}
        for i in order:
            r = radii[i]
            for _ in range(80):
                d = (limit - r) * math.sqrt(rng.random())   # равномерно по площади круга
                a = rng.uniform(0, 2 * math.pi)
                x, y = d * math.cos(a), d * math.sin(a)
                if not in_band(center[0] + x, center[1] + y, exts[i], band):
                    continue
                if all(
                    math.hypot(x - px, y - py) >= r + radii[j] + config.PLANET_GAP
                    for j, (px, py) in placed.items()
                ):
                    placed[i] = (x, y)
                    break
            else:
                break
        if len(placed) == len(radii):
            return [(center[0] + placed[i][0], center[1] + placed[i][1]) for i in range(len(radii))]
    if band is not None and len(radii) == 1:
        # не нашлось места — на луче к центру сектора, на середине допустимой «дорожки»
        cd = math.hypot(*center) or 1.0
        lo, hi = band[0] + exts[0], min(band[1] - exts[0], cd + limit - radii[0])
        d = cd if lo <= cd <= hi else (lo + hi) / 2 if lo <= hi else cd
        return [(center[0] / cd * d, center[1] / cd * d)]
    # Запасной вариант, если случайно разместить не удалось (крупные планеты + большой
    # PLANET_GAP): ставим планеты как можно дальше друг от друга — у самого края
    # сектора, равномерно по кругу, с поворотом на случайный угол.
    base = rng.uniform(0, 2 * math.pi)
    n = len(radii)
    return [
        (center[0] + (limit - r) * math.cos(base + 2 * math.pi * i / n),
         center[1] + (limit - r) * math.sin(base + 2 * math.pi * i / n))
        for i, r in enumerate(radii)
    ]


def _make_sectors(layout: HexLayout, rings: int) -> dict[Hex, Sector]:
    """Центр + пояса. Буква — столбец слева направо (A, B, C, ...), номер — место в столбце
    сверху вниз. При трёх поясах: A1..A4, B1..B5, ..., G1..G4, звезда — в D4."""
    sectors: dict[Hex, Sector] = {}
    cells = hex_spiral(ORIGIN, rings)
    for ring in range(rings + 1):
        ring_cells = [h for h in cells if h.distance(ORIGIN) == ring]
        ring_cells.sort(key=lambda h: _angle_from_top(*layout.hex_to_world(h)))
        for h in ring_cells:
            column = chr(ord("A") + h.q + rings)
            number = h.r - max(-rings, -h.q - rings) + 1
            sectors[h] = Sector(h, ring, f"{column}{number}")
    return sectors


def _radius(rng: random.Random, kind: PlanetKind) -> float:
    """Размер планеты: случайный в пределах вида, умноженный на общий config.PLANET_SCALE."""
    return rng.uniform(*kind.radius_range) * config.PLANET_SCALE


def _add_planet(rng, sectors, planets, kind: PlanetKind, h: Hex, radius: float, x: float, y: float) -> None:
    planet = Planet("", kind, _jitter(rng.choice(kind.colors), rng), radius, h, x, y)
    planets.append(planet)
    sectors[h].planets.append(planet)


def _name_planets(rng: random.Random, planets: list[Planet]) -> None:
    """Уникальные имена; список планет упорядочивается по удалённости от звезды."""
    planets.sort(key=lambda p: (math.hypot(p.x, p.y), _angle_from_top(p.x, p.y)))
    used: set = set()
    for p in planets:
        name = _planet_name(rng)
        while name in used:
            name = _planet_name(rng)
        used.add(name)
        p.name = name


def generate_system(
    seed: int | None = None,
    rings: int = config.GRID_RINGS,
    max_per_sector: int = config.MAX_PLANETS_PER_SECTOR,
    hex_size: float = config.HEX_SIZE,
) -> StarSystem:
    """Домашняя система с жёлтой звездой.

    Открыты: сектор звезды и стартовый сектор первого пояса (фиксированные планеты).
    Соседний с ним сектор первого пояса (пока закрыт) — сканеры белой, голубой и квантовой
    звёзд. Сканер белой звезды игрок строит сам.
    """
    if seed is None:
        seed = random.randrange(1, 1_000_000)
    rng = random.Random(seed)
    layout = HexLayout(hex_size)
    sectors = _make_sectors(layout, rings)
    outer = [h for h in sectors if h != ORIGIN]

    ring1 = [h for h in outer if sectors[h].ring == 1]
    start = rng.choice(ring1)
    scan = rng.choice([h for h in ring1 if h.distance(start) == 1])   # сосед по поясу
    for h in (ORIGIN, start):           # сектор сканеров пока закрыт (станции в нём есть)
        sectors[h].explored = True
    # Состав планет всегда один и тот же (config.HOME_PLANETS); от зерна зависят только
    # места, имена, цвета и размеры в пределах вида.
    start_kinds = [_KIND_BY_NAME[name] for name in config.START_SECTOR_KINDS]
    rest = list(config.HOME_PLANETS)
    for name in config.START_SECTOR_KINDS:
        rest.remove(name)
    rest_kinds = [_KIND_BY_NAME[name] for name in rest]
    others = [h for h in outer if h not in (start, scan)]
    if len(rest_kinds) > len(others) * max_per_sector:
        raise ValueError("Планет больше, чем помещается в секторах")

    # Остальные планеты случайно распределяем по закрытым секторам (не больше max_per_sector).
    # Свой генератор — тогда имя звезды и станции не зависят от списка планет в config.
    mix = random.Random(seed * 104729 + 3)
    counts = {h: 0 for h in others}
    for _ in range(len(rest_kinds)):
        free = [h for h in others if counts[h] < max_per_sector]
        counts[mix.choice(free)] += 1
    # Какая планета в каком секторе: «горячие» чаще ближе к звезде, «холодные» — дальше,
    # но с большим разбросом (бывает и лёд во втором поясе, и лава в четвёртом).
    slots = [h for h in others for _ in range(counts[h])]
    slots.sort(key=lambda h: sectors[h].ring + mix.uniform(-1.3, 1.3))
    rest_kinds.sort(key=lambda k: (1.0 - k.heat) * (rings - 1) + 1 + mix.uniform(-1.3, 1.3))
    by_sector: dict = {}
    for h, k in zip(slots, rest_kinds):
        by_sector.setdefault(h, []).append(k)

    star = Star(_star_name(rng), config.STAR_RADIUS, config.STAR_COLOR, config.STAR_GLOW_COLOR)
    limit = layout.inner_radius * config.PLACEMENT_FRACTION
    bands = ring_bands(layout, sectors) if "home" in config.SECTOR_ROTATION else {}
    planets: list[Planet] = []

    # Стартовый сектор: фиксированные планеты.
    radii = [_radius(rng, k) for k in start_kinds]
    positions = _place_in_sector(rng, layout.hex_to_world(start), limit, radii, bands.get(1),
                                 [clearance(k, r) for k, r in zip(start_kinds, radii)])
    for kind, radius, (x, y) in zip(start_kinds, radii, positions):
        _add_planet(rng, sectors, planets, kind, start, radius, x, y)

    # Сектор сканеров: станции ровным кругом, повёрнутым на случайный угол.
    stations: list[Station] = []
    cx, cy = layout.hex_to_world(scan)
    targets = [t for t in config.STAR_TYPES if t != "white"]   # сканер БЗ игрок строит сам
    base = rng.uniform(0, 2 * math.pi)
    for i, target in enumerate(targets):
        a = base + 2 * math.pi * i / len(targets)
        d = config.STATION_CLUSTER_RADIUS if len(targets) > 1 else 0.0
        stations.append(Station(config.STAR_TYPES[target]["scanner"], config.STATION_RADIUS, scan,
                                cx + d * math.cos(a), cy + d * math.sin(a), target))

    # Остальные сектора.
    for h in others:
        kinds = by_sector.get(h)
        if not kinds:
            continue
        radii = [_radius(rng, k) for k in kinds]
        positions = _place_in_sector(rng, layout.hex_to_world(h), limit, radii, bands.get(sectors[h].ring),
                                     [clearance(k, r) for k, r in zip(kinds, radii)])
        for kind, radius, (x, y) in zip(kinds, radii, positions):
            _add_planet(rng, sectors, planets, kind, h, radius, x, y)

    _name_planets(rng, planets)
    system = StarSystem(seed, star.name, layout, star, sectors, planets, stations)
    _add_asteroids(system)
    return system


def _add_asteroids(system: StarSystem) -> None:
    """Астероиды: в каждом секторе, кроме сектора звезды, от ASTEROIDS_PER_SECTOR[0] до [1] штук (только в системах
    из ASTEROID_SYSTEMS). Свой генератор случайных чисел — планеты от этого не меняются."""
    if system.kind not in config.ASTEROID_SYSTEMS:
        return
    rng = random.Random(system.seed * 7919 + 17)
    layout = system.layout
    limit = layout.inner_radius * 0.86
    lo, hi = config.ASTEROIDS_PER_SECTOR
    bands = ring_bands(layout, system.sectors) if system.kind in config.SECTOR_ROTATION else {}
    for h in sorted(system.sectors, key=lambda c: (c.q, c.r)):
        if h == ORIGIN:
            continue                          # в секторе звезды водорода (астероидов) нет
        cx, cy = layout.hex_to_world(h)
        band = bands.get(system.sectors[h].ring)
        blockers = [(p.x, p.y, clearance(p.kind, p.radius) + 7) for p in system.sectors[h].planets]
        blockers += [(st.x, st.y, st.radius + 6) for st in system.stations if st.sector == h]
        placed: list[Asteroid] = []
        for _ in range(rng.randint(lo, hi)):
            r = rng.uniform(*config.ASTEROID_RADIUS)
            for _ in range(80):
                d = (limit - r) * math.sqrt(rng.random())
                a = rng.uniform(0, 2 * math.pi)
                x, y = cx + d * math.cos(a), cy + d * math.sin(a)
                if not in_band(x, y, r + 2, band):
                    continue
                if all(math.hypot(x - bx, y - by) >= br + r for bx, by, br in blockers) and \
                        all(math.hypot(x - o.x, y - o.y) >= o.radius + r + 5 for o in placed):
                    placed.append(Asteroid(len(system.asteroids) + len(placed), h, x, y, r))
                    break
        system.asteroids.extend(placed)


def generate_star_system(kind: str, seed: int | None = None, hex_size: float = config.HEX_SIZE) -> StarSystem:
    """Система звезды заданного типа (ключ config.STAR_TYPES): все сектора открыты,
    планеты по одной в случайных секторах."""
    spec = config.STAR_TYPES[kind]
    if seed is None:
        seed = random.randrange(1, 1_000_000)
    rng = random.Random(seed)
    layout = HexLayout(hex_size)
    sectors = _make_sectors(layout, spec["rings"])
    for sector in sectors.values():
        sector.explored = True

    star = Star(_star_name(rng), spec["star_radius"], spec["color"], spec["glow"])
    kinds = [_KIND_BY_NAME[name] for name in spec["planet_kinds"]]
    limit = layout.inner_radius * config.PLACEMENT_FRACTION
    planets: list[Planet] = []
    outer = [h for h in sectors if h != ORIGIN]
    if spec["planets"] > len(outer):
        raise ValueError(f"{kind}: планет больше, чем секторов")
    for h in rng.sample(outer, spec["planets"]):
        pk = rng.choice(kinds)
        radius = _radius(rng, pk)
        band = ring_bands(layout, sectors).get(sectors[h].ring) if kind in config.SECTOR_ROTATION else None
        (x, y), = _place_in_sector(rng, layout.hex_to_world(h), limit, [radius], band, [clearance(pk, radius)])
        _add_planet(rng, sectors, planets, pk, h, radius, x, y)

    _name_planets(rng, planets)
    system = StarSystem(seed, star.name, layout, star, sectors, planets, [], kind=kind)
    _add_asteroids(system)
    return system


RELIC_NAME = "Relic"   # подпись реликвии в списке (пока у всех одна)


def white_planets(level: int) -> int:
    """Сколько планет у БЗ, найденной сканером уровня level."""
    table = config.WHITE_PLANETS_BY_LEVEL
    return table[max(1, min(int(level), len(table))) - 1]


def white_rings(level: int) -> int:
    """Сколько поясов секторов у БЗ, найденной сканером уровня level."""
    table = config.WHITE_RINGS_BY_LEVEL
    return table[max(1, min(int(level), len(table))) - 1]


def generate_white_system(seed: int | None = None, level: int = 1,
                          hex_size: float = config.HEX_SIZE) -> StarSystem:
    """Система найденной белой звезды.

    Поясов и планет — по уровню сканера (white_rings, white_planets). Врата домой — в центре
    случайного сектора внешнего пояса (на любом уровне). Разрушающиеся ледяные планеты (с
    реликвиями) — по одной в случайных секторах (кроме звезды и врат), в случайной точке сектора;
    остальные сектора — только астероиды. Всё открыто."""
    spec = config.STAR_TYPES["white"]
    if seed is None:
        seed = random.randrange(1, 1_000_000)
    rng = random.Random(seed)
    layout = HexLayout(hex_size)
    rings = white_rings(level)
    sectors = _make_sectors(layout, rings)
    for sector in sectors.values():
        sector.explored = True
    star = Star(_star_name(rng), spec["star_radius"], spec["color"], spec["glow"])
    outer = sorted((h for h in sectors if sectors[h].ring == rings), key=lambda c: (c.q, c.r))
    gate_hex = rng.choice(outer)
    gx, gy = layout.hex_to_world(gate_hex)
    gate = Station("Врата домой", config.STATION_RADIUS, gate_hex, gx, gy, target="home", kind="gate")
    kinds = [_KIND_BY_NAME[name] for name in spec["planet_kinds"]]
    planets: list[Planet] = []
    count = white_planets(level)
    free = sorted((h for h in sectors if h != ORIGIN and h != gate_hex), key=lambda c: (c.q, c.r))
    bands = ring_bands(layout, sectors) if "white" in config.SECTOR_ROTATION else {}
    limit = layout.inner_radius * config.PLACEMENT_FRACTION
    for h in rng.sample(free, min(count, len(free))):
        pk = rng.choice(kinds)
        radius = _radius(rng, pk)
        (x, y), = _place_in_sector(rng, layout.hex_to_world(h), limit, [radius],
                                   bands.get(sectors[h].ring), [clearance(pk, radius)])
        _add_planet(rng, sectors, planets, pk, h, radius, x, y)
    _name_planets(rng, planets)
    for p in planets:
        p.relics = [RELIC_NAME] * config.WHITE_RELICS_PER_PLANET
    system = StarSystem(seed, star.name, layout, star, sectors, planets, [gate], kind="white",
                        level=max(1, min(int(level), config.WHITE_MAX_LEVEL)))
    _add_asteroids(system)
    return system


def valid_station_site(system: StarSystem, x: float, y: float,
                       radius: float = config.STATION_RADIUS, ignore=None) -> bool:
    """Можно ли поставить станцию в точку: открытый сектор, не у края, не у планет,
    звезды, других станций и астероидов. ignore — станция, которую переносят (её не считать)."""
    sector = system.sector_at(x, y)
    if sector is None or not sector.explored:
        return False
    cx, cy = system.sector_center(sector)
    if math.hypot(x - cx, y - cy) + radius + config.SITE_EDGE_MARGIN > system.layout.inner_radius:
        return False
    if system.rotates:                    # не на «дорожке» соседнего пояса (иначе наедут при вращении)
        band = ring_bands(system.layout, system.sectors).get(sector.ring)
        if not in_band(*system.to_base(x, y), radius + 4, band):
            return False
    # Отступ от планет и станций: не меньше места под ряд кораблей на их орбите. Пояс вращается
    # целиком, а ряд кораблей всегда «под» объектом — со временем он может оказаться с любой
    # стороны, поэтому держим отступ по кругу (иначе корабли закроют станцию от кликов).
    gap = max(config.SITE_PLANET_MARGIN, config.ORBIT_OFFSET + config.SHIP_SPACING + 2)
    star = system.star
    if math.hypot(x - star.x, y - star.y) < star.radius * 2.5 + radius:
        return False
    for p in system.planets:
        if math.hypot(x - p.x, y - p.y) < p.radius + radius + gap:
            return False
    for st in system.stations:
        if st is ignore:
            continue
        if math.hypot(x - st.x, y - st.y) < st.radius + radius + gap:
            return False
    for a in system.asteroids:
        if math.hypot(x - a.x, y - a.y) < a.radius + radius + 3:
            return False
    return True
