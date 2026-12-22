"""Сканеры секторов (Short / Large Range) и верфь. Не зависит от pygame.

Short Range Scanner игрок ставит в открытом секторе домашней системы; он открывает соседний
закрытый сектор (соседний сейчас — пояса вращаются, и соседи между поясами меняются; выбранный
сектор открывается, даже если потом уедет). Large Range Scanner открывает любой закрытый сектор.
Один сканер — один сектор за раз, SECTOR_SCAN_TIME секунд (реальное время, идёт и при
выключенной игре). Цена очередного Short Range Scanner растёт: SR_SCANNER_COSTS[n].

Верфь: одна, 12 уровней, вместимость флота SHIPYARD_BASE_SHIPS + (уровень - 1).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import config
from .speedup import crystals_for
from .hexgrid import Hex
from .starsystem import Station, StarSystem, Sector, valid_station_site

SHORT, LONG = "short", "long"
NAMES = {SHORT: "Short Range Scanner", LONG: "Large Range Scanner"}
KINDS = {SHORT: "srscan", LONG: "lrscan"}
LR_TARGET = "lrscan"
SHIPYARD_TARGET = "shipyard"


def _dist_to_polygon(px: float, py: float, pts: list) -> float:
    """Расстояние от точки до многоугольника (0 — точка внутри)."""
    inside = False
    best = math.inf
    n = len(pts)
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        if (y1 > py) != (y2 > py) and px < x1 + (py - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / ((dx * dx + dy * dy) or 1.0)))
        best = min(best, math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)))
    return 0.0 if inside else best


def scan_circle(system: StarSystem, sector: Sector) -> tuple[float, float, float]:
    """Круг Short Range Scanner: (x, y, радиус) — вокруг его сектора (с учётом поворота поясов)."""
    cx, cy = system.sector_center(sector)
    return cx, cy, system.layout.size * config.SR_SCANNER_RANGE


def adjacent_now(system: StarSystem, sector: Sector) -> list[Sector]:
    """Сектора вокруг sector — все, что сейчас задевают круг сканера (scan_circle). Пояса
    вращаются, поэтому набор соседей из других поясов со временем меняется."""
    cx, cy, rad = scan_circle(system, sector)
    return [o for o in system.sectors.values()
            if o is not sector and _dist_to_polygon(cx, cy, system.sector_corners(o)) <= rad]


def _station(home: StarSystem, name, x, y, target, kind, ready) -> Station:
    sector = home.base_sector_at(x, y)
    return Station(name, config.STATION_RADIUS, sector.hex if sector else Hex(0, 0), x, y,
                   target=target, kind=kind, ready=ready)


# --- сканеры секторов -------------------------------------------------------------------
@dataclass
class SectorScanners:
    # сканер: {"id", "kind", "pos": [x, y] (без поворота), "ready_at", "scan": [q, r] | None, "done_at"}
    items: list = field(default_factory=list)
    next_id: int = 1

    # --- запросы ---------------------------------------------------------------------
    def count(self, kind: str) -> int:
        return sum(1 for it in self.items if it["kind"] == kind)

    def limit(self, kind: str) -> int:
        return len(config.SR_SCANNER_COSTS) if kind == SHORT else config.LR_SCANNER_LIMIT

    def cost(self, kind: str) -> int | None:
        """Цена следующего сканера (None — лимит)."""
        n = self.count(kind)
        if n >= self.limit(kind):
            return None
        return config.SR_SCANNER_COSTS[n] if kind == SHORT else config.LR_SCANNER_COST

    def build_time(self, kind: str) -> float:
        return config.SR_SCANNER_BUILD_TIME if kind == SHORT else config.LR_SCANNER_BUILD_TIME

    def can_build(self, kind: str, credits: int) -> bool:
        c = self.cost(kind)
        return c is not None and credits >= c

    def get(self, sid: str) -> dict | None:
        return next((it for it in self.items if it["id"] == sid), None)

    def number(self, sid: str) -> int:
        """Порядковый номер Short Range Scanner (1..12) — для заголовка окна."""
        shorts = [it["id"] for it in self.items if it["kind"] == SHORT]
        return shorts.index(sid) + 1 if sid in shorts else 0

    @staticmethod
    def state(it: dict, now: float) -> str:
        if now < it["ready_at"]:
            return "building"
        return "scanning" if it.get("scan") else "idle"

    def targets(self) -> set:
        """Сектора, которые уже открываются (их нельзя выбрать вторым сканером)."""
        return {Hex(*it["scan"]) for it in self.items if it.get("scan")}

    def candidates(self, sid: str, home: StarSystem, now: float) -> list[Sector]:
        """Какие сектора этот сканер может открыть сейчас."""
        it = self.get(sid)
        if it is None or self.state(it, now) != "idle":
            return []
        busy = self.targets()
        if it["kind"] == LONG:
            pool = list(home.sectors.values())
        else:
            st = home.get_object(f"station:{sid}")
            if st is None:
                return []
            pool = adjacent_now(home, home.sectors[st.sector])
        return [s for s in pool if not s.explored and s.hex not in busy]

    # --- действия --------------------------------------------------------------------
    def place(self, kind: str, home: StarSystem, x: float, y: float, player, now: float) -> str | None:
        """Поставить сканер (списывает кредиты). Возвращает id станции или None."""
        cost = self.cost(kind)
        if cost is None or player.currencies.get("credits", 0) < cost or not valid_station_site(home, x, y):
            return None
        player.currencies["credits"] -= cost
        sid = LR_TARGET if kind == LONG else f"sr{self.next_id}"
        if kind == SHORT:
            self.next_id += 1
        bx, by = home.to_base(x, y)
        self.items.append({"id": sid, "kind": kind, "pos": [float(bx), float(by)],
                           "ready_at": now + self.build_time(kind), "scan": None, "done_at": 0.0})
        self.attach(home, now)
        home.set_time(home.rot_time)
        return sid

    def attach(self, home: StarSystem, now: float) -> None:
        for it in self.items:
            home.remove_station(it["id"])
            x, y = it["pos"]
            home.stations.append(_station(home, NAMES[it["kind"]], x, y, it["id"], KINDS[it["kind"]],
                                          now >= it["ready_at"]))

    def start_scan(self, sid: str, sector: Sector, home: StarSystem, now: float) -> bool:
        if sector not in self.candidates(sid, home, now):
            return False
        it = self.get(sid)
        it["scan"] = [sector.hex.q, sector.hex.r]
        it["done_at"] = now + config.SECTOR_SCAN_TIME
        return True

    def scan_left(self, it: dict, now: float) -> float:
        return max(0.0, it["done_at"] - now) if it.get("scan") else 0.0

    def speedup_cost(self, it: dict, now: float) -> int:
        """Кристаллов, чтобы открыть сектор сейчас."""
        return crystals_for(self.scan_left(it, now))

    def speed_up(self, sid: str, player, now: float) -> bool:
        """Открыть сектор сразу за кристаллы (сам сектор откроется в ближайшем update)."""
        it = self.get(sid)
        if it is None or not it.get("scan"):
            return False
        cost = self.speedup_cost(it, now)
        if cost <= 0 or player.currencies.get("crystals", 0) < cost:
            return False
        player.currencies["crystals"] -= cost
        it["done_at"] = now
        return True

    def update(self, home: StarSystem, now: float) -> list[tuple]:
        """События: ("built", id), ("explored", id, Hex)."""
        events = []
        for it in self.items:
            st = home.get_object(f"station:{it['id']}")
            if st is not None and not st.ready:
                t = self.build_time(it["kind"])
                st.progress = 1.0 if t <= 0 else min(1.0, 1.0 - (it["ready_at"] - now) / t)
                if now >= it["ready_at"]:
                    st.ready, st.progress = True, 1.0
                    events.append(("built", it["id"]))
            if it.get("scan") and now >= it["done_at"]:
                h = Hex(*it["scan"])
                it["scan"] = None
                sector = home.sectors.get(h)
                if sector is not None and not sector.explored:
                    sector.explored = True
                    events.append(("explored", it["id"], h))
        return events

    # --- сохранение ------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"items": [dict(it) for it in self.items], "next_id": self.next_id}

    @classmethod
    def from_dict(cls, d: dict | None) -> "SectorScanners":
        d = d or {}
        items = []
        for it in d.get("items") or []:
            if it.get("kind") not in (SHORT, LONG) or not it.get("pos"):
                continue
            items.append({"id": str(it["id"]), "kind": it["kind"], "pos": list(it["pos"]),
                          "ready_at": float(it.get("ready_at") or 0.0),
                          "scan": list(it["scan"]) if it.get("scan") else None,
                          "done_at": float(it.get("done_at") or 0.0)})
        return cls(items=items, next_id=int(d.get("next_id") or 1))


# --- верфь ------------------------------------------------------------------------------
def shipyard_capacity(level: int) -> int:
    return config.SHIPYARD_BASE_SHIPS + max(0, level - 1) if level > 0 else 0


@dataclass
class Shipyard:
    pos: tuple | None = None
    ready_at: float = 0.0
    level: int = 0                         # 0 — нет верфи; иначе 1..SHIPYARD_MAX_LEVEL
    upgrade_done_at: float = 0.0           # > 0 — идёт улучшение до level + 1
    production: dict | None = None         # строится корабль: {"type", "done_at"}

    @property
    def built(self) -> int:
        return 1 if self.pos is not None else 0

    def state(self, now: float) -> str:
        if self.pos is None:
            return "none"
        if now < self.ready_at:
            return "building"
        return "upgrading" if self.upgrade_done_at > 0 else "ready"

    def capacity(self, now: float | None = None) -> int:
        """Сколько кораблей вмещает (по уровню; строить корабли можно, когда верфь готова)."""
        if self.pos is None:
            return 0
        return shipyard_capacity(self.level)

    def cost(self) -> int:
        return config.SHIPYARD_COSTS[0]

    def can_build(self, credits: int) -> bool:
        return self.pos is None and credits >= self.cost()

    def next_cost(self) -> int | None:
        if self.level >= config.SHIPYARD_MAX_LEVEL:
            return None
        return config.SHIPYARD_COSTS[self.level]          # до уровня level + 1

    def can_upgrade(self, credits: int, now: float) -> bool:
        c = self.next_cost()
        return self.state(now) == "ready" and c is not None and credits >= c

    def upgrade_left(self, now: float) -> float:
        return max(0.0, self.upgrade_done_at - now) if self.upgrade_done_at > 0 else 0.0

    # --- производство кораблей ---------------------------------------------------------
    def can_produce(self, ship_type: str, credits: int, ships: int, now: float) -> bool:
        """Можно ли заложить корабль: верфь построена, ничего не строится, хватает кредитов и
        места (ships — сколько кораблей уже есть)."""
        spec = config.SHIP_BUILD.get(ship_type)
        return (spec is not None and self.state(now) in ("ready", "upgrading") and self.production is None
                and ships < self.capacity(now) and credits >= spec["credits"])

    def produce(self, ship_type: str, player, ships: int, now: float) -> bool:
        if not self.can_produce(ship_type, player.currencies.get("credits", 0), ships, now):
            return False
        spec = config.SHIP_BUILD[ship_type]
        player.currencies["credits"] -= spec["credits"]
        self.production = {"type": ship_type, "done_at": now + spec["time"]}
        return True

    def production_left(self, now: float) -> float:
        return max(0.0, self.production["done_at"] - now) if self.production else 0.0

    def place(self, home: StarSystem, x: float, y: float, player, now: float) -> bool:
        if not self.can_build(player.currencies.get("credits", 0)) or not valid_station_site(home, x, y):
            return False
        player.currencies["credits"] -= self.cost()
        bx, by = home.to_base(x, y)
        self.pos = (float(bx), float(by))
        self.level = 1
        self.ready_at = now + config.SHIPYARD_BUILD_TIME
        self.attach(home, now)
        home.set_time(home.rot_time)
        return True

    def attach(self, home: StarSystem, now: float) -> None:
        home.remove_station(SHIPYARD_TARGET)
        if self.pos is None:
            return
        x, y = self.pos
        home.stations.append(_station(home, "Shipyard", x, y, SHIPYARD_TARGET, "shipyard", now >= self.ready_at))

    def start_upgrade(self, player, now: float) -> bool:
        if not self.can_upgrade(player.currencies.get("credits", 0), now):
            return False
        player.currencies["credits"] -= self.next_cost()
        self.upgrade_done_at = now + config.SHIPYARD_UPGRADE_TIME
        return True

    def update(self, home: StarSystem, now: float) -> list[str]:
        events = []
        st = home.get_object(f"station:{SHIPYARD_TARGET}")
        if st is not None and not st.ready:
            t = config.SHIPYARD_BUILD_TIME
            st.progress = 1.0 if t <= 0 else min(1.0, 1.0 - (self.ready_at - now) / t)
            if now >= self.ready_at:
                st.ready, st.progress = True, 1.0
                events.append("built")
        if self.upgrade_done_at > 0 and now >= self.upgrade_done_at:
            self.upgrade_done_at = 0.0
            self.level = min(config.SHIPYARD_MAX_LEVEL, self.level + 1)
            events.append("upgraded")
        if self.production and now >= self.production["done_at"]:
            events.append(f"produced:{self.production['type']}")     # корабль создаёт приложение
            self.production = None
        return events

    def to_dict(self) -> dict:
        return {"pos": list(self.pos) if self.pos else None, "ready_at": self.ready_at,
                "level": self.level, "upgrade_done_at": self.upgrade_done_at,
                "production": dict(self.production) if self.production else None}

    @classmethod
    def from_dict(cls, d: dict | None) -> "Shipyard":
        d = d or {}
        pos = d.get("pos")
        level = max(1, min(config.SHIPYARD_MAX_LEVEL, int(d.get("level") or 1))) if pos else 0
        return cls(pos=tuple(pos) if pos else None, ready_at=float(d.get("ready_at") or 0.0), level=level,
                   upgrade_done_at=float(d.get("upgrade_done_at") or 0.0) if pos else 0.0,
                   production=dict(d["production"]) if pos and d.get("production") else None)
