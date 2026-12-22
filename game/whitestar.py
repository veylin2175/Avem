"""Сканер белой звезды и сама БЗ: постройка, уровни, поиск, время жизни. Не зависит от pygame.

Все таймеры — в реальном времени (метки time.time()), поэтому идут и при выключенной игре:
сохранение хранит моменты «построится в», «улучшится в», «поиск закончится в», «взорвётся в».
Методы принимают now — текущее время (в тестах его подставляют вручную).

Состояния сканера:  none → building → idle → scanning → found → (сверхновая) → idle
Улучшение (upgrading) — из idle или found; пока оно идёт, искать нельзя.
Уровень сканера (1..10) задаёт число поясов секторов у найденной БЗ.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from . import config
from .speedup import crystals_for
from .hexgrid import Hex
from .starsystem import Station, StarSystem, generate_white_system, valid_station_site

NONE, BUILDING, UPGRADING, IDLE, SCANNING, FOUND = "none", "building", "upgrading", "idle", "scanning", "found"
SCANNER_NAME = "Сканер БЗ"


def scan_cost(level: int) -> int:
    table = config.WHITE_SCAN_COST_BY_LEVEL
    return int(table[max(1, min(int(level), len(table))) - 1])


@dataclass
class WhiteStarProgram:
    scanner_pos: tuple | None = None     # (x, y) сканера в домашней системе (без поворота поясов)
    scanner_ready_at: float = 0.0        # когда достроится
    level: int = 1                       # уровень сканера
    upgrade_done_at: float | None = None # когда закончится улучшение (до level + 1)
    scan_done_at: float | None = None    # когда закончится поиск
    star_seed: int | None = None         # найденная БЗ (из seed генерируется вся система)
    star_level: int = 1                  # уровнем сканера в момент находки задаётся размер БЗ
    star_dies_at: float | None = None    # когда станет сверхновой
    relics_taken: dict = field(default_factory=dict)   # планета → сколько реликвий с неё увезли
    loading: list = field(default_factory=list)        # погрузки: ship, oid, planet, index, done_at

    # --- запросы -------------------------------------------------------------------------
    @property
    def built(self) -> int:
        return 1 if self.scanner_pos is not None else 0

    def upgrading(self, now: float) -> bool:
        return self.upgrade_done_at is not None and now < self.upgrade_done_at

    def state(self, now: float) -> str:
        if self.scanner_pos is None:
            return NONE
        if now < self.scanner_ready_at:
            return BUILDING
        if self.star_seed is not None:
            return FOUND
        if self.scan_done_at is not None:
            return SCANNING
        if self.upgrading(now):
            return UPGRADING
        return IDLE

    def build_left(self, now: float) -> float:
        return max(0.0, self.scanner_ready_at - now)

    def scan_left(self, now: float) -> float:
        return max(0.0, (self.scan_done_at or now) - now)

    def life_left(self, now: float) -> float:
        return max(0.0, (self.star_dies_at or now) - now)

    def upgrade_left(self, now: float) -> float:
        return max(0.0, (self.upgrade_done_at or now) - now)

    @property
    def star_alive(self) -> bool:
        return self.star_seed is not None

    @property
    def max_level(self) -> bool:
        return self.level >= config.WHITE_MAX_LEVEL

    def next_upgrade(self) -> tuple[int, float] | None:
        """(кредитов, секунд) на улучшение до следующего уровня или None (максимум)."""
        return None if self.max_level else config.WHITE_UPGRADES.get(self.level + 1)

    def scan_cost(self) -> int:
        """Водорода за поиск на текущем уровне сканера (WHITE_SCAN_COST_BY_LEVEL)."""
        return scan_cost(self.level)

    def speedup_cost(self, now: float) -> int:
        """Кристаллов, чтобы закончить улучшение сейчас."""
        return crystals_for(self.upgrade_left(now))

    # --- действия ------------------------------------------------------------------------
    def can_build(self, credits: int) -> bool:
        return self.built < config.WHITE_SCANNER_LIMIT and credits >= config.WHITE_SCANNER_COST

    def place_scanner(self, home: StarSystem, x: float, y: float, player, now: float) -> bool:
        """Поставить сканер (списывает кредиты). False — нельзя (место, деньги, лимит)."""
        if not self.can_build(player.currencies.get("credits", 0)):
            return False
        if not valid_station_site(home, x, y):
            return False
        player.currencies["credits"] -= config.WHITE_SCANNER_COST
        bx, by = home.to_base(x, y)            # храним «неповёрнутые» координаты (пояса вращаются)
        self.scanner_pos = (float(bx), float(by))
        self.scanner_ready_at = now + config.WHITE_SCANNER_BUILD_TIME
        self.level = 1
        self.upgrade_done_at = None
        self.attach(home, now)
        home.set_time(home.rot_time)           # сразу поставить на текущее место пояса
        return True

    def can_move(self, credits: int, now: float) -> bool:
        return self.scanner_pos is not None and self.state(now) != BUILDING \
            and credits >= config.WHITE_MOVE_COST

    def move_scanner(self, home: StarSystem, x: float, y: float, player, now: float) -> bool:
        """Перенести построенный сканер в точку (x, y). Корабли у сканера летят следом
        (они привязаны к станции, а не к месту)."""
        if not self.can_move(player.currencies.get("credits", 0), now):
            return False
        st = home.get_object("station:white")
        if not valid_station_site(home, x, y, ignore=st):
            return False
        player.currencies["credits"] -= config.WHITE_MOVE_COST
        bx, by = home.to_base(x, y)
        self.scanner_pos = (float(bx), float(by))
        if st is not None:
            sector = home.base_sector_at(bx, by)
            st.x, st.y = float(bx), float(by)          # исходные координаты; поворот — в set_time
            if sector is not None:
                st.sector = sector.hex
            home._rot_base.pop(id(st), None)
            home.set_time(home.rot_time)
        else:
            self.attach(home, now)
        return True

    def attach(self, home: StarSystem, now: float) -> Station | None:
        """Добавить станцию сканера в домашнюю систему (после постройки или загрузки)."""
        home.remove_station("white")
        if self.scanner_pos is None:
            return None
        x, y = self.scanner_pos                 # исходные координаты (без поворота поясов)
        sector = home.base_sector_at(x, y)
        st = Station(SCANNER_NAME, config.STATION_RADIUS, sector.hex if sector else Hex(0, 0), x, y,
                     target="white", kind="scanner", ready=now >= self.scanner_ready_at)
        home.stations.append(st)
        return st

    def start_scan(self, player, now: float) -> bool:
        cost = self.scan_cost()
        if self.state(now) != IDLE or player.currencies.get("hydrogen", 0) < cost:
            return False
        player.currencies["hydrogen"] -= cost
        self.scan_done_at = now + config.WHITE_SCAN_TIME
        return True

    def can_upgrade(self, player, now: float) -> bool:
        nxt = self.next_upgrade()
        return (nxt is not None and self.state(now) in (IDLE, FOUND) and not self.upgrading(now)
                and player.currencies.get("credits", 0) >= nxt[0])

    def start_upgrade(self, player, now: float) -> bool:
        """Начать улучшение до следующего уровня (списывает кредиты)."""
        if not self.can_upgrade(player, now):
            return False
        cost, seconds = self.next_upgrade()
        player.currencies["credits"] -= cost
        self.upgrade_done_at = now + seconds
        return True

    def speed_up(self, player, now: float) -> bool:
        """Закончить улучшение сразу за кристаллы."""
        if not self.upgrading(now):
            return False
        cost = self.speedup_cost(now)
        if player.currencies.get("crystals", 0) < cost:
            return False
        player.currencies["crystals"] -= cost
        self.upgrade_done_at = now
        return True

    def leave(self) -> bool:
        """Покинуть найденную БЗ досрочно (без сверхновой). False — звезды нет."""
        if self.star_seed is None:
            return False
        self.star_seed = None
        self.star_dies_at = None
        self._forget_relics()
        return True

    # --- реликвии ------------------------------------------------------------------------
    def _forget_relics(self) -> None:
        self.relics_taken, self.loading = {}, []

    def apply_relics(self, system: StarSystem) -> None:
        """Убрать с планет уже увезённые реликвии (система БЗ создаётся из seed заново)."""
        for p in system.planets:
            del p.relics[:self.relics_taken.get(p.name, 0)]

    def job(self, planet: str, index: int) -> dict | None:
        return next((j for j in self.loading if j["planet"] == planet and j["index"] == index), None)

    def ship_job(self, ship_id: int) -> dict | None:
        return next((j for j in self.loading if j["ship"] == ship_id), None)

    def start_loading(self, ship_id: int, oid: str, planet: str, index: int, now: float) -> dict | None:
        """Начать погрузку реликвии index планеты на корабль ship_id (RELIC_LOAD_TIME)."""
        if self.job(planet, index) is not None or self.ship_job(ship_id) is not None:
            return None
        j = dict(ship=ship_id, oid=oid, planet=planet, index=index, done_at=now + config.RELIC_LOAD_TIME)
        self.loading.append(j)
        return j

    def finish_loading(self, j: dict, system: StarSystem | None) -> None:
        """Погрузка закончена: реликвия исчезает с планеты (индексы остальных погрузок сдвигаются)."""
        self.loading.remove(j)
        self.relics_taken[j["planet"]] = self.relics_taken.get(j["planet"], 0) + 1
        if system is not None:
            p = next((p for p in system.planets if p.name == j["planet"]), None)
            if p is not None and j["index"] < len(p.relics):
                p.relics.pop(j["index"])           # реликвии одинаковые — храним только «сколько увезли»
        for o in self.loading:
            if o["planet"] == j["planet"] and o["index"] > j["index"]:
                o["index"] -= 1

    def system(self) -> StarSystem | None:
        if self.star_seed is None:
            return None
        return generate_white_system(self.star_seed, self.star_level)

    def update(self, home: StarSystem, now: float, rng: random.Random | None = None) -> list[str]:
        """Продвинуть таймеры. Возвращает события: "built", "upgraded", "found", "supernova"."""
        events = []
        st = home.get_object("station:white")
        if st is not None and not st.ready:
            t = config.WHITE_SCANNER_BUILD_TIME
            st.progress = 1.0 if t <= 0 else min(1.0, 1.0 - (self.scanner_ready_at - now) / t)
            if now >= self.scanner_ready_at:
                st.ready, st.progress = True, 1.0
                events.append("built")
        if self.upgrade_done_at is not None and now >= self.upgrade_done_at:
            self.upgrade_done_at = None
            self.level = min(config.WHITE_MAX_LEVEL, self.level + 1)
            events.append("upgraded")
        if self.scan_done_at is not None and self.star_seed is None and now >= self.scan_done_at:
            # время жизни отсчитывается от момента находки (даже если игра была выключена)
            found_at, self.scan_done_at = self.scan_done_at, None
            self._forget_relics()
            self.star_seed = (rng or random.Random()).randrange(1, 1_000_000)
            self.star_level = self.level
            self.star_dies_at = found_at + config.WHITE_STAR_LIFETIME
            events.append("found")
        if self.star_seed is not None and self.star_dies_at is not None and now >= self.star_dies_at:
            self.star_seed = None
            self.star_dies_at = None
            self._forget_relics()
            events.append("supernova")
        return events

    # --- сохранение ----------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"scanner_pos": list(self.scanner_pos) if self.scanner_pos else None,
                "scanner_ready_at": self.scanner_ready_at, "level": self.level,
                "upgrade_done_at": self.upgrade_done_at, "scan_done_at": self.scan_done_at,
                "star_seed": self.star_seed, "star_level": self.star_level,
                "star_dies_at": self.star_dies_at, "relics_taken": dict(self.relics_taken),
                "loading": [dict(j) for j in self.loading]}

    @classmethod
    def from_dict(cls, d: dict | None) -> "WhiteStarProgram":
        d = d or {}
        pos = d.get("scanner_pos")
        return cls(scanner_pos=tuple(pos) if pos else None,
                   scanner_ready_at=float(d.get("scanner_ready_at") or 0.0),
                   level=int(d.get("level") or 1), upgrade_done_at=d.get("upgrade_done_at"),
                   scan_done_at=d.get("scan_done_at"), star_seed=d.get("star_seed"),
                   star_level=int(d.get("star_level") or 1), star_dies_at=d.get("star_dies_at"),
                   relics_taken={str(k): int(v) for k, v in (d.get("relics_taken") or {}).items()},
                   loading=[dict(j) for j in (d.get("loading") or [])])
